import asyncio
import sqlite3

from deep_research.agents.manager import ResearchManager
from deep_research.memory import MemoryRetriever, MemoryStore, MemoryWriter
from deep_research.memory.compressor import MemoryCompressor
from deep_research.memory.source_quality import classify_source
from deep_research.review.models import RedReview
from deep_research.schemas import FinalAnswer, ProcessedSearch, SerpQueries
from deep_research.search import SearchItem, SearchResult


class FakeLLM:
    async def generate_json(self, prompt, schema):
        if schema is SerpQueries:
            return SerpQueries.model_validate(
                {"queries": [{"query": "memory systems", "researchGoal": "Find memory facts"}]}
            )
        if schema is ProcessedSearch:
            return ProcessedSearch.model_validate(
                {
                    "learnings": ["SQLite can persist research state."],
                    "evidence": [
                        {
                            "claim": "SQLite can persist research state.",
                            "sourceIndex": 1,
                            "quote": "SQLite can persist research state.",
                            "confidence": "high",
                        }
                    ],
                    "followUpQuestions": ["How should memory be retrieved?"],
                }
            )
        if schema is FinalAnswer:
            return FinalAnswer.model_validate({"exactAnswer": "SQLite can persist research state."})
        raise AssertionError(f"Unexpected schema: {schema}")


class FakeSearch:
    async def search(self, query, limit=5, timeout_ms=15_000):
        return SearchResult(
            data=[
                SearchItem(
                    url="https://example.com/memory",
                    markdown="SQLite can persist research state.",
                    title="Memory",
                )
            ]
        )


class FakeRedBlueReviewer:
    threshold = 0.85

    async def review_and_revise(self, state, output, *, mode="report"):
        return output, RedReview.model_validate({"score": 0.9, "passed": True, "issues": []})


def test_memory_store_initializes_files(tmp_path):
    store = MemoryStore(tmp_path / ".memory")

    assert store.db_path.exists()
    assert store.index_path.exists()
    assert "Memory Index" in store.index_path.read_text(encoding="utf-8")


def test_manager_persists_run_and_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_CONCURRENCY", "1")
    store = MemoryStore(tmp_path / ".memory")
    manager = ResearchManager(
        llm=FakeLLM(),
        search=FakeSearch(),
        memory_writer=MemoryWriter(store),
        red_blue_reviewer=FakeRedBlueReviewer(),
    )

    result = asyncio.run(manager.research("Research memory", breadth=1, depth=1))
    assert result.learnings == ["SQLite can persist research state."]
    assert manager.last_state is not None
    asyncio.run(manager.write(manager.last_state, mode="answer", final_output_path="answer.md"))

    with sqlite3.connect(store.db_path) as connection:
        run_count = connection.execute("SELECT COUNT(*) FROM research_runs").fetchone()[0]
        evidence_count = connection.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        memory_count = connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        source_type = connection.execute("SELECT source_type FROM evidence").fetchone()[0]
        title = connection.execute("SELECT title FROM evidence").fetchone()[0]

    assert run_count == 1
    assert evidence_count == 1
    assert memory_count == 1
    assert source_type == "web"
    assert title == "Memory"
    assert manager.last_state.evidence[0].quote == "SQLite can persist research state."
    assert (store.runs_dir / f"{manager.last_state.run_id}.json").exists()
    assert store.get_run(manager.last_state.run_id) is not None
    assert store.recent_runs(limit=1)[0]["id"] == manager.last_state.run_id
    assert "Memory Index" in store.load_core()


def test_memory_fts_search_and_dedupe(tmp_path):
    store = MemoryStore(tmp_path / ".memory")
    writer = MemoryWriter(store)
    state = manager_state_for_memory()

    writer.summarize_run(state, final_output_path="answer.md")
    writer.summarize_run(state, final_output_path="answer.md")

    with sqlite3.connect(store.db_path) as connection:
        memory_count = connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        evidence_count = connection.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]

    context = MemoryRetriever(store).retrieve_context("SQLite research state", limit=5)

    assert memory_count == 1
    assert evidence_count == 1
    assert any("SQLite can persist research state" in item for item in context)
    assert any(":vector:" in item or ":fts]" in item for item in context)


def test_low_review_score_writes_diagnostic_not_episode_memory(tmp_path):
    store = MemoryStore(tmp_path / ".memory")
    writer = MemoryWriter(store)
    state = manager_state_for_memory()
    state.review_score = 0.4
    state.review_issues = ["[high] factuality: unsupported claim"]

    writer.summarize_run(state, final_output_path="answer.md")

    with sqlite3.connect(store.db_path) as connection:
        memory_type = connection.execute("SELECT type FROM memories").fetchone()[0]

    assert memory_type == "diagnostic"


def test_memory_rebuild_embeddings_and_compression(tmp_path):
    store = MemoryStore(tmp_path / ".memory")
    writer = MemoryWriter(store)
    state = manager_state_for_memory()
    writer.summarize_run(state, final_output_path="answer.md")

    store.rebuild_fts()
    store.rebuild_embeddings()
    hits = store.vector_search("persist research state", limit=3)
    compressed = MemoryCompressor().compress(
        "research state",
        "Unrelated sentence. SQLite can persist research state. Another unrelated sentence.",
        max_chars=45,
    )

    assert hits
    assert "SQLite" in compressed


def test_source_quality_classification():
    assert classify_source("https://github.com/langchain-ai/langgraph")[0] == "github"
    assert classify_source("https://www.youtube.com/watch?v=abc")[0] == "social"


def manager_state_for_memory():
    from deep_research.models import EvidenceChunk, ResearchState

    return ResearchState(
        user_query="Research memory",
        current_goal="Research memory",
        breadth=1,
        depth=1,
        learnings=["SQLite can persist research state."],
        evidence=[
            EvidenceChunk(
                claim="SQLite can persist research state.",
                source_url="https://example.com/memory",
                source_title="Memory",
                source_type="web",
                source_quality=0.65,
                quote="SQLite can persist research state.",
                source_index=1,
            )
        ],
        visited_urls=["https://example.com/memory"],
        completed_queries=["memory systems"],
    )
