import asyncio

from deep_research.core import deep_research
from tests.fakes import BasicResearchLLM, StaticSearch


def test_deep_research_single_depth(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_CONCURRENCY", "1")
    monkeypatch.setenv("MEMORY_ROOT", str(tmp_path / ".memory"))

    result = asyncio.run(
        deep_research(
            "Research Python",
            breadth=1,
            depth=1,
            llm=BasicResearchLLM(
                query="python research",
                goal="Find Python facts",
                claim="Python is widely used for automation.",
                followups=["Which automation use cases are most common?"],
            ),
            search=StaticSearch(
                url="https://example.com/python",
                markdown="Python is widely used for automation.",
            ),
        )
    )

    assert result.learnings == ["Python is widely used for automation."]
    assert result.visited_urls == ["https://example.com/python"]
