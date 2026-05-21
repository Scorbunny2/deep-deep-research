from __future__ import annotations

from dataclasses import dataclass

from .models import EvidenceChunk


@dataclass(frozen=True)
class SourceRef:
    source_id: str
    url: str
    claim: str = ""
    quote: str = ""


def build_source_refs(
    visited_urls: list[str],
    evidence: list[EvidenceChunk],
) -> list[SourceRef]:
    urls: list[str] = []
    claims_by_url: dict[str, str] = {}
    quotes_by_url: dict[str, str] = {}
    for item in evidence:
        if item.source_url:
            if item.source_url not in urls:
                urls.append(item.source_url)
            claims_by_url.setdefault(item.source_url, item.claim)
            if item.quote:
                quotes_by_url.setdefault(item.source_url, item.quote)
    for url in visited_urls:
        if url and url not in urls:
            urls.append(url)
    return [
        SourceRef(
            source_id=f"S{index}",
            url=url,
            claim=claims_by_url.get(url, ""),
            quote=quotes_by_url.get(url, ""),
        )
        for index, url in enumerate(urls, start=1)
    ]
