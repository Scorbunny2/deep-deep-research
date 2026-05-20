from __future__ import annotations

import asyncio
import logging

from ..config import get_settings
from ..llm import LLM
from ..memory import MemoryRetriever, MemoryWriter
from ..models import (
    FailedQuery,
    PlannedQuery,
    ProgressCallback,
    ResearchProgress,
    ResearchResult,
    ResearchState,
)
from ..review import RedBlueReviewer
from ..search import FirecrawlSearch
from ..text import unique
from .critic_reviewer import CriticReviewer
from .evidence_extractor import EvidenceExtractor
from .gap_analyzer import GapAnalyzer
from .query_planner import QueryPlanner
from .report_writer import ReportWriter
from .web_searcher import WebSearcher

logger = logging.getLogger(__name__)


class ResearchManager:
    """Manager agent that owns state and orchestrates specialist agents."""

    def __init__(
        self,
        *,
        llm: LLM | None = None,
        search: FirecrawlSearch | None = None,
        query_planner: QueryPlanner | None = None,
        web_searcher: WebSearcher | None = None,
        evidence_extractor: EvidenceExtractor | None = None,
        gap_analyzer: GapAnalyzer | None = None,
        report_writer: ReportWriter | None = None,
        critic_reviewer: CriticReviewer | None = None,
        memory_writer: MemoryWriter | None = None,
        memory_retriever: MemoryRetriever | None = None,
        red_blue_reviewer: RedBlueReviewer | None = None,
    ) -> None:
        shared_llm = llm or LLM()
        self.query_planner = query_planner or QueryPlanner(shared_llm)
        self.web_searcher = web_searcher or WebSearcher(search)
        self.evidence_extractor = evidence_extractor or EvidenceExtractor(shared_llm)
        self.gap_analyzer = gap_analyzer or GapAnalyzer()
        self.report_writer = report_writer or ReportWriter(shared_llm)
        self.critic_reviewer = critic_reviewer or CriticReviewer()
        self.memory_writer = memory_writer or MemoryWriter()
        self.memory_retriever = memory_retriever or MemoryRetriever(self.memory_writer.store)
        self.red_blue_reviewer = red_blue_reviewer or RedBlueReviewer(shared_llm)
        self.last_state: ResearchState | None = None

    async def research(
        self,
        query: str,
        *,
        breadth: int,
        depth: int,
        learnings: list[str] | None = None,
        visited_urls: list[str] | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> ResearchResult:
        state = ResearchState(
            user_query=query,
            current_goal=query,
            breadth=breadth,
            depth=depth,
            learnings=learnings or [],
            visited_urls=visited_urls or [],
        )
        self.memory_writer.save_state(state, status="running")
        await self._research_state(state, breadth=breadth, depth=depth, on_progress=on_progress)
        state.learnings = unique(state.learnings)
        state.visited_urls = unique(state.visited_urls)
        self.last_state = state
        self.memory_writer.save_state(state, status="researched")
        self.memory_writer.save_evidence(state)
        return ResearchResult(learnings=state.learnings, visited_urls=state.visited_urls)

    async def write(
        self,
        state: ResearchState,
        *,
        mode: str = "report",
        final_output_path: str | None = None,
    ) -> str:
        output = await self.report_writer.write(state, mode=mode)
        review = await self.critic_reviewer.review(state, output, mode=mode)
        if not review.passed:
            logger.warning("Final output review issues: %s", review.issues)
        output, red_review = await self.red_blue_reviewer.review_and_revise(state, output, mode=mode)
        state.review_score = red_review.score
        state.review_issues = [
            f"[{issue.severity}] {issue.type}: {issue.problem}" for issue in red_review.issues
        ]
        if not red_review.passed and red_review.score < self.red_blue_reviewer.threshold:
            logger.warning(
                "Red-Blue review finished below threshold: score=%s issues=%s",
                red_review.score,
                state.review_issues,
            )
        state.final_output = output
        self.memory_writer.summarize_run(state, final_output_path=final_output_path)
        return output

    async def _research_state(
        self,
        state: ResearchState,
        *,
        breadth: int,
        depth: int,
        on_progress: ProgressCallback | None,
    ) -> None:
        planned_queries = await self.query_planner.plan(
            state.current_goal,
            breadth=breadth,
            learnings=state.learnings + self.memory_retriever.retrieve_context(state.current_goal),
            gaps=[gap.gap for gap in state.gaps],
        )
        state.pending_queries = planned_queries

        progress = ResearchProgress(
            current_depth=depth,
            total_depth=state.depth,
            current_breadth=breadth,
            total_breadth=state.breadth,
            total_queries=len(planned_queries),
            current_query=planned_queries[0].query if planned_queries else None,
        )
        await self._maybe_report(on_progress, progress)

        settings = get_settings()
        semaphore = asyncio.Semaphore(settings.firecrawl_concurrency)

        async def run_query(planned_query: PlannedQuery) -> None:
            async with semaphore:
                try:
                    search_result = await self.web_searcher.search(
                        planned_query.query,
                        limit=5,
                        timeout_ms=15_000,
                    )
                    new_urls = [item.url for item in search_result.data if item.url]
                    new_breadth = max(1, (breadth + 1) // 2)
                    new_depth = depth - 1
                    extraction = await self.evidence_extractor.extract(
                        planned_query.query,
                        search_result,
                        num_follow_up_questions=new_breadth,
                    )

                    state.evidence.extend(extraction.evidence)
                    state.learnings.extend(chunk.claim for chunk in extraction.evidence)
                    state.visited_urls.extend(new_urls)
                    state.completed_queries.append(planned_query.query)
                    progress.completed_queries += 1
                    progress.current_query = planned_query.query

                    gaps = await self.gap_analyzer.analyze(
                        state,
                        follow_up_questions=extraction.follow_up_questions,
                        depth_remaining=new_depth,
                    )
                    state.gaps.extend(gaps)

                    if new_depth > 0 and gaps:
                        progress.current_depth = new_depth
                        progress.current_breadth = new_breadth
                        await self._maybe_report(on_progress, progress)
                        child_state = self._make_child_state(
                            state,
                            research_goal=planned_query.research_goal,
                            follow_up_queries=[gap.follow_up_query for gap in gaps],
                        )
                        await self._research_state(
                            child_state,
                            breadth=new_breadth,
                            depth=new_depth,
                            on_progress=on_progress,
                        )

                    progress.current_depth = min(progress.current_depth, new_depth)
                    await self._maybe_report(on_progress, progress)
                except Exception as exc:
                    message = f"{planned_query.query}: {exc}"
                    state.errors.append(message)
                    state.failed_queries.append(
                        FailedQuery(
                            query=planned_query.query,
                            error=type(exc).__name__ or str(exc),
                            retry_count=0,
                        )
                    )
                    logger.exception("Error running query: %s", planned_query.query)

        await asyncio.gather(*(run_query(planned_query) for planned_query in planned_queries))
        self.memory_writer.save_state(state, status="running")
        self.memory_writer.save_failures(state)

    @staticmethod
    def _make_child_state(
        parent: ResearchState,
        *,
        research_goal: str,
        follow_up_queries: list[str],
    ) -> ResearchState:
        next_goal = (
            f"Previous research goal: {research_goal}\n"
            "Follow-up research directions:\n"
            f"{chr(10).join(follow_up_queries)}"
        )
        return ResearchState(
            user_query=parent.user_query,
            current_goal=next_goal,
            breadth=parent.breadth,
            depth=parent.depth,
            run_id=parent.run_id,
            learnings=parent.learnings,
            evidence=parent.evidence,
            visited_urls=parent.visited_urls,
            completed_queries=parent.completed_queries,
            failed_queries=parent.failed_queries,
            gaps=parent.gaps,
            errors=parent.errors,
            created_at=parent.created_at,
            updated_at=parent.updated_at,
        )

    @staticmethod
    async def _maybe_report(
        callback: ProgressCallback | None,
        progress: ResearchProgress,
    ) -> None:
        if callback is None:
            return
        result = callback(progress)
        if asyncio.iscoroutine(result):
            await result
