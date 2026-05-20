from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
