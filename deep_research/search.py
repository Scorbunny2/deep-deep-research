from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from .config import get_settings


@dataclass(frozen=True)
class SearchItem:
    url: str | None
    markdown: str | None
    title: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class SearchResult:
    data: list[SearchItem]


class SearchProviderError(ValueError):
    pass


class NoSearchResultsError(RuntimeError):
    def __init__(self, query: str) -> None:
        super().__init__(f"No searchable results returned for query: {query}")
        self.query = query


def create_search_client():
    settings = get_settings()
    if settings.search_provider == "firecrawl":
        return FirecrawlSearch()
    if settings.search_provider in {"duckduckgo", "ddg"}:
        return DuckDuckGoSearch()
    raise SearchProviderError(
        f"Unsupported SEARCH_PROVIDER={settings.search_provider!r}. "
        "Use 'duckduckgo' or 'firecrawl'."
    )


class FirecrawlSearch:
    def __init__(self) -> None:
        self.settings = get_settings()

    async def search(self, query: str, limit: int = 5, timeout_ms: int = 15_000) -> SearchResult:
        base_url = self.settings.firecrawl_base_url.rstrip("/")
        endpoint = f"{base_url}/{self.settings.firecrawl_api_version}/search"
        headers = {"Content-Type": "application/json"}
        if self.settings.firecrawl_api_key:
            headers["Authorization"] = f"Bearer {self.settings.firecrawl_api_key}"

        formats: list[Any]
        if self.settings.firecrawl_api_version == "v1":
            formats = ["markdown"]
        else:
            formats = [{"type": "markdown"}]

        payload = {
            "query": query,
            "limit": limit,
            "timeout": timeout_ms,
            "scrapeOptions": {"formats": formats},
        }

        async with httpx.AsyncClient(timeout=(timeout_ms / 1000) + 10) as client:
            response = await client.post(endpoint, headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()

        rows = body.get("data", [])
        if isinstance(rows, dict):
            rows = rows.get("web") or rows.get("data") or []

        return SearchResult(data=[self._parse_item(item) for item in rows if isinstance(item, dict)])

    @staticmethod
    def _parse_item(item: dict[str, Any]) -> SearchItem:
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        url = item.get("url") or metadata.get("url") or metadata.get("sourceURL")
        return SearchItem(
            url=url,
            markdown=item.get("markdown") or item.get("content"),
            title=item.get("title") or metadata.get("title"),
            description=item.get("description") or metadata.get("description"),
        )


class DuckDuckGoSearch:
    """Search DuckDuckGo's lightweight HTML endpoint without a paid search API."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def search(self, query: str, limit: int = 5, timeout_ms: int = 15_000) -> SearchResult:
        params = {"q": query}
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            )
        }
        async with httpx.AsyncClient(
            timeout=(timeout_ms / 1000) + 10,
            follow_redirects=True,
        ) as client:
            response = await client.get(
                self.settings.duckduckgo_base_url,
                params=params,
                headers=headers,
            )
            response.raise_for_status()

        return SearchResult(data=_DuckDuckGoHTMLParser.parse(response.text, limit=limit))

    @staticmethod
    def _parse_html(html: str, *, limit: int) -> list[SearchItem]:
        return _DuckDuckGoHTMLParser.parse(html, limit=limit)


class _DuckDuckGoHTMLParser(HTMLParser):
    def __init__(self, *, limit: int) -> None:
        super().__init__(convert_charrefs=True)
        self.limit = limit
        self.items: list[SearchItem] = []
        self._active_field: str | None = None
        self._current_href: str | None = None
        self._current_title: list[str] = []
        self._current_snippet: list[str] = []
        self._last_result_index: int | None = None

    @classmethod
    def parse(cls, html: str, *, limit: int) -> list[SearchItem]:
        parser = cls(limit=limit)
        parser.feed(html)
        parser.close()
        return parser.items[:limit]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {name: value or "" for name, value in attrs}
        classes = set(attrs_dict.get("class", "").split())
        if tag == "a" and "result__a" in classes:
            self._active_field = "title"
            self._current_href = attrs_dict.get("href")
            self._current_title = []
            self._current_snippet = []
            return
        if "result__snippet" in classes and self.items:
            self._active_field = "snippet"
            self._last_result_index = len(self.items) - 1
            self._current_snippet = []

    def handle_data(self, data: str) -> None:
        if self._active_field == "title":
            self._current_title.append(data)
        elif self._active_field == "snippet":
            self._current_snippet.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._active_field == "title":
            self._append_current_result()
            self._active_field = None
            return
        if self._active_field == "snippet" and tag in {"a", "div"}:
            self._apply_current_snippet()
            self._active_field = None

    def _append_current_result(self) -> None:
        if len(self.items) >= self.limit:
            return
        title = _clean_text(" ".join(self._current_title))
        url = _normalize_duckduckgo_url(self._current_href)
        if not title or not url:
            return
        self.items.append(
            SearchItem(
                url=url,
                markdown=title,
                title=title,
                description="",
            )
        )

    def _apply_current_snippet(self) -> None:
        if self._last_result_index is None or self._last_result_index >= len(self.items):
            return
        snippet = _clean_text(" ".join(self._current_snippet))
        if not snippet:
            return
        item = self.items[self._last_result_index]
        self.items[self._last_result_index] = SearchItem(
            url=item.url,
            markdown=f"{item.title}\n\n{snippet}" if item.title else snippet,
            title=item.title,
            description=snippet,
        )


def _normalize_duckduckgo_url(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    parsed = urlparse(raw_url)
    query = parse_qs(parsed.query)
    if "uddg" in query and query["uddg"]:
        return unquote(query["uddg"][0])
    return raw_url


def _clean_text(text: str) -> str:
    return " ".join(text.split())
