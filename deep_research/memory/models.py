from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ResearchRunRecord:
    id: str
    user_query: str
    status: str
    state_json: str
    final_output_path: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class EvidenceRecord:
    id: str
    run_id: str
    url: str | None
    title: str | None
    claim: str
    raw_path: str | None
    created_at: str


@dataclass(frozen=True)
class MemoryRecord:
    id: str
    type: str
    content: str
    source: str | None
    created_at: str
