import asyncio

from deep_research.agents.manager import ResearchManager
from deep_research.memory import MemoryStore, MemoryWriter
from deep_research.review.models import RedReview
from deep_research.schemas import FinalReport, ProcessedSearch, SerpQueries
from deep_research.search import SearchItem, SearchResult


class FakeLLM:
    async def generate_json(self, prompt, schema):
        if schema is SerpQueries:
            return SerpQueries.model_validate(
                {"queries": [{"query": "agent orchestration", "researchGoal": "Find patterns"}]}
            )
        if schema is ProcessedSearch:
            return ProcessedSearch.model_validate(
                {
                    "learnings": ["Manager agents coordinate specialist agents."],
                    "evidence": [
                        {
                            "claim": "Manager agents coordinate specialist agents.",
                            "sourceIndex": 1,
                            "quote": "Manager agents coordinate specialist agents.",
                            "confidence": "high",
                        }
                    ],
                    "followUpQuestions": ["How should specialists share state?"],
                }
            )
        if schema is FinalReport:
            return FinalReport.model_validate(
                {"reportMarkdown": "Initial evidence [S1]. Missing framework is now covered [S2]."}
            )
        raise AssertionError(f"Unexpected schema: {schema}")


class RecoveryLLM:
    def __init__(self):
        self.plan_calls = 0

    async def generate_json(self, prompt, schema):
        if schema is SerpQueries:
            self.plan_calls += 1
            query = "initial query" if self.plan_calls == 1 else "missing framework citation"
            return SerpQueries.model_validate(
                {"queries": [{"query": query, "researchGoal": "Find evidence"}]}
            )
        if schema is ProcessedSearch:
            claim = (
                "Initial evidence."
                if "initial query" in prompt
                else "Missing framework is now covered."
            )
            return ProcessedSearch.model_validate(
                {
                    "learnings": [claim],
                    "evidence": [
                        {
                            "claim": claim,
                            "sourceIndex": 1,
                            "quote": claim,
                            "confidence": "high",
                        }
                    ],
                    "followUpQuestions": [],
                }
            )
        if schema is FinalReport:
            return FinalReport.model_validate(
                {"reportMarkdown": "Initial evidence [S1]. Missing framework is now covered [S2]."}
            )
        raise AssertionError(f"Unexpected schema: {schema}")


class FakeSearch:
    async def search(self, query, limit=5, timeout_ms=15_000):
        return SearchResult(
            data=[
                SearchItem(
                    url="https://example.com/agents",
                    markdown="Manager agents coordinate specialist agents.",
                )
            ]
        )


class RecordingSearch:
    def __init__(self):
        self.queries = []

    async def search(self, query, limit=5, timeout_ms=15_000):
        self.queries.append(query)
        return SearchResult(
            data=[
                SearchItem(
                    url=f"https://example.com/{len(self.queries)}",
                    markdown=(
                        "Initial evidence."
                        if len(self.queries) == 1
                        else "Missing framework is now covered."
                    ),
                )
            ]
        )


class FlakySearch:
    def __init__(self):
        self.calls = 0

    async def search(self, query, limit=5, timeout_ms=15_000):
        self.calls += 1
        if self.calls < 3:
            raise RuntimeError("temporary search failure")
        return SearchResult(
            data=[
                SearchItem(
                    url="https://example.com/retry",
                    markdown="Manager agents coordinate specialist agents.",
                )
            ]
        )


class FakeRedBlueReviewer:
    threshold = 0.85

    async def review_and_revise(self, state, output, *, mode="report"):
        return output, RedReview.model_validate({"score": 0.9, "passed": True, "issues": []})


class RecoveringRedBlueReviewer:
    threshold = 0.85

    def __init__(self):
        self.calls = 0

    async def review_and_revise(self, state, output, *, mode="report"):
        self.calls += 1
        if self.calls == 1:
            return output, RedReview.model_validate(
                {
                    "score": 0.5,
                    "passed": False,
                    "issues": [
                        {
                            "type": "coverage",
                            "severity": "high",
                            "problem": "Missing framework coverage.",
                            "suggestedFix": "Search for missing framework citation.",
                        }
                    ],
                }
            )
        return output + " recovered", RedReview.model_validate(
            {"score": 0.9, "passed": True, "issues": []}
        )


def test_manager_orchestrates_specialists(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_CONCURRENCY", "1")
    store = MemoryStore(tmp_path / ".memory")
    manager = ResearchManager(
        llm=FakeLLM(),
        search=FakeSearch(),
        memory_writer=MemoryWriter(store),
        red_blue_reviewer=FakeRedBlueReviewer(),
    )

    result = asyncio.run(
        manager.research(
            "Research agent orchestration",
            breadth=1,
            depth=1,
        )
    )

    assert result.learnings == ["Manager agents coordinate specialist agents."]
    assert result.visited_urls == ["https://example.com/agents"]
    assert manager.last_state is not None
    assert manager.last_state.completed_queries == ["agent orchestration"]
    assert manager.last_state.evidence[0].source_url == "https://example.com/agents"
    assert manager.last_state.evidence[0].source_index == 1
    assert manager.last_state.evidence[0].quote == "Manager agents coordinate specialist agents."


def test_manager_retries_transient_search_failures(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_CONCURRENCY", "1")
    store = MemoryStore(tmp_path / ".memory")
    search = FlakySearch()
    manager = ResearchManager(
        llm=FakeLLM(),
        search=search,
        memory_writer=MemoryWriter(store),
        red_blue_reviewer=FakeRedBlueReviewer(),
    )

    result = asyncio.run(manager.research("Research agent orchestration", breadth=1, depth=1))

    assert search.calls == 3
    assert result.visited_urls == ["https://example.com/retry"]
    assert manager.last_state is not None
    assert manager.last_state.failed_queries == []


def test_manager_quality_recovery_runs_targeted_followup(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_CONCURRENCY", "1")
    store = MemoryStore(tmp_path / ".memory")
    search = RecordingSearch()
    reviewer = RecoveringRedBlueReviewer()
    manager = ResearchManager(
        llm=RecoveryLLM(),
        search=search,
        memory_writer=MemoryWriter(store),
        red_blue_reviewer=reviewer,
    )

    asyncio.run(manager.research("Research frameworks", breadth=1, depth=1))
    assert manager.last_state is not None
    output = asyncio.run(manager.write(manager.last_state, mode="report", final_output_path="report.md"))

    assert len(search.queries) == 2
    assert "missing framework" in search.queries[1]
    assert "Missing framework is now covered." in manager.last_state.learnings
    assert output.endswith("recovered")
    assert reviewer.calls == 2
