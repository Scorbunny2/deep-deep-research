from __future__ import annotations

from ..llm import LLM
from ..models import PlannedQuery
from ..schemas import SerpQueries
from .entity_coverage import ensure_entity_coverage

MAX_SERP_QUERY_CHARS = 180
MAX_GOAL_CHARS = 120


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
        latest_goal, conversation_context = _split_latest_goal(query)
        context_parts: list[str] = []
        if conversation_context:
            context_parts.append(
                "Conversation context for disambiguation only. Do not copy it into search queries:\n"
                + conversation_context
            )
        if learnings:
            context_parts.append("Existing learnings:\n" + "\n".join(f"- {item}" for item in learnings))
        if gaps:
            context_parts.append("Open research gaps:\n" + "\n".join(f"- {item}" for item in gaps))

        context = "\n\n".join(context_parts)
        prompt = (
            "You are the query planning specialist in a deep research system. Given the user's "
            "research goal and any existing context, generate focused SERP queries. Each query "
            "should have a clear research goal and should avoid duplicating previous work. "
            "Write researchGoal as a short user-facing checklist item in the same language as "
            "the user's latest question. Keep it concrete and under 24 words when possible. "
            "Avoid internal instructions such as 'cover every explicitly requested entity' unless "
            "that phrasing is directly useful to the user. "
            "When the user input is short, colloquial, or ambiguous, do not fail and do not ask "
            "a follow-up question in JSON. Instead, generate cautious exploratory search queries "
            "that preserve the exact user wording and cover likely interpretations, such as "
            "people, products, works, communities, aliases, or Chinese/English variants. Mark the "
            "research goal as exploratory and uncertainty-aware. "
            "If conversation context is provided, use it only to resolve pronouns, missing nouns, "
            "or already-covered points. Never paste previous reports, URLs, citations, or long "
            "context fragments into a web search query. "
            "Preserve every named framework, company, product, paper, or person explicitly "
            "requested by the latest user question across the query set; do not drop a requested comparison target "
            "just because evidence may be sparse. For comparison tasks, include all requested "
            "entities in at least one broad comparison query, then use narrower follow-up queries "
            "for missing or weakly covered entities.\n\n"
            "Return only queries that can be searched on the web. Do not answer the user's question "
            "inside the query plan. Use exact JSON fields required by the schema: query and "
            "researchGoal.\n\n"
            f"Return at most {breadth} queries.\n\n"
            f"Latest research goal:\n{latest_goal}"
        )
        if context:
            prompt += f"\n\nContext:\n{context}"

        result = await self.llm.generate_json(prompt=prompt, schema=SerpQueries)
        planned = [
            PlannedQuery(
                query=_compact_search_query(item.query),
                research_goal=_compact_goal(item.research_goal),
                priority=index,
            )
            for index, item in enumerate(result.queries[:breadth])
        ]
        return ensure_entity_coverage(latest_goal, planned, breadth=breadth)


def _split_latest_goal(query: str) -> tuple[str, str]:
    text = query.strip()
    for marker in ("最新研究问题:", "当前问题:"):
        if marker in text:
            before, _, after = text.partition(marker)
            latest, separator, context = after.partition("\n\n")
            if latest.strip():
                return latest.strip(), (before + separator + context).strip()
    return text, ""


def _compact_search_query(query: str) -> str:
    compact = " ".join(str(query).split())
    if len(compact) <= MAX_SERP_QUERY_CHARS:
        return compact
    return compact[:MAX_SERP_QUERY_CHARS].rstrip(" ,，、;；:/")


def _compact_goal(goal: str) -> str:
    compact = " ".join(str(goal).split())
    if len(compact) <= MAX_GOAL_CHARS:
        return compact
    return compact[:MAX_GOAL_CHARS].rstrip(" ,，、;；:/")
