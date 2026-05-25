from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any
from uuid import uuid4

from .agents.manager import ResearchManager
from .context import ConversationStore
from .conversation_summarizer import maybe_update_session_summary
from .models import ResearchProgress
from .server_models import ResearchPlan
from .server_utils import failed_queries_payload, sources_from_state, user_error_message

logger = logging.getLogger(__name__)


@dataclass
class ResearchJob:
    id: str
    user_id: int
    session_id: str
    query: str
    research_query: str
    plan: ResearchPlan
    status: str = "queued"
    events: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    task: asyncio.Task | None = None
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "query": self.query,
            "status": self.status,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "eventCount": len(self.events),
            "plan": asdict(self.plan),
        }


class JobManager:
    def __init__(self, conversation_store: ConversationStore | None = None) -> None:
        self._jobs: dict[str, ResearchJob] = {}
        self._conversations = conversation_store or ConversationStore()

    def create(
        self,
        *,
        user_id: int,
        session_id: str,
        query: str,
        research_query: str,
        plan: ResearchPlan,
    ) -> ResearchJob:
        job = ResearchJob(
            id=uuid4().hex,
            user_id=user_id,
            session_id=session_id,
            query=query,
            research_query=research_query,
            plan=plan,
        )
        self._jobs[job.id] = job
        job.task = asyncio.create_task(self._run(job))
        return job

    def get(self, job_id: str, *, user_id: int) -> ResearchJob | None:
        job = self._jobs.get(job_id)
        if job is None or job.user_id != user_id:
            return None
        return job

    async def stop(self, job: ResearchJob) -> None:
        if job.task and not job.task.done():
            job.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await job.task
        job.status = "stopped"
        await self._emit(job, "stopped", {"message": "研究已停止。"})

    async def stream(self, job: ResearchJob, *, cursor: int = 0):
        index = max(0, cursor)
        while True:
            async with job.condition:
                while index >= len(job.events) and job.status not in {"done", "error", "stopped"}:
                    await job.condition.wait()
                while index < len(job.events):
                    event = job.events[index]
                    index += 1
                    yield json.dumps({"index": index, **event}, ensure_ascii=False) + "\n"
                if job.status in {"done", "error", "stopped"}:
                    break

    async def _run(self, job: ResearchJob) -> None:
        try:
            job.status = "running"
            await self._emit(
                job,
                "started",
                {
                    "jobId": job.id,
                    "query": job.query,
                    "breadth": job.plan.breadth,
                    "depth": job.plan.depth,
                    "mode": job.plan.mode,
                    "rationale": job.plan.rationale,
                },
            )

            async def on_progress(progress: ResearchProgress) -> None:
                await self._emit(job, "progress", asdict(progress))

            manager = ResearchManager(user_id=job.user_id, session_id=job.session_id)
            result = await manager.research(
                job.research_query,
                breadth=job.plan.breadth,
                depth=job.plan.depth,
                on_progress=on_progress,
            )
            state = manager.last_state
            await self._emit(
                job,
                "summary",
                {
                    "learnings": result.learnings,
                    "visitedUrls": result.visited_urls,
                    "sources": sources_from_state(state),
                    "completedQueries": state.completed_queries if state else [],
                    "failedQueries": failed_queries_payload(state),
                },
            )
            if state is None:
                raise RuntimeError("Research manager did not produce a state.")
            await self._emit(job, "writing", {"message": "正在综合最终报告并进行质量检查。"})
            output = await manager.write(state, mode=job.plan.mode)
            self._conversations.append(
                user_id=job.user_id,
                session_id=job.session_id,
                role="assistant",
                content=output,
            )
            await maybe_update_session_summary(
                self._conversations,
                user_id=job.user_id,
                session_id=job.session_id,
                force=True,
            )
            await self._emit(
                job,
                "final",
                {
                    "output": output,
                    "reviewScore": state.review_score,
                    "reviewIssues": state.review_issues,
                    "sources": sources_from_state(state),
                },
            )
            job.status = "done"
        except asyncio.CancelledError:
            job.status = "stopped"
            raise
        except Exception as exc:
            logger.exception("Background research job failed")
            job.status = "error"
            message = user_error_message(exc)
            self._conversations.append(
                user_id=job.user_id,
                session_id=job.session_id,
                role="assistant",
                content=f"研究没有完成：{message}",
            )
            await maybe_update_session_summary(
                self._conversations,
                user_id=job.user_id,
                session_id=job.session_id,
            )
            await self._emit(
                job,
                "error",
                {
                    "message": message,
                    "type": type(exc).__name__,
                },
            )
        finally:
            async with job.condition:
                job.updated_at = time.time()
                job.condition.notify_all()

    async def _emit(self, job: ResearchJob, event: str, data: dict[str, Any]) -> None:
        async with job.condition:
            job.events.append({"event": event, "data": data})
            job.updated_at = time.time()
            job.condition.notify_all()
