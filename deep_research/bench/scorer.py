from __future__ import annotations

import re
from urllib.parse import urlparse

from ..citations import build_source_refs
from ..models import ResearchState
from .models import BenchCase, BenchScore


EXPECTATION_ALIASES = {
    "编排": ["orchestration", "workflow", "graph", "handoff", "groupchat"],
    "状态管理": ["state management", "state", "checkpoint", "checkpointing", "persistence"],
    "工具调用": ["tool calling", "tool", "function calling", "function_tool"],
    "错误恢复": ["error recovery", "recovery", "retry", "rollback", "failure recovery"],
    "可观测性": ["observability", "tracing", "trace", "logging", "langsmith"],
    "生产部署": ["production deployment", "deployment", "production"],
    "适用场景": ["use case", "scenario", "recommendation", "suitable", "适合"],
}


def score_case(case: BenchCase, state: ResearchState | None, output: str) -> BenchScore:
    if state is None:
        return BenchScore(
            overall=0.0,
            fact_coverage=0.0,
            dimension_coverage=0.0,
            citation_coverage=0.0,
            evidence_coverage=0.0,
            source_diversity=0.0,
            failure_recovery=0.0,
            red_blue=0.0,
            unsupported_claim_penalty=1.0,
            details={"error": "missing state"},
        )

    text = _normalize(" ".join([output, *state.learnings]))
    facts_hit = _coverage(case.expected_facts, text)
    dimensions_hit = _coverage(case.expected_dimensions, text)
    citation_coverage = _citation_coverage(output, state)
    evidence_coverage = _ratio(len(state.evidence), case.min_evidence)
    source_diversity = _ratio(len(_domains(state.visited_urls)), case.min_sources)
    failure_recovery = _failure_score(len(state.failed_queries), len(state.completed_queries))
    red_blue = _clamp(state.review_score if state.review_score is not None else 0.0)
    unsupported_penalty = _unsupported_claim_penalty(state, output)
    review_issue_counts = _review_issue_counts(state.review_issues)
    review_issue_penalty = _review_issue_penalty(review_issue_counts)

    # DeepResearch Bench V1 intentionally weights citations and grounding strongly.
    raw = (
        facts_hit * 0.18
        + dimensions_hit * 0.18
        + citation_coverage * 0.16
        + evidence_coverage * 0.14
        + source_diversity * 0.10
        + failure_recovery * 0.10
        + red_blue * 0.14
    )
    overall = _clamp(raw * (1.0 - unsupported_penalty) - review_issue_penalty)

    return BenchScore(
        overall=overall,
        fact_coverage=facts_hit,
        dimension_coverage=dimensions_hit,
        citation_coverage=citation_coverage,
        evidence_coverage=evidence_coverage,
        source_diversity=source_diversity,
        failure_recovery=failure_recovery,
        red_blue=red_blue,
        unsupported_claim_penalty=unsupported_penalty,
        details={
            "evidence_count": len(state.evidence),
            "visited_url_count": len(state.visited_urls),
            "unique_domain_count": len(_domains(state.visited_urls)),
            "completed_query_count": len(state.completed_queries),
            "failed_query_count": len(state.failed_queries),
            "expected_fact_count": len(case.expected_facts),
            "expected_dimension_count": len(case.expected_dimensions),
            "review_issue_counts": review_issue_counts,
            "review_issue_penalty": review_issue_penalty,
        },
    )


def _coverage(expectations: list[str], text: str) -> float:
    if not expectations:
        return 1.0
    hits = sum(1 for item in expectations if _expectation_hit(item, text))
    return hits / len(expectations)


def _expectation_hit(expectation: str, text: str) -> bool:
    normalized = _normalize(expectation)
    if normalized in text:
        return True
    aliases = EXPECTATION_ALIASES.get(expectation, [])
    if any(_normalize(alias) in text for alias in aliases):
        return True
    terms = [term for term in re.split(r"\s+", normalized) if len(term) >= 3]
    if not terms:
        return False
    hits = sum(1 for term in terms if term in text)
    return hits / len(terms) >= 0.6


def _citation_coverage(output: str, state: ResearchState) -> float:
    source_refs = build_source_refs(state.visited_urls, state.evidence)
    if not source_refs:
        return 0.0
    output = _strip_source_list(output)
    cited = 0
    for source in source_refs:
        domain = urlparse(source.url).netloc
        source_id = f"[{source.source_id}]"
        if source_id in output or source.url in output or (domain and domain in output):
            cited += 1
    return cited / len(source_refs)


def _unsupported_claim_penalty(state: ResearchState, output: str) -> float:
    if not output.strip():
        return 1.0
    if not state.evidence:
        return 0.4
    body = _strip_source_list(output)
    # Heuristic V1: effective citations need to appear in the body, not only in a source appendix.
    if "http://" in body or "https://" in body or re.search(r"\[S\d+\]", body):
        return 0.0
    return 0.12


def _failure_score(failed: int, completed: int) -> float:
    total = failed + completed
    if total == 0:
        return 0.0
    return completed / total


def _review_issue_counts(issues: list[str]) -> dict[str, int]:
    counts = {"high": 0, "medium": 0, "low": 0}
    for issue in issues:
        match = re.match(r"\[(high|medium|low)\]", issue.casefold())
        if match:
            counts[match.group(1)] += 1
    return counts


def _review_issue_penalty(counts: dict[str, int]) -> float:
    penalty = counts["high"] * 0.03 + counts["medium"] * 0.015 + counts["low"] * 0.005
    return min(0.10, penalty)


def _domains(urls: list[str]) -> set[str]:
    return {urlparse(url).netloc for url in urls if urlparse(url).netloc}


def _ratio(value: int, target: int) -> float:
    if target <= 0:
        return 1.0
    return _clamp(value / target)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold())


def _strip_source_list(output: str) -> str:
    source_heading = re.search(
        r"(?im)^#{1,6}\s*(sources|references|visited urls|来源|参考资料)\s*$",
        output,
    )
    if source_heading:
        return output[: source_heading.start()]
    return output


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))
