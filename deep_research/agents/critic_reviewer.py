from __future__ import annotations

from ..models import ResearchState, ReviewResult


class CriticReviewer:
    """Lightweight quality gate for generated outputs."""

    async def review(self, state: ResearchState, output: str, *, mode: str = "report") -> ReviewResult:
        issues: list[str] = []
        if not output.strip():
            issues.append("Output is empty.")
        if not state.learnings:
            issues.append("No learnings were gathered.")
        if mode == "report" and state.visited_urls and "Sources" not in output:
            issues.append("Report does not include a sources section.")
        return ReviewResult(passed=not issues, issues=issues)
