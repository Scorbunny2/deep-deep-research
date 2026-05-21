from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..models import ResearchState


@dataclass(frozen=True)
class BenchCase:
    id: str
    domain: str
    query: str
    difficulty: str = "medium"
    expected_facts: list[str] = field(default_factory=list)
    expected_dimensions: list[str] = field(default_factory=list)
    min_sources: int = 3
    min_evidence: int = 5
    tags: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BenchCase":
        return cls(
            id=str(data["id"]),
            domain=str(data["domain"]),
            query=str(data["query"]),
            difficulty=str(data.get("difficulty", "medium")),
            expected_facts=list(data.get("expected_facts", [])),
            expected_dimensions=list(data.get("expected_dimensions", [])),
            min_sources=int(data.get("min_sources", 3)),
            min_evidence=int(data.get("min_evidence", 5)),
            tags=list(data.get("tags", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "domain": self.domain,
            "query": self.query,
            "difficulty": self.difficulty,
            "expected_facts": self.expected_facts,
            "expected_dimensions": self.expected_dimensions,
            "min_sources": self.min_sources,
            "min_evidence": self.min_evidence,
            "tags": self.tags,
        }


@dataclass(frozen=True)
class BenchScore:
    overall: float
    fact_coverage: float
    dimension_coverage: float
    citation_coverage: float
    evidence_coverage: float
    source_diversity: float
    failure_recovery: float
    red_blue: float
    unsupported_claim_penalty: float
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall": self.overall,
            "fact_coverage": self.fact_coverage,
            "dimension_coverage": self.dimension_coverage,
            "citation_coverage": self.citation_coverage,
            "evidence_coverage": self.evidence_coverage,
            "source_diversity": self.source_diversity,
            "failure_recovery": self.failure_recovery,
            "red_blue": self.red_blue,
            "unsupported_claim_penalty": self.unsupported_claim_penalty,
            "details": self.details,
        }


@dataclass(frozen=True)
class BenchResult:
    case: BenchCase
    score: BenchScore
    run_id: str | None
    output_path: str | None
    duration_seconds: float
    state: ResearchState | None = None
    error: str | None = None
    memory_mode: str = "on"

    def to_dict(self, *, include_state: bool = False) -> dict[str, Any]:
        row: dict[str, Any] = {
            "case": self.case.to_dict(),
            "score": self.score.to_dict(),
            "run_id": self.run_id,
            "output_path": self.output_path,
            "duration_seconds": self.duration_seconds,
            "error": self.error,
            "memory_mode": self.memory_mode,
        }
        if include_state and self.state is not None:
            row["state"] = {
                "learnings": self.state.learnings,
                "visited_urls": self.state.visited_urls,
                "completed_queries": self.state.completed_queries,
                "failed_queries": [failure.__dict__ for failure in self.state.failed_queries],
                "errors": self.state.errors,
                "review_score": self.state.review_score,
                "review_issues": self.state.review_issues,
            }
        return row
