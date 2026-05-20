from __future__ import annotations

from .config import get_settings
from .llm import LLM
from .schemas import FinalAnswer, FinalReport
from .text import trim_prompt


async def write_final_report(
    prompt: str,
    learnings: list[str],
    visited_urls: list[str],
    *,
    llm: LLM | None = None,
) -> str:
    llm = llm or LLM()
    settings = get_settings()
    learnings_text = "\n".join(f"- {learning}" for learning in learnings)
    result = await llm.generate_json(
        prompt=trim_prompt(
            "Given the following prompt from the user, write a final report in Markdown using the "
            "learnings from research. Make it detailed, include all important learnings, and keep "
            "claims traceable to the gathered evidence.\n\n"
            f"Prompt:\n{prompt}\n\nLearnings:\n{learnings_text}",
            settings.context_size,
        ),
        schema=FinalReport,
    )
    sources = "\n".join(f"- {url}" for url in visited_urls)
    return f"{result.report_markdown}\n\n## Sources\n\n{sources}\n"


async def write_final_answer(
    prompt: str,
    learnings: list[str],
    *,
    llm: LLM | None = None,
) -> str:
    llm = llm or LLM()
    settings = get_settings()
    learnings_text = "\n".join(f"- {learning}" for learning in learnings)
    result = await llm.generate_json(
        prompt=trim_prompt(
            "Given the following prompt from the user, write a final answer using the learnings "
            "from research. Follow the format requested by the prompt. Be concise and do not add "
            "extra text beyond the answer.\n\n"
            f"Prompt:\n{prompt}\n\nLearnings:\n{learnings_text}",
            settings.context_size,
        ),
        schema=FinalAnswer,
    )
    return result.exact_answer
