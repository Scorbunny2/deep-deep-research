import asyncio

from deep_research.core import deep_research
from deep_research.schemas import ProcessedSearch, SerpQueries
from deep_research.search import SearchItem, SearchResult


class FakeLLM:
    async def generate_json(self, prompt, schema):
        if schema is SerpQueries:
            return SerpQueries.model_validate(
                {"queries": [{"query": "python research", "researchGoal": "Find Python facts"}]}
            )
        if schema is ProcessedSearch:
            return ProcessedSearch.model_validate(
                {
                    "learnings": ["Python is widely used for automation."],
                    "followUpQuestions": ["Which automation use cases are most common?"],
                }
            )
        raise AssertionError(f"Unexpected schema: {schema}")


class FakeSearch:
    async def search(self, query, limit=5, timeout_ms=15_000):
        return SearchResult(
            data=[
                SearchItem(
                    url="https://example.com/python",
                    markdown="Python is widely used for automation.",
                )
            ]
        )


def test_deep_research_single_depth(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_CONCURRENCY", "1")
    monkeypatch.setenv("MEMORY_ROOT", str(tmp_path / ".memory"))

    result = asyncio.run(
        deep_research(
            "Research Python",
            breadth=1,
            depth=1,
            llm=FakeLLM(),
            search=FakeSearch(),
        )
    )

    assert result.learnings == ["Python is widely used for automation."]
    assert result.visited_urls == ["https://example.com/python"]
