import asyncio

from deep_research.bench.dataset import load_cases
from deep_research.bench.experiments import EXPERIMENTS, get_experiment
from deep_research.bench.judge import JudgeScores, combine_with_judge
from deep_research.bench.models import BenchCase
from deep_research.bench.runner import run_case
from deep_research.bench.scorer import score_case
from deep_research.bench.stats import bootstrap_mean_ci, cohens_d
from deep_research.models import EvidenceChunk, FailedQuery, ResearchState


def test_load_default_bench_cases():
    cases = load_cases(limit=2)

    assert len(cases) == 2
    assert cases[0].id.startswith("drb_")
    assert cases[0].expected_dimensions


def test_default_bench_dataset_has_target_shape():
    cases = load_cases()
    ids = [case.id for case in cases]
    domains = {case.domain for case in cases}

    assert len(cases) == 35
    assert len(ids) == len(set(ids))
    assert len(domains) == 11
    assert all(case.expected_facts for case in cases)
    assert all(case.expected_dimensions for case in cases)


def test_hotpot_suite_and_all_suite_load_expected_cases():
    hotpot = load_cases(suite="hotpot")
    all_cases = load_cases(suite="all")

    assert len(hotpot) == 12
    assert all(case.id.startswith("hotpot_") for case in hotpot)
    assert len(all_cases) == 47
    assert len({case.id for case in all_cases}) == 47


def test_experiment_presets_cover_expected_workflows():
    assert set(EXPERIMENTS) == {"smoke", "full", "hotpot", "memory_ab", "regression", "stress"}
    assert get_experiment("smoke").limit == 2
    assert get_experiment("full").suite == "researchbench"
    assert get_experiment("hotpot").suite == "hotpot"
    assert get_experiment("stress").suite == "all"


def test_score_case_uses_research_state_and_citations():
    case = load_cases(limit=1)[0]
    state = ResearchState(
        user_query=case.query,
        current_goal=case.query,
        breadth=1,
        depth=1,
        learnings=[
            "LangGraph graph orchestration state checkpointing.",
            "CrewAI role task crew abstraction.",
            "AutoGen multi-agent conversation.",
            "OpenAI Agents SDK handoffs guardrails.",
            "编排 状态管理 工具调用 错误恢复 可观测性 生产部署 适用场景",
        ],
        evidence=[
            EvidenceChunk(claim=f"evidence {index}", source_url=f"https://example{index}.com/doc")
            for index in range(8)
        ],
        visited_urls=[f"https://example{index}.com/doc" for index in range(5)],
        completed_queries=["query 1", "query 2"],
        failed_queries=[FailedQuery(query="bad", error="ConnectError")],
        review_score=0.9,
    )
    output = "\n".join(
        [
            "LangGraph graph orchestration state checkpointing.",
            "CrewAI role task crew abstraction.",
            "AutoGen multi-agent conversation.",
            "OpenAI Agents SDK handoffs guardrails.",
            "编排 状态管理 工具调用 错误恢复 可观测性 生产部署 适用场景",
            "[S1] [S2] [S3] [S4] [S5] [S6] [S7] [S8]",
        ]
    )

    score = score_case(case, state, output)

    assert score.overall > 0.75
    assert score.fact_coverage == 1.0
    assert score.dimension_coverage == 1.0
    assert score.citation_coverage == 1.0
    assert score.details["failed_query_count"] == 1


def test_score_case_does_not_count_source_appendix_as_effective_citation():
    case = load_cases(limit=1)[0]
    state = ResearchState(
        user_query=case.query,
        current_goal=case.query,
        breadth=1,
        depth=1,
        learnings=["LangGraph graph orchestration state checkpointing."],
        evidence=[EvidenceChunk(claim="fact", source_url="https://example.com/doc")],
        visited_urls=["https://example.com/doc"],
        completed_queries=["query"],
        review_score=0.8,
    )
    output = "LangGraph supports checkpointing.\n\n## Sources\n\n- https://example.com/doc"

    score = score_case(case, state, output)

    assert score.citation_coverage == 0.0
    assert score.unsupported_claim_penalty > 0


def test_score_case_counts_inline_source_ids_as_effective_citation():
    case = load_cases(limit=1)[0]
    state = ResearchState(
        user_query=case.query,
        current_goal=case.query,
        breadth=1,
        depth=1,
        learnings=["LangGraph graph orchestration state checkpointing."],
        evidence=[EvidenceChunk(claim="fact", source_url="https://example.com/doc")],
        visited_urls=["https://example.com/doc"],
        completed_queries=["query"],
        review_score=0.8,
    )
    output = "LangGraph supports checkpointing [S1].\n\n## Sources\n\n- [S1] https://example.com/doc"

    score = score_case(case, state, output)

    assert score.citation_coverage == 1.0
    assert score.unsupported_claim_penalty == 0.0


