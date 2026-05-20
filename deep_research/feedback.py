from __future__ import annotations

from .llm import LLM
from .schemas import FeedbackQuestions


async def generate_feedback(
    query: str,
    *,
    num_questions: int = 3,
    llm: LLM | None = None,
) -> list[str]:
    llm = llm or LLM()
    result = await llm.generate_json(
        prompt=(
            "Given the following query from the user, ask follow-up questions to clarify the "
            f"research direction. Return a maximum of {num_questions} questions, but fewer if the "
            f"original query is clear.\n\nQuery: {query}"
        ),
        schema=FeedbackQuestions,
    )
    return result.questions[:num_questions]
