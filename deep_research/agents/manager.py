from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import httpx

from ..config import get_settings
from ..llm import LLM
from ..memory import MemoryRetriever, MemoryWriter
from ..models import (
    EvidenceChunk,
    FailedQuery,
    PlannedQuery,
    ProgressCallback,
    ResearchProgress,
    ResearchResult,
    ResearchState,
)
from ..review import RedBlueReviewer
from ..review.models import RedReview
from ..search import NoSearchResultsError
from ..text import unique
from .critic_reviewer import CriticReviewer
from .evidence_extractor import EvidenceExtractor
from .gap_analyzer import GapAnalyzer
from .query_planner import QueryPlanner
from .report_writer import ReportWriter
from .web_searcher import WebSearcher

logger = logging.getLogger(__name__)

SEARCH_RETRIES = 2
QUALITY_RECOVERY_BREADTH = 1
QUALITY_RECOVERY_DEPTH = 1


@dataclass(slots=True)
class QueryRunResult:
    planned_query: PlannedQuery
    evidence: list[EvidenceChunk]
    visited_urls: list[str]
    follow_up_questions: list[str]
    new_breadth: int
    new_depth: int


class ResearchManager:
    """Manager agent that owns state and orchestrates specialist agents."""

    def __init__(
        self,
        *,
        llm: LLM | None = None,
        search=None,
        query_planner: QueryPlanner | None = None,
        web_searcher: WebSearcher | None = None,
        evidence_extractor: EvidenceExtractor | None = None,
        gap_analyzer: GapAnalyzer | None = None,
        report_writer: ReportWriter | None = None,
        critic_reviewer: CriticReviewer | None = None,
        memory_writer: MemoryWriter | None = None,
        memory_retriever: MemoryRetriever | None = None,
        red_blue_reviewer: RedBlueReviewer | None = None,
        user_id: int | None = None,
        session_id: str | None = None,
    ) -> None:
        shared_llm = llm or LLM()
        self.query_planner = query_planner or QueryPlanner(shared_llm)
        self.web_searcher = web_searcher or WebSearcher(search)
        self.evidence_extractor = evidence_extractor or EvidenceExtractor(shared_llm)
        self.gap_analyzer = gap_analyzer or GapAnalyzer()
        self.report_writer = report_writer or ReportWriter(shared_llm)
        self.critic_reviewer = critic_reviewer or CriticReviewer()
        self.memory_writer = memory_writer or MemoryWriter(
            user_id=user_id,
            session_id=session_id,
            llm=shared_llm,
        )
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
        await self.memory_writer.record_task_start(state)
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
        output, red_review = await self.red_blue_reviewer.review_and_revise(
            state,
            output,
            mode=mode,
        )
        if self._should_recover_quality(red_review):
            await self._recover_quality(state, red_review)
            output = await self.report_writer.write(state, mode=mode)
            output, red_review = await self.red_blue_reviewer.review_and_revise(
                state,
                output,
                mode=mode,
            )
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
        await self.memory_writer.record_task_end(state)
        return output

    def _should_recover_quality(self, review: RedReview) -> bool:
        if review.passed or review.score >= self.red_blue_reviewer.threshold:
            return False
        return any(issue.severity in {"high", "medium"} for issue in review.issues)

    async def _recover_quality(self, state: ResearchState, review: RedReview) -> None:
        followups = [
            issue.suggested_fix or issue.problem
            for issue in review.issues
            if issue.severity in {"high", "medium"}
            and issue.type in {"coverage", "citation", "factuality", "logic consistency", "quality"}
        ]
        if not followups:
            return
        previous_goal = state.current_goal
        state.current_goal = (
            f"Original user query:\n{state.user_query}\n\n"
            "Quality recovery research targets from Red-Blue review:\n"
            + "\n".join(f"- {item}" for item in followups[:4])
        )
        try:
            await self._research_state(
                state,
                breadth=QUALITY_RECOVERY_BREADTH,
                depth=QUALITY_RECOVERY_DEPTH,
                on_progress=None,
            )
            state.learnings = unique(state.learnings)
            state.visited_urls = unique(state.visited_urls)
        finally:
            state.current_goal = previous_goal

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
        await self.memory_writer.record_plan(state)

        progress = ResearchProgress(
            current_depth=depth,
            total_depth=state.depth,
            current_breadth=breadth,
            total_breadth=state.breadth,
            is_root=depth == state.depth,
            total_queries=len(planned_queries),
            current_query=planned_queries[0].query if planned_queries else None,
            plan_steps=[
                _format_plan_step(planned_query, index=index)
                for index, planned_query in enumerate(planned_queries)
            ],
        )
        await self._maybe_report(on_progress, progress)

        settings = get_settings()
        semaphore = asyncio.Semaphore(settings.search_concurrency)
        query_results = await asyncio.gather(
            *(
                self._run_planned_query(
                    planned_query,
                    breadth=breadth,
                    depth=depth,
                    semaphore=semaphore,
                )
                for planned_query in planned_queries
            )
        )
        for result in query_results:
            if isinstance(result, FailedQuery):
                state.failed_queries.append(result)
                state.errors.append(f"{result.query}: {result.error}")
                await self.memory_writer.record_research_step(
                    state,
                    failed_queries=[f"{result.query}: {result.error}"],
                )
                continue

            state.evidence.extend(result.evidence)
            state.learnings.extend(chunk.claim for chunk in result.evidence)
            state.visited_urls.extend(result.visited_urls)
            state.completed_queries.append(result.planned_query.query)
            await self.memory_writer.record_research_step(
                state,
                completed_query=result.planned_query.query,
                learnings=[chunk.claim for chunk in result.evidence],
                visited_urls=result.visited_urls,
            )
            progress.completed_queries += 1
            progress.current_query = result.planned_query.query

            gaps = await self.gap_analyzer.analyze(
                state,
                follow_up_questions=result.follow_up_questions,
                depth_remaining=result.new_depth,
            )
            state.gaps.extend(gaps)

            if result.new_depth > 0 and gaps:
                progress.current_depth = result.new_depth
                progress.current_breadth = result.new_breadth
                await self._maybe_report(on_progress, progress)
                child_state = self._make_child_state(
                    state,
                    research_goal=result.planned_query.research_goal,
                    follow_up_queries=[gap.follow_up_query for gap in gaps],
                )
                await self._research_state(
                    child_state,
                    breadth=result.new_breadth,
                    depth=result.new_depth,
                    on_progress=on_progress,
                )

            progress.current_depth = min(progress.current_depth, result.new_depth)
            await self._maybe_report(on_progress, progress)
        self.memory_writer.save_state(state, status="running")
        self.memory_writer.save_failures(state)

    async def _run_planned_query(
        self,
        planned_query: PlannedQuery,
        *,
        breadth: int,
        depth: int,
        semaphore: asyncio.Semaphore,
    ) -> QueryRunResult | FailedQuery:
        async with semaphore:
            try:
                search_result = await self._search_with_retries(planned_query)
                visited_urls = [item.url for item in search_result.data if item.url]
                if not visited_urls:
                    raise NoSearchResultsError(planned_query.query)
                new_breadth = max(1, (breadth + 1) // 2)
                extraction = await self.evidence_extractor.extract(
                    planned_query.query,
                    search_result,
                    num_follow_up_questions=new_breadth,
                )
                evidence = [chunk for chunk in extraction.evidence if chunk.source_url]
                if not evidence:
                    raise NoSearchResultsError(planned_query.query)
                return QueryRunResult(
                    planned_query=planned_query,
                    evidence=evidence,
                    visited_urls=visited_urls,
                    follow_up_questions=extraction.follow_up_questions,
                    new_breadth=new_breadth,
                    new_depth=depth - 1,
                )
            except Exception as exc:
                logger.exception("Error running query: %s", planned_query.query)
                return FailedQuery(
                    query=planned_query.query,
                    error=_format_query_error(exc),
                    retry_count=SEARCH_RETRIES,
                )

    async def _search_with_retries(self, planned_query: PlannedQuery):
        last_exc: Exception | None = None
        for attempt in range(SEARCH_RETRIES + 1):
            try:
                return await self.web_searcher.search(
                    planned_query.query,
                    limit=get_settings().search_results_per_query,
                    timeout_ms=15_000,
                )
            except Exception as exc:
                last_exc = exc
                if attempt >= SEARCH_RETRIES:
                    break
                await asyncio.sleep(0.5 * (attempt + 1))
                logger.warning(
                    "Retrying query after %s: query=%s attempt=%s/%s",
                    type(exc).__name__,
                    planned_query.query,
                    attempt + 1,
                    SEARCH_RETRIES,
                )
        assert last_exc is not None
        raise last_exc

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


def _format_query_error(exc: Exception) -> str:
    if isinstance(exc, NoSearchResultsError):
        return "No searchable sources returned."
    if isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        return f"HTTP {response.status_code} {response.reason_phrase}".strip()
    message = str(exc).strip()
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def _format_plan_step(planned_query: PlannedQuery, *, index: int) -> str:
    goal = " ".join(planned_query.research_goal.split())
    query = " ".join(planned_query.query.split())
    if goal:
        return goal
    return query or f"执行第 {index + 1} 个研究方向"