def test_score_case_uses_evidence_source_id_order():
    case = load_cases(limit=1)[0]
    state = ResearchState(
        user_query=case.query,
        current_goal=case.query,
        breadth=1,
        depth=1,
        evidence=[EvidenceChunk(claim="claim", source_url="https://evidence.example/doc")],
        visited_urls=["https://visited.example/doc", "https://evidence.example/doc"],
        completed_queries=["query"],
        review_score=0.8,
    )
    output = "The evidence-backed claim appears here [S1]."

    score = score_case(case, state, output)

    assert score.citation_coverage == 1.0


def test_score_case_penalizes_high_severity_red_blue_issues():
    case = load_cases(limit=1)[0]
    state = ResearchState(
        user_query=case.query,
        current_goal=case.query,
        breadth=1,
        depth=1,
        learnings=["LangGraph graph orchestration state checkpointing."],
        evidence=[EvidenceChunk(claim="claim", source_url="https://example.com/doc")],
        visited_urls=["https://example.com/doc"],
        completed_queries=["query"],
        review_score=0.8,
        review_issues=["[high] factuality: unsupported metric", "[medium] coverage: missing target"],
    )

    score = score_case(case, state, "LangGraph supports checkpointing [S1].")

    assert score.details["review_issue_counts"] == {"high": 1, "medium": 1, "low": 0}
    assert score.details["review_issue_penalty"] > 0


def test_score_case_matches_bilingual_dimension_aliases():
    case = load_cases(limit=1)[0]
    state = ResearchState(
        user_query=case.query,
        current_goal=case.query,
        breadth=1,
        depth=1,
        learnings=[],
        completed_queries=["query"],
        review_score=0.8,
    )
    output = (
        "The report compares orchestration, state management, tool calling, error recovery, "
        "observability, production deployment, and suitable use cases."
    )

    score = score_case(case, state, output)

    assert score.dimension_coverage == 1.0


def test_stats_helpers_are_stable():
    summary = bootstrap_mean_ci([0.2, 0.4, 0.6, 0.8], samples=100)

    assert summary.count == 4
    assert 0.2 <= summary.ci_low <= summary.mean <= summary.ci_high <= 0.8
    assert cohens_d([0.1, 0.2, 0.3], [0.3, 0.4, 0.5]) > 0


def test_combine_with_judge_adds_five_dimension_details():
    case = load_cases(limit=1)[0]
    state = ResearchState(
        user_query=case.query,
        current_goal=case.query,
        breadth=1,
        depth=1,
        completed_queries=["query"],
        review_score=0.5,
    )
    rule_score = score_case(case, state, "draft")
    judge = JudgeScores.model_validate(
        {
            "correctness": 4,
            "groundedness": 3,
            "coverage": 4,
            "reasoningDepth": 5,
            "usefulness": 4,
            "issues": ["Needs citations."],
        }
    )

    combined = combine_with_judge(rule_score, judge)

    assert combined.overall > rule_score.overall
    assert combined.details["llm_judge"]["overall"] == 0.8
    assert combined.details["llm_judge"]["issues"] == ["Needs citations."]


class FakeBenchMemoryRetriever:
    def retrieve_context(self, query, *, limit=5, max_item_chars=1200):
        return ["memory context"]


class FakeBenchManager:
    def __init__(self):
        self.memory_retriever = FakeBenchMemoryRetriever()
        self.report_writer = type("ReportWriter", (), {"llm": None})()
        self.last_state = None

    async def research(self, query, *, breadth, depth):
        memory_context = self.memory_retriever.retrieve_context(query)
        self.last_state = ResearchState(
            user_query=query,
            current_goal=query,
            breadth=breadth,
            depth=depth,
            learnings=["used memory" if memory_context else "no memory"],
            evidence=[EvidenceChunk(claim="claim", source_url="https://example.com/doc")],
            visited_urls=["https://example.com/doc"],
            completed_queries=["query"],
            review_score=1.0,
        )

    async def write(self, state, *, mode="report", final_output_path=None):
        return f"{state.learnings[0]} [S1]"


def test_run_case_can_disable_memory_with_injected_manager(tmp_path):
    case = BenchCase(id="case", domain="test", query="query", expected_facts=["no memory"])

    result = asyncio.run(
        run_case(
            case,
            breadth=1,
            depth=1,
            output_dir=tmp_path,
            memory_mode="off",
            manager_factory=FakeBenchManager,
        )
    )

    assert result.memory_mode == "off"
    assert result.state is not None
    assert result.state.learnings == ["no memory"]
