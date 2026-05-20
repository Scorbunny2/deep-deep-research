from __future__ import annotations

from ..search import FirecrawlSearch, SearchResult


class WebSearcher:
    """Tool specialist that searches and scrapes pages."""

    def __init__(self, search: FirecrawlSearch | None = None) -> None:
        self.search_client = search or FirecrawlSearch()

    async def search(self, query: str, *, limit: int = 5, timeout_ms: int = 15_000) -> SearchResult:
        return await self.search_client.search(query, limit=limit, timeout_ms=timeout_ms)
