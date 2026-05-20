from __future__ import annotations

import asyncio

from .agents.evidence_extractor import EvidenceExtractor
from .agents.manager import ResearchManager
from .agents.query_planner import QueryPlanner
from .llm import LLM
from .models import ProgressCallback, ResearchProgress, ResearchResult
from .schemas import ProcessedSearch
from .search import FirecrawlSearch, SearchResult


async def _maybe_report(callback: ProgressCallback | None, progress: ResearchProgress) -> None:
    if callback is None:
        return
    result = callback(progress)
    if asyncio.iscoroutine(result):
        await result


async def generate_serp_queries(
    query: str,
    *,
    num_queries: int = 3,
    learnings: list[str] | None = None,
    llm: LLM | None = None,
) -> list[dict[str, str]]:
    planner = QueryPlanner(llm or LLM())
    planned_queries = await planner.plan(query, breadth=num_queries, learnings=learnings)
    return [
        {"query": item.query, "research_goal": item.research_goal}
        for item in planned_queries[:num_queries]
    ]


async def process_search_result(
    query: str,
    result: SearchResult,
    *,
    num_learnings: int = 3,
    num_follow_up_questions: int = 3,
    llm: LLM | None = None,
) -> ProcessedSearch:
    extraction = await EvidenceExtractor(llm or LLM()).extract(
        query,
        result,
        num_learnings=num_learnings,
        num_follow_up_questions=num_follow_up_questions,
    )
    return ProcessedSearch.model_validate(
        {
            "learnings": [chunk.claim for chunk in extraction.evidence],
            "followUpQuestions": extraction.follow_up_questions,
        }
    )


async def deep_research(
    query: str,
    *,
    breadth: int,
    depth: int,
    learnings: list[str] | None = None,
    visited_urls: list[str] | None = None,
    on_progress: ProgressCallback | None = None,
    llm: LLM | None = None,
    search: FirecrawlSearch | None = None,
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
