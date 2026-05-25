from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from pydantic import ValidationError

from ..json_repair import JSONRepairError
from .serialization import now_utc, stable_id
from .store import MemoryStore
from .types import ChatEvent, CombinedMemoryOutput, EventType, Importance, Insight, ProcessDecision, Summary

logger = logging.getLogger(__name__)


class CombinedMemory:
    """Session-level event memory plus compressed summaries and insights."""

    def __init__(
        self,
        *,
        store: MemoryStore,
        llm: Any = None,
        max_summaries: int = 20,
        max_insights: int = 100,
        min_events_to_process: int = 5,
    ) -> None:
        self.store = store
        self.llm = llm
        self.max_summaries = max_summaries
        self.max_insights = max_insights
        self.min_events_to_process = min_events_to_process

    def add_event(self, event: ChatEvent) -> None:
        self.store.insert_event(event)

    async def check_and_process_memory(
        self,
        *,
        session_id: str | None = None,
        run_id: str | None = None,
    ) -> None:
        if not await self._check_should_process_memory(session_id=session_id, run_id=run_id):
            return
        await self._process_memory(session_id=session_id, run_id=run_id)

    async def _check_should_process_memory(
        self,
        *,
        session_id: str | None,
        run_id: str | None,
    ) -> bool:
        events = self.store.recent_events(session_id=session_id, run_id=run_id, limit=20)
        if len(events) < self.min_events_to_process and not any(
            event.event_type == EventType.TASK_END for event in events
        ):
            return False
        if self.llm is None:
            return True
        prompt = _decision_prompt(events, self.store.recent_summaries(session_id=session_id, limit=8), self.store.recent_insights(session_id=session_id, limit=8))
        try:
            decision = await self.llm.generate_json(prompt, ProcessDecision)
        except Exception as exc:
            logger.debug("Memory process decision fell back to heuristic: %s", exc)
            return True
        return decision.should_process

    async def _process_memory(
        self,
        *,
        session_id: str | None,
        run_id: str | None,
    ) -> None:
        events = self.store.recent_events(session_id=session_id, run_id=run_id, limit=30)
        if not events:
            return
        output = await self._generate_memory_output(events, session_id=session_id)
        now = now_utc()
        for summary in output.summaries[: self.max_summaries]:
            self.store.insert_summary(
                summary,
                session_id=session_id,
                task_id=_last_task_id(events),
                run_id=run_id,
                created_at=now,
            )
        for insight in output.insights[: self.max_insights]:
            self.store.insert_insight(
                insight,
                session_id=session_id,
                task_id=_last_task_id(events),
                run_id=run_id,
                created_at=now,
            )

    async def _generate_memory_output(
        self,
        events: list[ChatEvent],
        *,
        session_id: str | None,
    ) -> CombinedMemoryOutput:
        if self.llm is not None:
            prompt = _processing_prompt(
                events,
                self.store.recent_summaries(session_id=session_id, limit=12),
                self.store.recent_insights(session_id=session_id, limit=12),
            )
            try:
                return await self.llm.generate_json(prompt, CombinedMemoryOutput)
            except (JSONRepairError, ValidationError, RuntimeError, AssertionError) as exc:
                logger.debug("LLM memory processing failed; using deterministic fallback: %s", exc)
            except Exception as exc:
                logger.debug("Unexpected memory processing failure; using fallback: %s", exc)
        return _fallback_memory_output(events)


class GeneralMemorySystem:
    """Skywork-style memory runtime adapted to this project."""

    def __init__(
        self,
        *,
        store: MemoryStore,
        llm: Any = None,
        max_summaries: int = 20,
        max_insights: int = 100,
    ) -> None:
        self.store = store
        self.llm = llm
        self.max_summaries = max_summaries
        self.max_insights = max_insights
        self._session_memory_cache: dict[str, CombinedMemory] = {}
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._cache_lock = asyncio.Lock()
        self._pending_process_tasks: dict[str, asyncio.Task] = {}

    async def _get_or_create_session_memory(
        self,
        session_id: str | None,
    ) -> tuple[CombinedMemory, asyncio.Lock]:
        key = session_id or "_default"
        async with self._cache_lock:
            if key not in self._session_locks:
                self._session_locks[key] = asyncio.Lock()
            if key not in self._session_memory_cache:
                self._session_memory_cache[key] = CombinedMemory(
                    store=self.store,
                    llm=self.llm,
                    max_summaries=self.max_summaries,
                    max_insights=self.max_insights,
                )
            return self._session_memory_cache[key], self._session_locks[key]

    async def start_session(self, *, session_id: str | None = None) -> str:
        key = session_id or "_default"
        await self._get_or_create_session_memory(session_id)
        return key

    async def end_session(self, *, session_id: str | None = None, run_id: str | None = None) -> None:
        key = session_id or "_default"
        task = self._pending_process_tasks.get(key)
        if task is not None:
            try:
                await asyncio.wait_for(task, timeout=60)
            except Exception as exc:
                logger.debug("Memory background processing did not finish cleanly: %s", exc)
        await self.process(session_id=session_id, run_id=run_id)

    async def add_event(
        self,
        *,
        step_number: int,
        event_type: EventType | str,
        data: dict[str, Any],
        agent_name: str | None = None,
        task_id: str | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        process_background: bool = False,
    ) -> ChatEvent:
        event = ChatEvent(
            id=stable_id("event", self.store.user_id, session_id, run_id, step_number, event_type, json.dumps(data, ensure_ascii=False)),
            step_number=step_number,
            event_type=EventType(event_type),
            data=data,
            agent_name=agent_name,
            session_id=session_id or self.store.session_id,
            task_id=task_id,
            run_id=run_id,
            timestamp=now_utc(),
        )
        session_memory, session_lock = await self._get_or_create_session_memory(event.session_id)
        async with session_lock:
            session_memory.add_event(event)
        if process_background:
            key = event.session_id or "_default"
            task = asyncio.create_task(self.process(session_id=event.session_id, run_id=run_id))
            self._pending_process_tasks[key] = task
        return event

    async def process(self, *, session_id: str | None = None, run_id: str | None = None) -> None:
        session_memory, session_lock = await self._get_or_create_session_memory(session_id)
        async with session_lock:
            await session_memory.check_and_process_memory(session_id=session_id, run_id=run_id)

    async def get_state(
        self,
        *,
        session_id: str | None = None,
        run_id: str | None = None,
        n: int = 10,
    ) -> dict[str, list]:
        return {
            "events": self.store.recent_events(session_id=session_id, run_id=run_id, limit=n),
            "summaries": self.store.recent_summaries(session_id=session_id, run_id=run_id, limit=n),
            "insights": self.store.recent_insights(session_id=session_id, run_id=run_id, limit=n),
        }


