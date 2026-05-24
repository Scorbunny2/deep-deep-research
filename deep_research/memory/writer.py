from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from ..models import EvidenceChunk, ResearchState
from .serialization import now_utc, stable_id, to_jsonable
from .store import MemoryStore


class MemoryWriter:
    factual_memory_threshold = 0.85

    def __init__(self, store: MemoryStore | None = None, *, user_id: int | None = None) -> None:
        self.store = store or MemoryStore(user_id=user_id)

    def save_state(
        self,
        state: ResearchState,
        *,
        status: str,
        final_output_path: str | None = None,
    ) -> str:
        run_id = state.run_id or uuid4().hex
        state.run_id = run_id
        now = now_utc()
        state_json = json.dumps(to_jsonable(state), ensure_ascii=False, indent=2)
        self.store.upsert_run(
            run_id=run_id,
            user_query=state.user_query,
            status=status,
            state_json=state_json,
            final_output_path=final_output_path,
            created_at=state.created_at or now,
            updated_at=now,
        )
        state.created_at = state.created_at or now
        state.updated_at = now
        run_path = self.store.runs_dir / f"{run_id}.json"
        run_path.write_text(state_json, encoding="utf-8")
        return run_id

    def save_evidence(self, state: ResearchState) -> None:
        run_id = state.run_id or self.save_state(state, status="running")
        for index, evidence in enumerate(state.evidence):
            content_hash = stable_id("evidence", evidence.claim, evidence.source_url or "")
            if self.store.has_content_hash("evidence", content_hash):
                continue
            evidence_id = stable_id(run_id, content_hash, str(index))
            raw_path = self._write_raw_evidence(evidence_id, evidence)
            self.store.insert_evidence(
                evidence_id=evidence_id,
                run_id=run_id,
                url=evidence.source_url,
                title=evidence.source_title,
                claim=evidence.claim,
                raw_path=str(raw_path),
                source_type=evidence.source_type,
                source_quality=evidence.source_quality,
                content_hash=content_hash,
                created_at=now_utc(),
            )

    def summarize_run(
        self,
        state: ResearchState,
        *,
        final_output_path: str | None = None,
    ) -> str:
        run_id = self.save_state(state, status="completed", final_output_path=final_output_path)
        self.save_evidence(state)
        summary = self._build_summary(state, run_id, final_output_path)
        memory_type = "episode" if self._passes_factual_memory_gate(state) else "diagnostic"
        self.store.insert_memory(
            memory_id=stable_id(memory_type, run_id),
            memory_type=memory_type,
            content=summary,
            source=f"run:{run_id}",
            content_hash=stable_id(memory_type, summary),
            created_at=now_utc(),
        )
        self.save_failures(state)
        self._update_index(state, run_id, summary)
        return run_id

    def _passes_factual_memory_gate(self, state: ResearchState) -> bool:
        if state.review_score is None:
            return True
        return state.review_score >= self.factual_memory_threshold and not _has_high_severity_issue(
            state.review_issues
        )

    def save_failures(self, state: ResearchState) -> None:
        run_id = state.run_id or self.save_state(state, status="running")
        for failed_query in state.failed_queries:
            failure_id = stable_id("failed-query", run_id, failed_query.query, failed_query.error)
            self.store.insert_failed_query(
                failure_id=failure_id,
                run_id=run_id,
                query=failed_query.query,
                error=failed_query.error,
                retry_count=failed_query.retry_count,
                created_at=now_utc(),
            )
            content = (
                f"Failed query: {failed_query.query}\n"
                f"Error: {failed_query.error}\n"
                f"Retry count: {failed_query.retry_count}"
            )
            content_hash = stable_id("failure", content)
            memory_id = stable_id("failure-memory", self.store.user_id or "global", content)
            self.store.insert_memory(
                memory_id=memory_id,
                memory_type="failure",
                content=content,
                source=f"run:{run_id}",
                content_hash=content_hash,
                created_at=now_utc(),
            )

    def _write_raw_evidence(self, evidence_id: str, evidence: EvidenceChunk) -> Path:
        path = self.store.raw_dir / f"{evidence_id}.md"
        if not path.exists():
            path.write_text(
                f"# Evidence\n\n"
                f"Claim: {evidence.claim}\n\n"
                f"Quote: {evidence.quote or 'unknown'}\n\n"
                f"Title: {evidence.source_title or 'unknown'}\n\n"
                f"Source: {evidence.source_url or 'unknown'}\n\n"
                f"Source index: {evidence.source_index or 'unknown'}\n\n"
                f"Confidence: {evidence.confidence}\n",
                encoding="utf-8",
            )
        return path

    def _build_summary(
        self,
        state: ResearchState,
        run_id: str,
        final_output_path: str | None,
    ) -> str:
        lines = [
            f"Run {run_id}: {state.user_query}",
            f"- Learnings: {len(state.learnings)}",
            f"- Evidence: {len(state.evidence)}",
            f"- Visited URLs: {len(state.visited_urls)}",
            f"- Completed queries: {len(state.completed_queries)}",
            f"- Failed queries: {len(state.failed_queries)}",
            f"- Errors: {len(state.errors)}",
        ]
        if state.review_score is not None:
            lines.append(f"- Review score: {state.review_score:.2f}")
        if state.review_issues:
            lines.append("- Review issues: " + "; ".join(state.review_issues[:3]))
        if state.failed_queries:
            lines.append(
                "- Failed query examples: "
                + "; ".join(failed.query for failed in state.failed_queries[:3])
            )
        if final_output_path:
            lines.append(f"- Final output: {final_output_path}")
        return "\n".join(lines)

    def _update_index(self, state: ResearchState, run_id: str, summary: str) -> None:
        index_path = self.store.index_path
        current = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Memory Index\n"
        marker = f"- {state.updated_at or now_utc()}: {state.user_query[:120]} -> runs/{run_id}.json"
        lesson_lines = []
        if state.errors or state.failed_queries:
            lesson_lines.append(
                "- Recent run had recoverable errors; inspect failed queries before rerunning similar tasks."
            )
        if state.visited_urls:
            lesson_lines.append(
                f"- Recent run gathered {len(state.visited_urls)} source URLs and {len(state.learnings)} learnings."
            )
        addition = "\n\n## Latest Saved Run\n" + marker + "\n\n" + summary + "\n"
        if lesson_lines:
            addition += "\n## Latest Lessons\n" + "\n".join(lesson_lines) + "\n"
        if marker not in current:
            index_path.write_text(current.rstrip() + addition, encoding="utf-8")


def _has_high_severity_issue(issues: list[str]) -> bool:
    return any(issue.casefold().startswith("[high]") for issue in issues)
