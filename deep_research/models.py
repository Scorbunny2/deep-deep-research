from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field


@dataclass
class ResearchProgress:
    current_depth: int
    total_depth: int
    current_breadth: int
    total_breadth: int
    is_root: bool = True
    total_queries: int = 0
    completed_queries: int = 0
    current_query: str | None = None
    plan_steps: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ResearchResult:
    learnings: list[str]
    visited_urls: list[str]


ProgressCallback = Callable[[ResearchProgress], None | Awaitable[None]]


@dataclass(frozen=True)
class PlannedQuery:
    query: str
    research_goal: str
    priority: int = 0


@dataclass(frozen=True)
class EvidenceChunk:
    claim: str
    source_url: str | None = None
    source_title: str | None = None
    quote: str = ""
    source_index: int | None = None
    confidence: str = "medium"
    source_type: str | None = None
    source_quality: float = 0.5


@dataclass(frozen=True)
class FailedQuery:
    query: str
    error: str
    retry_count: int = 0


@dataclass(frozen=True)
class ExtractionResult:
    evidence: list[EvidenceChunk]
    follow_up_questions: list[str]


@dataclass(frozen=True)
class ResearchGap:
    gap: str
    follow_up_query: str
    importance: int = 1


@dataclass(frozen=True)
class ReviewResult:
    passed: bool
    issues: list[str] = field(default_factory=list)
    required_followups: list[str] = field(default_factory=list)


@dataclass
class ResearchState:
    user_query: str
    current_goal: str
    breadth: int
    depth: int
    run_id: str | None = None
    learnings: list[str] = field(default_factory=list)
    evidence: list[EvidenceChunk] = field(default_factory=list)
    visited_urls: list[str] = field(default_factory=list)
    pending_queries: list[PlannedQuery] = field(default_factory=list)
    completed_queries: list[str] = field(default_factory=list)
    failed_queries: list[FailedQuery] = field(default_factory=list)
    gaps: list[ResearchGap] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    final_output: str | None = None
    review_score: float | None = None
    review_issues: list[str] = field(default_factory=list)
    created_at: str | None = None
    updated_at: str | None = None
