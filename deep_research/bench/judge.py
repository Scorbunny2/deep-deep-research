from __future__ import annotations

from pydantic import BaseModel, Field

from ..llm import LLM
from ..models import ResearchState
from .models import BenchCase, BenchScore


class JudgeScores(BaseModel):
    correctness: float = Field(ge=1, le=5)
    groundedness: float = Field(ge=1, le=5)
    coverage: float = Field(ge=1, le=5)
    reasoning_depth: float = Field(ge=1, le=5, alias="reasoningDepth")
    usefulness: float = Field(ge=1, le=5)
    issues: list[str] = Field(default_factory=list)

    @property
    def normalized_overall(self) -> float:
        return (
            self.correctness
            + self.groundedness
            + self.coverage
            + self.reasoning_depth
            + self.usefulness
        ) / 25.0

    def to_dict(self) -> dict:
        return {
            "correctness": self.correctness,
            "groundedness": self.groundedness,
            "coverage": self.coverage,
            "reasoning_depth": self.reasoning_depth,
            "usefulness": self.usefulness,
            "overall": self.normalized_overall,
            "issues": self.issues,
        }


class LLMJudge:
    def __init__(self, llm: LLM | None = None) -> None:
        self.llm = llm or LLM()

    async def judge(self, case: BenchCase, state: ResearchState, output: str) -> JudgeScores:
        prompt = _build_prompt(case, state, output)
        return await self.llm.generate_json(prompt, JudgeScores)


def combine_with_judge(rule_score: BenchScore, judge: JudgeScores) -> BenchScore:
    details = dict(rule_score.details)
    details["llm_judge"] = judge.to_dict()
    # V1 keeps rule metrics dominant because they are cheaper and more stable,
    # while the judge adds semantic quality judgment.
    overall = rule_score.overall * 0.60 + judge.normalized_overall * 0.40
    return BenchScore(
        overall=max(0.0, min(1.0, overall)),
        fact_coverage=rule_score.fact_coverage,
        dimension_coverage=rule_score.dimension_coverage,
        citation_coverage=rule_score.citation_coverage,
        evidence_coverage=rule_score.evidence_coverage,
        source_diversity=rule_score.source_diversity,
        failure_recovery=rule_score.failure_recovery,
        red_blue=rule_score.red_blue,
        unsupported_claim_penalty=rule_score.unsupported_claim_penalty,
        details=details,
    )


def _build_prompt(case: BenchCase, state: ResearchState, output: str) -> str:
    evidence = "\n".join(
        f"- {item.claim} Source: {item.source_url or '-'}" for item in state.evidence[:20]
    )
    sources = "\n".join(f"- {url}" for url in state.visited_urls[:30])
    expected_facts = "\n".join(f"- {item}" for item in case.expected_facts)
    expected_dimensions = "\n".join(f"- {item}" for item in case.expected_dimensions)
    review_issues = "\n".join(f"- {item}" for item in state.review_issues[:20])
    return (
        "You are an expert evaluator for a Deep Research Agent benchmark. "
        "Score the final report from 1 to 5 on five dimensions. Be strict about "
        "unsupported claims and weak citations. Return JSON only.\n\n"
        "Dimensions:\n"
        "- correctness: factual accuracy against the evidence and expected facts.\n"
        "- groundedness: claims are supported by cited or provided sources.\n"
        "- coverage: expected facts and comparison dimensions are covered.\n"
        "- reasoningDepth: analysis, tradeoffs, caveats, and decision quality.\n"
        "- usefulness: actionable value for the user.\n\n"
        f"Case id: {case.id}\n"
        f"Domain: {case.domain}\n"
        f"Difficulty: {case.difficulty}\n"
        f"User query:\n{case.query}\n\n"
        f"Expected facts:\n{expected_facts or '-'}\n\n"
        f"Expected dimensions:\n{expected_dimensions or '-'}\n\n"
        f"Evidence:\n{evidence or '-'}\n\n"
        f"Visited sources:\n{sources or '-'}\n\n"
        f"Red-Blue issues:\n{review_issues or '-'}\n\n"
        f"Final report:\n{output}\n\n"
        "JSON shape: {\"correctness\": 1-5, \"groundedness\": 1-5, "
        "\"coverage\": 1-5, \"reasoningDepth\": 1-5, \"usefulness\": 1-5, "
        "\"issues\": [string]}"
    )
