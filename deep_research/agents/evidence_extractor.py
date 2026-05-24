from __future__ import annotations

import logging

from ..config import get_settings
from ..llm import LLM
from ..models import EvidenceChunk, ExtractionResult
from ..memory.source_quality import classify_source
from ..schemas import ProcessedSearch
from ..search import SearchResult
from ..text import trim_prompt

logger = logging.getLogger(__name__)


class EvidenceExtractor:
    """Specialist that distills scraped documents into evidence and follow-up questions."""

    def __init__(self, llm: LLM | None = None) -> None:
        self.llm = llm or LLM()

    async def extract(
        self,
        query: str,
        result: SearchResult,
        *,
        num_learnings: int = 3,
        num_follow_up_questions: int = 3,
    ) -> ExtractionResult:
        settings = get_settings()
        documents = [
            item
            for item in result.data
            if item.markdown and item.markdown.strip()
        ]
        if not documents:
            logger.warning("No extractable documents for query: %s", query)
            return ExtractionResult(evidence=[], follow_up_questions=[])

        contents = [
            (
                f"[D{index}] URL: {item.url or 'unknown'}\n"
                f"Title: {item.title or 'unknown'}\n"
                f"Content:\n{trim_prompt(item.markdown or '', 25_000)}"
            )
            for index, item in enumerate(documents, start=1)
        ]
        logger.info("Ran %s and found %s markdown documents", query, len(contents))

        processed = await self.llm.generate_json(
            prompt=trim_prompt(
                "You are the evidence extraction specialist in a deep research system. Given "
                "webpage contents from a SERP search, extract concise, information-dense evidence. "
                "Each evidence item must include a claim, the 1-based sourceIndex matching the "
                "document label [D1], [D2], etc., a short supporting quote copied or tightly "
                "paraphrased from that document, and a confidence value low|medium|high. "
                "Do not assign a claim to a source unless that source supports it. If unsure, "
                "use low confidence and explain the uncertainty in the claim.\n\n"
                f"Return at most {num_learnings} evidence items and {num_follow_up_questions} "
                "follow-up questions. Also fill learnings with the evidence claims for backward "
                "compatibility.\n\n"
                f"SERP query: {query}\n\n"
                f"Contents:\n{chr(10).join(contents)}",
                settings.context_size,
            ),
            schema=ProcessedSearch,
        )

        urls = [item.url for item in documents if item.url]
        fallback_url = urls[0] if urls else None
        evidence: list[EvidenceChunk] = []
        processed_evidence = processed.evidence or [
            _legacy_evidence(index, learning)
            for index, learning in enumerate(processed.learnings, start=1)
        ]
        for item in processed_evidence[:num_learnings]:
            source_index = _clamp_source_index(item.source_index, len(documents))
            source_document = documents[source_index - 1] if documents and source_index else None
            source_url = source_document.url if source_document and source_document.url else fallback_url
            source_type, source_quality = classify_source(source_url)
            evidence.append(
                EvidenceChunk(
                    claim=item.claim,
                    source_url=source_url,
                    source_title=source_document.title if source_document else None,
                    quote=item.quote,
                    source_index=source_index,
                    confidence=item.confidence,
                    source_type=source_type,
                    source_quality=source_quality,
                )
            )
        return ExtractionResult(
            evidence=evidence,
            follow_up_questions=processed.follow_up_questions,
        )


def _clamp_source_index(source_index: int, document_count: int) -> int | None:
    if document_count <= 0:
        return None
    if source_index < 1:
        return 1
    if source_index > document_count:
        return document_count
    return source_index


def _legacy_evidence(index: int, learning: str):
    from ..schemas import ProcessedEvidence

    return ProcessedEvidence.model_validate(
        {
            "claim": learning,
            "sourceIndex": max(1, index),
            "quote": "",
            "confidence": "medium",
        }
    )
