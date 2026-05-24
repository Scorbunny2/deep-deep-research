from __future__ import annotations

from deep_research.review.models import RedReview
from deep_research.schemas import FinalAnswer, FinalReport, ProcessedSearch, SerpQueries
from deep_research.search import SearchItem, SearchResult


class BasicResearchLLM:
    def __init__(
        self,
        *,
        query: str,
        goal: str,
        claim: str,
        followups: list[str] | None = None,
        final_answer: str | None = None,
        final_report: str | None = None,
    ) -> None:
        self.query = query
        self.goal = goal
        self.claim = claim
        self.followups = followups or []
        self.final_answer = final_answer or claim
        self.final_report = final_report or f"{claim} [S1]."

    async def generate_json(self, prompt, schema):
        if schema is SerpQueries:
            return SerpQueries.model_validate(
                {"queries": [{"query": self.query, "researchGoal": self.goal}]}
            )
        if schema is ProcessedSearch:
            return ProcessedSearch.model_validate(
                {
                    "learnings": [self.claim],
                    "evidence": [
                        {
                            "claim": self.claim,
                            "sourceIndex": 1,
                            "quote": self.claim,
                            "confidence": "high",
                        }
                    ],
                    "followUpQuestions": self.followups,
                }
            )
        if schema is FinalAnswer:
            return FinalAnswer.model_validate({"exactAnswer": self.final_answer})
        if schema is FinalReport:
            return FinalReport.model_validate({"reportMarkdown": self.final_report})
        raise AssertionError(f"Unexpected schema: {schema}")


class StaticSearch:
    def __init__(self, *, url: str, markdown: str, title: str | None = None) -> None:
        self.url = url
        self.markdown = markdown
        self.title = title

    async def search(self, query, limit=5, timeout_ms=15_000):
        return SearchResult(
            data=[SearchItem(url=self.url, markdown=self.markdown, title=self.title)]
        )


class PassingRedBlueReviewer:
    threshold = 0.85

    async def review_and_revise(self, state, output, *, mode="report"):
        return output, RedReview.model_validate({"score": 0.9, "passed": True, "issues": []})
