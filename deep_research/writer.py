from __future__ import annotations

from .citations import build_source_refs
from .config import get_settings
from .llm import LLM
from .models import EvidenceChunk
from .schemas import FinalAnswer, FinalReport
from .text import trim_prompt


async def write_final_report(
    prompt: str,
    learnings: list[str],
    visited_urls: list[str],
    *,
    evidence: list[EvidenceChunk] | None = None,
    llm: LLM | None = None,
) -> str:
    llm = llm or LLM()
    settings = get_settings()
    learnings_text = "\n".join(f"- {learning}" for learning in learnings)
    source_refs = build_source_refs(visited_urls, evidence or [])
    evidence_text = "\n".join(
        f"- [{source.source_id}] {source.claim} "
        f"Quote: {source.quote or 'not captured'} Source: {source.url}"
        for source in source_refs
        if source.claim
    )
    sources_text = "\n".join(f"- [{source.source_id}] {source.url}" for source in source_refs)
    result = await llm.generate_json(
        prompt=trim_prompt(
            "Given the following prompt from the user, write a final report in Markdown using the "
            "learnings from research. Make it detailed, include all important learnings, and keep "
            "claims traceable to the gathered evidence. Use inline citations in the body whenever "
            "making factual or comparative claims, using the exact source ids like [S1], [S2]. "
            "Do not cite only in the final source list; citations must appear next to the claims "
            "they support. If evidence is insufficient, say so instead of inventing details.\n\n"
            f"Prompt:\n{prompt}\n\n"
            f"Learnings:\n{learnings_text}\n\n"
            f"Evidence with source ids:\n{evidence_text or sources_text}",
            settings.context_size,
        ),
        schema=FinalReport,
    )
    return f"{result.report_markdown}\n\n## Sources\n\n{sources_text}\n"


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
