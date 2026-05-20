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
        contents = [trim_prompt(item.markdown or "", 25_000) for item in documents]
        logger.info("Ran %s and found %s markdown documents", query, len(contents))

        processed = await self.llm.generate_json(
            prompt=trim_prompt(
                "You are the evidence extraction specialist in a deep research system. Given "
                "webpage contents from a SERP search, extract concise, information-dense "
                "learnings and follow-up research questions. Each learning should include "
                "specific entities, dates, metrics, or numbers when available.\n\n"
                f"Return at most {num_learnings} learnings and {num_follow_up_questions} "
                "follow-up questions.\n\n"
                f"SERP query: {query}\n\n"
                f"Contents:\n{chr(10).join(contents)}",
                settings.context_size,
            ),
            schema=ProcessedSearch,
        )

        urls = [item.url for item in documents if item.url]
        fallback_url = urls[0] if urls else None
        evidence: list[EvidenceChunk] = []
        for index, learning in enumerate(processed.learnings):
            source_document = documents[index % len(documents)] if documents else None
            source_url = source_document.url if source_document and source_document.url else fallback_url
            source_type, source_quality = classify_source(source_url)
            evidence.append(
                EvidenceChunk(
                    claim=learning,
                    source_url=source_url,
                    source_title=source_document.title if source_document else None,
                    source_type=source_type,
                    source_quality=source_quality,
                )
            )
        return ExtractionResult(
            evidence=evidence,
            follow_up_questions=processed.follow_up_questions,
        )
