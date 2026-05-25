from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_runs (
    id TEXT PRIMARY KEY,
    user_id INTEGER,
    user_query TEXT NOT NULL,
    status TEXT NOT NULL,
    state_json TEXT NOT NULL,
    final_output_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    user_id INTEGER,
    run_id TEXT NOT NULL,
    url TEXT,
    title TEXT,
    claim TEXT NOT NULL,
    raw_path TEXT,
    source_type TEXT,
    source_quality REAL DEFAULT 0.5,
    content_hash TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES research_runs(id)
);

CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    user_id INTEGER,
    type TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT,
    content_hash TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS failed_queries (
    id TEXT PRIMARY KEY,
    user_id INTEGER,
    run_id TEXT NOT NULL,
    query TEXT NOT NULL,
    error TEXT NOT NULL,
    retry_count INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES research_runs(id)
);

CREATE TABLE IF NOT EXISTS memory_events (
    id TEXT PRIMARY KEY,
    user_id INTEGER,
    session_id TEXT,
    task_id TEXT,
    run_id TEXT,
    step_number INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    agent_name TEXT,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_summaries (
    id TEXT PRIMARY KEY,
    user_id INTEGER,
    session_id TEXT,
    task_id TEXT,
    run_id TEXT,
    importance TEXT NOT NULL,
    content TEXT NOT NULL,
    source_event_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_insights (
    id TEXT PRIMARY KEY,
    user_id INTEGER,
    session_id TEXT,
    task_id TEXT,
    run_id TEXT,
    importance TEXT NOT NULL,
    content TEXT NOT NULL,
    source_event_id TEXT,
    tags_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    memory_id UNINDEXED,
    content,
    tokenize = 'unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts USING fts5(
    evidence_id UNINDEXED,
    claim,
    url,
    tokenize = 'unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_summary_fts USING fts5(
    summary_id UNINDEXED,
    content,
    tokenize = 'unicode61'
);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_insight_fts USING fts5(
    insight_id UNINDEXED,
    content,
    tags,
    tokenize = 'unicode61'
);
"""


DEFAULT_INDEX = (
    "# Memory Index\n\n"
    "## Project Facts\n"
    "- Default LLM: DeepSeek.\n"
    "- Search provider: Firecrawl v2.\n"
    "- Firecrawl v2 search results are under `data.web`.\n"
    "- Architecture: Manager + Specialist agents.\n\n"
    "## Recent Lessons\n"
    "- No run summaries yet.\n\n"
    "## Useful Runs\n"
    "- No saved runs yet.\n"
)


def initialize_database(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA_SQL)
    _ensure_column(connection, "research_runs", "user_id", "INTEGER")
    _ensure_column(connection, "evidence", "user_id", "INTEGER")
    _ensure_column(connection, "evidence", "source_type", "TEXT")
    _ensure_column(connection, "evidence", "source_quality", "REAL DEFAULT 0.5")
    _ensure_column(connection, "evidence", "content_hash", "TEXT")
    _ensure_column(connection, "memories", "user_id", "INTEGER")
    _ensure_column(connection, "memories", "content_hash", "TEXT")
    _ensure_column(connection, "failed_queries", "user_id", "INTEGER")
    _ensure_column(connection, "memory_events", "user_id", "INTEGER")
    _ensure_column(connection, "memory_events", "session_id", "TEXT")
    _ensure_column(connection, "memory_events", "task_id", "TEXT")
    _ensure_column(connection, "memory_events", "run_id", "TEXT")
    _ensure_column(connection, "memory_summaries", "user_id", "INTEGER")
    _ensure_column(connection, "memory_summaries", "session_id", "TEXT")
    _ensure_column(connection, "memory_summaries", "task_id", "TEXT")
    _ensure_column(connection, "memory_summaries", "run_id", "TEXT")
    _ensure_column(connection, "memory_summaries", "source_event_id", "TEXT")
    _ensure_column(connection, "memory_insights", "user_id", "INTEGER")
    _ensure_column(connection, "memory_insights", "session_id", "TEXT")
    _ensure_column(connection, "memory_insights", "task_id", "TEXT")
    _ensure_column(connection, "memory_insights", "run_id", "TEXT")
    _ensure_column(connection, "memory_insights", "source_event_id", "TEXT")


def initialize_index(index_path: Path) -> None:
    if not index_path.exists():
        index_path.write_text(DEFAULT_INDEX, encoding="utf-8")


def _ensure_column(
    connection: sqlite3.Connection,
    table: str,
    column: str,
    definition: str,
) -> None:
    columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
