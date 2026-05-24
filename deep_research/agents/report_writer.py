from __future__ import annotations

from ..llm import LLM
from ..models import ResearchState
from ..writer import write_final_answer, write_final_report


class ReportWriter:
    """Specialist that writes the final user-facing output from manager-owned state."""

    def __init__(self, llm: LLM | None = None) -> None:
        self.llm = llm or LLM()

    async def write(self, state: ResearchState, *, mode: str = "report") -> str:
        if mode == "answer":
            return await write_final_answer(state.user_query, state.learnings, llm=self.llm)
        return await write_final_report(
            state.user_query,
            state.learnings,
            state.visited_urls,
            evidence=state.evidence,
            errors=state.errors,
            llm=self.llm,
        )
