from __future__ import annotations

import re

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
    errors: list[str] | None = None,
    llm: LLM | None = None,
) -> str:
    llm = llm or LLM()
    settings = get_settings()
    learnings_text = "\n".join(f"- {learning}" for learning in learnings)
    source_refs = build_source_refs(visited_urls, evidence or [])
    if not source_refs:
        return _insufficient_sources_report(prompt, errors or [])

    evidence_text = "\n".join(
        f"- [{source.source_id}] {source.claim} "
        f"Quote: {source.quote or 'not captured'} Source: {source.url}"
        for source in source_refs
        if source.claim
    )
    sources_text = "\n".join(f"- [{source.source_id}] {source.url}" for source in source_refs)
    errors_text = "\n".join(f"- {error}" for error in errors or [])
    report = await _generate_markdown_report(
        llm,
        trim_prompt(
            "Given the following prompt from the user, write a final report in Markdown using the "
            "learnings from research. Return Markdown only; do not wrap the report in JSON, XML, "
            "code fences, or explanatory prefaces. Make it detailed, include all important "
            "learnings, and keep claims traceable to the gathered evidence. Use inline citations "
            "in the body whenever making factual or comparative claims, using the exact source ids "
            "like [S1], [S2]. Do not cite only in the final source list; citations must appear next "
            "to the claims they support. If evidence is insufficient or searches failed, still "
            "produce a useful Markdown report: explain what was searched, what could not be "
            "verified, plausible interpretations of the user's wording, and what additional "
            "context would make the research actionable. Do not invent facts.\n\n"
            f"Prompt:\n{prompt}\n\n"
            f"Learnings:\n{learnings_text or '- No reliable learnings were extracted.'}\n\n"
            f"Search or processing errors:\n{errors_text or '- None'}\n\n"
            f"Evidence with source ids:\n{evidence_text or sources_text or '- No sources captured.'}",
            settings.context_size,
        ),
    )
    body = _strip_existing_source_sections(_strip_markdown_fence(report)).strip()
    source_section = sources_text or "- No sources captured."
    return f"{body}\n\n## Sources\n\n{source_section}\n"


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


async def _generate_markdown_report(llm: LLM, prompt: str) -> str:
    if hasattr(llm, "generate_text"):
        return await llm.generate_text(prompt)
    result = await llm.generate_json(prompt=prompt, schema=FinalReport)
    return result.report_markdown


def _strip_markdown_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return text
    lines = stripped.splitlines()
    if len(lines) >= 2 and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1])
    return text


def _strip_existing_source_sections(text: str) -> str:
    lines = text.strip().splitlines()
    for index, line in enumerate(lines):
        if _is_source_heading(line):
            return _strip_trailing_rules("\n".join(lines[:index]))
    return _strip_trailing_rules(text)


def _is_source_heading(line: str) -> bool:
    normalized = line.strip().strip("*# ").strip()
    return normalized.lower() in {
        "sources",
        "source",
        "references",
        "reference",
        "参考来源",
        "来源",
        "参考资料",
        "引用来源",
    }


def _strip_trailing_rules(text: str) -> str:
    return re.sub(r"(?:\n\s*(?:-{3,}|\*{3,}|_{3,})\s*)+$", "", text.strip())


def _insufficient_sources_report(prompt: str, errors: list[str]) -> str:
    topic = _latest_research_topic(prompt)
    lines = [
        f"# 研究没有完成：{topic}",
        "",
        "本次运行没有获取到可引用的网页来源，因此没有生成正式研究报告。",
        "",
        "## 发生了什么",
        "",
        "- 搜索或抓取阶段没有返回可用于引用的网页内容。",
        "- 系统已阻止将会话历史、模型常识或无来源文本当作研究证据。",
        "- 请点击更新重试，或调整搜索服务配置后重新运行。",
    ]
    if errors:
        lines.extend(
            [
                "",
                "## 失败的查询",
                "",
                *[f"- {error}" for error in errors[:12]],
            ]
        )
    lines.extend(["", "## Sources", "", "- No citable web sources captured."])
    return "\n".join(lines) + "\n"


def _latest_research_topic(prompt: str) -> str:
    for marker in ("最新研究问题:", "当前问题:"):
        if marker in prompt:
            _, _, after = prompt.partition(marker)
            topic = after.strip().splitlines()[0].strip()
            if topic:
                return topic[:80]
    compact = " ".join(prompt.split())
    return compact[:80] or "未命名研究"