def _decision_prompt(
    events: list[ChatEvent],
    summaries: list[Summary],
    insights: list[Insight],
) -> str:
    return (
        "You are analyzing agent memory events to decide whether to process them.\n"
        "Process only when there are new decisions, outcomes, failures, evidence, or useful lessons.\n\n"
        f"Current summaries:\n{_items_text(summaries)}\n\n"
        f"Current insights:\n{_items_text(insights)}\n\n"
        f"New events:\n{_items_text(events)}"
    )


def _processing_prompt(
    events: list[ChatEvent],
    summaries: list[Summary],
    insights: list[Insight],
) -> str:
    return (
        "Analyze these Deep Research events and extract both summaries and insights.\n"
        "For summaries, focus on task progress, evidence gathered, key conclusions, and outcomes.\n"
        "For insights, focus on successful strategies, failures to avoid, source-quality lessons, "
        "and reusable research patterns.\n"
        "Do not fabricate facts. Avoid repeating existing summaries or insights.\n\n"
        f"Current memory:\n<summaries>\n{_items_text(summaries)}\n</summaries>\n"
        f"<insights>\n{_items_text(insights)}\n</insights>\n\n"
        f"New events:\n{_items_text(events)}"
    )


def _fallback_memory_output(events: list[ChatEvent]) -> CombinedMemoryOutput:
    summaries: list[Summary] = []
    insights: list[Insight] = []
    task_id = _last_task_id(events)
    run_id = _last_run_id(events)
    for event in events:
        data = event.data
        if event.event_type == EventType.TASK_START:
            task = str(data.get("query") or data.get("task") or "")[:600]
            if task:
                summaries.append(
                    Summary(
                        id=stable_id("summary", run_id, task),
                        importance=Importance.MEDIUM,
                        content=f"Started research task: {task}",
                        source_event_id=event.id,
                    )
                )
        elif event.event_type == EventType.TOOL_STEP:
            learnings = data.get("learnings") or []
            completed_query = data.get("completed_query") or data.get("query")
            if completed_query:
                summaries.append(
                    Summary(
                        id=stable_id("summary", task_id, event.id, completed_query),
                        importance=Importance.MEDIUM,
                        content=f"Completed research step: {completed_query}",
                        source_event_id=event.id,
                    )
                )
            if learnings:
                summaries.append(
                    Summary(
                        id=stable_id("summary", task_id, event.id, "learnings"),
                        importance=Importance.HIGH,
                        content="Key learnings: " + "; ".join(str(item) for item in learnings[:5]),
                        source_event_id=event.id,
                    )
                )
            failures = data.get("failed_queries") or data.get("errors") or []
            if failures:
                insights.append(
                    Insight(
                        id=stable_id("insight", task_id, event.id, "failures"),
                        importance=Importance.HIGH,
                        content="Recoverable research failures observed: "
                        + "; ".join(str(item) for item in failures[:4]),
                        source_event_id=event.id,
                        tags=["failure", "recovery"],
                    )
                )
        elif event.event_type == EventType.TASK_END:
            result = str(data.get("result") or data.get("status") or "")[:800]
            score = data.get("review_score")
            content = f"Research task ended. {result}".strip()
            if score is not None:
                content += f" Review score: {score}."
            summaries.append(
                Summary(
                    id=stable_id("summary", run_id, "task_end", content),
                    importance=Importance.HIGH,
                    content=content,
                    source_event_id=event.id,
                )
            )
            issues = data.get("review_issues") or []
            if issues:
                insights.append(
                    Insight(
                        id=stable_id("insight", run_id, "review", json.dumps(issues, ensure_ascii=False)),
                        importance=Importance.HIGH,
                        content="Quality review issues to avoid next time: " + "; ".join(issues[:5]),
                        source_event_id=event.id,
                        tags=["review", "quality"],
                    )
                )
    return CombinedMemoryOutput(
        summaries=_dedupe_models(summaries)[:8],
        insights=_dedupe_models(insights)[:8],
    )


def _items_text(items: list[Any]) -> str:
    if not items:
        return "[empty]"
    return "\n".join(str(item) for item in items)


def _last_task_id(events: list[ChatEvent]) -> str | None:
    return next((event.task_id for event in reversed(events) if event.task_id), None)


def _last_run_id(events: list[ChatEvent]) -> str | None:
    return next((event.run_id for event in reversed(events) if event.run_id), None)


def _dedupe_models(items: list[Summary] | list[Insight]):
    seen: set[str] = set()
    output = []
    for item in items:
        key = item.content.strip()
        if not key or key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output
