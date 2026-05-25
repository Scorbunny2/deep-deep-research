import asyncio
import sqlite3

from deep_research.agents.manager import ResearchManager
from deep_research.memory import MemoryRetriever, MemoryStore, MemoryWriter
from deep_research.memory.types import EventType
from deep_research.memory.compressor import MemoryCompressor
from deep_research.memory.fts import build_fts_query
from deep_research.memory.source_quality import classify_source
from tests.fakes import BasicResearchLLM, PassingRedBlueReviewer, StaticSearch


def fake_memory_llm() -> BasicResearchLLM:
    return BasicResearchLLM(
        query="memory systems",
        goal="Find memory facts",
        claim="SQLite can persist research state.",
        followups=["How should memory be retrieved?"],
    )


def test_memory_store_initializes_files(tmp_path):
    store = MemoryStore(tmp_path / ".memory")

    assert store.db_path.exists()
    assert store.index_path.exists()
    assert "Memory Index" in store.index_path.read_text(encoding="utf-8")


def test_manager_persists_run_and_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_CONCURRENCY", "1")
    store = MemoryStore(tmp_path / ".memory")
    manager = ResearchManager(
        llm=fake_memory_llm(),
        search=StaticSearch(
            url="https://example.com/memory",
            markdown="SQLite can persist research state.",
            title="Memory",
        ),
        memory_writer=MemoryWriter(store),
        red_blue_reviewer=PassingRedBlueReviewer(),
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


def test_memory_search_handles_year_ranges_and_punctuation(tmp_path):
    store = MemoryStore(tmp_path / ".memory")
    writer = MemoryWriter(store)
    state = manager_state_for_memory()
    state.learnings.append("2025-2026 AI Agent frameworks changed quickly.")
    state.evidence[0] = state.evidence[0].__class__(
        claim="2025-2026 AI Agent frameworks changed quickly.",
        source_url="https://example.com/agent-2026",
        source_title="Agent 2026",
        source_type="web",
        source_quality=0.65,
        quote="2025-2026 AI Agent frameworks changed quickly.",
        source_index=1,
    )
    writer.summarize_run(state, final_output_path="answer.md")

    context = MemoryRetriever(store).retrieve_context(
        "请系统研究 2025-2026 年 AI Agent 框架的发展趋势",
        limit=5,
    )

    assert '"2025" OR "2026"' in build_fts_query("2025-2026")
    assert context


def test_memory_store_isolates_user_scoped_retrieval(tmp_path):
    root = tmp_path / ".memory"
    writer_a = MemoryWriter(MemoryStore(root, user_id=1))
    writer_b = MemoryWriter(MemoryStore(root, user_id=2))

    state_a = manager_state_for_memory()
    state_a.user_query = "Research alpha memory"
    state_a.current_goal = "Research alpha memory"
    state_a.learnings = ["Alpha user private memory."]
    state_a.evidence[0] = state_a.evidence[0].__class__(
        claim="Alpha user private memory.",
        source_url="https://example.com/alpha",
        source_title="Alpha",
        source_type="web",
        source_quality=0.65,
        quote="Alpha user private memory.",
        source_index=1,
    )

    state_b = manager_state_for_memory()
    state_b.user_query = "Research beta memory"
    state_b.current_goal = "Research beta memory"
    state_b.learnings = ["Beta user private memory."]
    state_b.evidence[0] = state_b.evidence[0].__class__(
        claim="Beta user private memory.",
        source_url="https://example.com/beta",
        source_title="Beta",
        source_type="web",
        source_quality=0.65,
        quote="Beta user private memory.",
        source_index=1,
    )

    writer_a.summarize_run(state_a, final_output_path="alpha.md")
    writer_b.summarize_run(state_b, final_output_path="beta.md")

    context_a = "\n".join(
        MemoryRetriever(MemoryStore(root, user_id=1)).retrieve_context("private memory", limit=8)
    )
    context_b = "\n".join(
        MemoryRetriever(MemoryStore(root, user_id=2)).retrieve_context("private memory", limit=8)
    )

    assert "Alpha user private memory" in context_a
    assert "Beta user private memory" not in context_a
    assert "Beta user private memory" in context_b
    assert "Alpha user private memory" not in context_b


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


def test_general_memory_system_records_events_and_compressed_memory(tmp_path):
    store = MemoryStore(tmp_path / ".memory", user_id=1, session_id="session-a")
    writer = MemoryWriter(store)
    state = manager_state_for_memory()

    writer.save_state(state, status="running")
    asyncio.run(writer.record_task_start(state))
    state.pending_queries = []
    asyncio.run(writer.record_research_step(
        state,
        completed_query="memory systems",
        learnings=["SQLite can persist research state."],
        visited_urls=["https://example.com/memory"],
    ))
    state.final_output = "SQLite memory report."
    asyncio.run(writer.record_task_end(state))

    events = store.recent_events(session_id="session-a", run_id=state.run_id, limit=10)
    summaries = store.recent_summaries(session_id="session-a", run_id=state.run_id, limit=10)

    assert [event.event_type for event in events] == [
        EventType.TASK_START,
        EventType.TOOL_STEP,
        EventType.TASK_END,
    ]
    assert any("SQLite can persist research state" in summary.content for summary in summaries)


def test_skywork_style_memory_keeps_sessions_isolated(tmp_path):
    root = tmp_path / ".memory"
    writer_a = MemoryWriter(MemoryStore(root, user_id=1, session_id="apple"))
    writer_b = MemoryWriter(MemoryStore(root, user_id=1, session_id="lychee"))

    state_a = manager_state_for_memory()
    state_a.user_query = "Research second hand iPhone risks"
    state_a.current_goal = "Research second hand iPhone risks"
    writer_a.save_state(state_a, status="running")
    asyncio.run(writer_a.record_task_start(state_a))
    asyncio.run(writer_a.record_research_step(
        state_a,
        completed_query="iPhone activation lock",
        learnings=["Activation lock is a key second hand iPhone risk."],
    ))
    asyncio.run(writer_a.record_task_end(state_a))

    state_b = manager_state_for_memory()
    state_b.user_query = "Research lychee storage"
    state_b.current_goal = "Research lychee storage"
    writer_b.save_state(state_b, status="running")
    asyncio.run(writer_b.record_task_start(state_b))
    asyncio.run(writer_b.record_research_step(
        state_b,
        completed_query="lychee cold chain",
        learnings=["Lychee storage depends on cold chain freshness."],
    ))
    asyncio.run(writer_b.record_task_end(state_b))

    apple_context = "\n".join(
        MemoryRetriever(MemoryStore(root, user_id=1, session_id="apple")).retrieve_context(
            "Research",
            limit=8,
        )
    )
    lychee_context = "\n".join(
        MemoryRetriever(MemoryStore(root, user_id=1, session_id="lychee")).retrieve_context(
            "Research",
            limit=8,
        )
    )

    assert "iPhone" in apple_context
    assert "lychee" not in apple_context.lower()
    assert "lychee" in lychee_context.lower()
    assert "iPhone" not in lychee_context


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
