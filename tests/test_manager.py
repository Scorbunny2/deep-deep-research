import asyncio

from deep_research.agents.manager import ResearchManager
from deep_research.memory import MemoryStore, MemoryWriter
from deep_research.review.models import RedReview
from deep_research.schemas import ProcessedSearch, SerpQueries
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
                    "followUpQuestions": ["How should specialists share state?"],
                }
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


class FakeRedBlueReviewer:
    threshold = 0.85

    async def review_and_revise(self, state, output, *, mode="report"):
        return output, RedReview.model_validate({"score": 0.9, "passed": True, "issues": []})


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
