from __future__ import annotations

from ..llm import LLM
from ..models import PlannedQuery
from ..schemas import SerpQueries


class QueryPlanner:
    """Specialist that turns research context into concrete web search queries."""

    def __init__(self, llm: LLM | None = None) -> None:
        self.llm = llm or LLM()

    async def plan(
        self,
        query: str,
        *,
        breadth: int,
        learnings: list[str] | None = None,
        gaps: list[str] | None = None,
    ) -> list[PlannedQuery]:
        context_parts: list[str] = []
        if learnings:
            context_parts.append("Existing learnings:\n" + "\n".join(f"- {item}" for item in learnings))
        if gaps:
            context_parts.append("Open research gaps:\n" + "\n".join(f"- {item}" for item in gaps))

        context = "\n\n".join(context_parts)
        prompt = (
            "You are the query planning specialist in a deep research system. Given the user's "
            "research goal and any existing context, generate focused SERP queries. Each query "
            "should have a clear research goal and should avoid duplicating previous work.\n\n"
            f"Return at most {breadth} queries.\n\n"
            f"Research goal:\n{query}"
        )
        if context:
            prompt += f"\n\nContext:\n{context}"

        result = await self.llm.generate_json(prompt=prompt, schema=SerpQueries)
        return [
            PlannedQuery(query=item.query, research_goal=item.research_goal, priority=index)
            for index, item in enumerate(result.queries[:breadth])
        ]
