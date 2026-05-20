from __future__ import annotations

from ..models import ResearchGap, ResearchState


class GapAnalyzer:
    """Specialist that converts follow-up questions into prioritized research gaps."""

    async def analyze(
        self,
        state: ResearchState,
        *,
        follow_up_questions: list[str],
        depth_remaining: int,
    ) -> list[ResearchGap]:
        if depth_remaining <= 0:
            return []
        return [
            ResearchGap(gap=question, follow_up_query=question, importance=index + 1)
            for index, question in enumerate(follow_up_questions)
            if question.strip()
        ]
