from __future__ import annotations

from .agents.manager import ResearchManager
from .llm import LLM
from .models import ProgressCallback, ResearchResult


async def deep_research(
    query: str,
    *,
    breadth: int,
    depth: int,
    learnings: list[str] | None = None,
    visited_urls: list[str] | None = None,
    on_progress: ProgressCallback | None = None,
    llm: LLM | None = None,
    search=None,
) -> ResearchResult:
    manager = ResearchManager(llm=llm, search=search)
    return await manager.research(
        query,
        breadth=breadth,
        depth=depth,
        learnings=learnings,
        visited_urls=visited_urls,
        on_progress=on_progress,
    )
