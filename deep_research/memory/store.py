from __future__ import annotations

import os
import json
import sqlite3
from pathlib import Path

from .embeddings import EmbeddingIndex, VectorHit
from .fts import build_fts_query
from .schema import initialize_database, initialize_index
from .types import ChatEvent, EventType, Importance, Insight, Summary


class MemoryStore:
    def __init__(
        self,
        root: str | Path | None = None,
        *,
        user_id: int | None = None,
        session_id: str | None = None,
    ) -> None:
        self.root = Path(root or os.getenv("MEMORY_ROOT", ".memory"))
        self.user_id = user_id
        self.session_id = session_id
        self.db_path = self.root / "memory.db"
        self.runs_dir = self.root / "runs"
        self.raw_dir = self.root / "raw"
        self.index_path = self.root / "MEMORY.md"
        self.embedding_index = EmbeddingIndex(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._init_index()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _fetch_all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return list(connection.execute(sql, params))

    def _fetch_one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        with self._connect() as connection:
            return connection.execute(sql, params).fetchone()

    def _init_db(self) -> None:
        with self._connect() as connection:
            initialize_database(connection)

    def _init_index(self) -> None:
        initialize_index(self.index_path)

    def upsert_run(
        self,
        *,
        run_id: str,
        user_query: str,
        status: str,
        state_json: str,
        final_output_path: str | None,
        created_at: str,
        updated_at: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO research_runs (
                    id, user_id, user_query, status, state_json,
                    final_output_path, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    user_id = excluded.user_id,
                    user_query = excluded.user_query,
                    status = excluded.status,
                    state_json = excluded.state_json,
                    final_output_path = excluded.final_output_path,
                    updated_at = excluded.updated_at
                """,
                (
                    run_id,
                    self.user_id,
                    user_query,
                    status,
                    state_json,
                    final_output_path,
                    created_at,
                    updated_at,
                ),
            )

    def insert_evidence(
        self,
        *,
        evidence_id: str,
        run_id: str,
        url: str | None,
        title: str | None,
        claim: str,
        raw_path: str | None,
        source_type: str | None = None,
        source_quality: float = 0.5,
        content_hash: str | None = None,
        created_at: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO evidence (
                    id, user_id, run_id, url, title, claim, raw_path, source_type,
                    source_quality, content_hash, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence_id,
                    self.user_id,
                    run_id,
                    url,
                    title,
                    claim,
                    raw_path,
                    source_type,
                    source_quality,
                    content_hash,
                    created_at,
                ),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO evidence_fts (evidence_id, claim, url)
                VALUES (?, ?, ?)
                """,
                (evidence_id, claim, url or ""),
            )
            self.embedding_index.upsert(
                target_type="evidence",
                target_id=evidence_id,
                text=f"{claim}\n{title or ''}\n{url or ''}",
            )

    def insert_memory(
        self,
        *,
        memory_id: str,
        memory_type: str,
        content: str,
        source: str | None,
        content_hash: str | None = None,
        created_at: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO memories (
                    id, user_id, type, content, source, content_hash, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (memory_id, self.user_id, memory_type, content, source, content_hash, created_at),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_fts (memory_id, content)
                VALUES (?, ?)
                """,
                (memory_id, content),
            )
            self.embedding_index.upsert(target_type="memory", target_id=memory_id, text=content)

    def insert_event(self, event: ChatEvent) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_events (
                    id, user_id, session_id, task_id, run_id, step_number,
                    event_type, agent_name, data_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    self.user_id,
                    event.session_id or self.session_id,
                    event.task_id,
                    event.run_id,
                    event.step_number,
                    event.event_type.value,
                    event.agent_name,
                    json.dumps(event.data, ensure_ascii=False),
                    event.timestamp,
                ),
            )

    def insert_summary(
        self,
        summary: Summary,
        *,
        session_id: str | None,
        task_id: str | None,
        run_id: str | None,
        created_at: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_summaries (
                    id, user_id, session_id, task_id, run_id, importance,
                    content, source_event_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    summary.id,
                    self.user_id,
                    session_id or self.session_id,
                    task_id,
                    run_id,
                    summary.importance.value,
                    summary.content,
                    summary.source_event_id,
                    created_at,
                ),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_summary_fts (summary_id, content)
                VALUES (?, ?)
                """,
                (summary.id, summary.content),
            )
            self.embedding_index.upsert(
                target_type="summary",
                target_id=summary.id,
                text=summary.content,
            )

    def insert_insight(
        self,
        insight: Insight,
        *,
        session_id: str | None,
        task_id: str | None,
        run_id: str | None,
        created_at: str,
    ) -> None:
        tags = json.dumps(insight.tags, ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_insights (
                    id, user_id, session_id, task_id, run_id, importance,
                    content, source_event_id, tags_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    insight.id,
                    self.user_id,
                    session_id or self.session_id,
                    task_id,
                    run_id,
                    insight.importance.value,
                    insight.content,
                    insight.source_event_id,
                    tags,
                    created_at,
                ),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO memory_insight_fts (insight_id, content, tags)
                VALUES (?, ?, ?)
                """,
                (insight.id, insight.content, " ".join(insight.tags)),
            )
            self.embedding_index.upsert(
                target_type="insight",
                target_id=insight.id,
                text=f"{insight.content}\n{' '.join(insight.tags)}",
            )

    def recent_events(
        self,
        *,
        session_id: str | None = None,
        run_id: str | None = None,
        limit: int = 20,
    ) -> list[ChatEvent]:
        where_sql, params = self._memory_scope(session_id=session_id, run_id=run_id)
        rows = self._fetch_all(
            """
            SELECT id, session_id, task_id, run_id, step_number, event_type,
                   agent_name, data_json, created_at
            FROM memory_events
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """.format(where_sql=where_sql),
            (*params, limit),
        )
        events: list[ChatEvent] = []
        for row in reversed(rows):
            events.append(
                ChatEvent(
                    id=row["id"],
                    session_id=row["session_id"],
                    task_id=row["task_id"],
                    run_id=row["run_id"],
                    step_number=row["step_number"],
                    event_type=EventType(row["event_type"]),
                    agent_name=row["agent_name"],
                    data=json.loads(row["data_json"] or "{}"),
                    timestamp=row["created_at"],
                )
            )
        return events

    def recent_summaries(
        self,
        *,
        session_id: str | None = None,
        run_id: str | None = None,
        limit: int = 10,
    ) -> list[Summary]:
        where_sql, params = self._memory_scope(session_id=session_id, run_id=run_id)
        rows = self._fetch_all(
            """
            SELECT id, importance, content, source_event_id
            FROM memory_summaries
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """.format(where_sql=where_sql),
            (*params, limit),
        )
        return [
            Summary(
                id=row["id"],
                importance=Importance(row["importance"]),
                content=row["content"],
                source_event_id=row["source_event_id"],
            )
            for row in rows
        ]

    def recent_insights(
        self,
        *,
        session_id: str | None = None,
        run_id: str | None = None,
        limit: int = 10,
    ) -> list[Insight]:
        where_sql, params = self._memory_scope(session_id=session_id, run_id=run_id)
        rows = self._fetch_all(
            """
            SELECT id, importance, content, source_event_id, tags_json
            FROM memory_insights
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """.format(where_sql=where_sql),
            (*params, limit),
        )
        return [
            Insight(
                id=row["id"],
                importance=Importance(row["importance"]),
                content=row["content"],
                source_event_id=row["source_event_id"],
                tags=json.loads(row["tags_json"] or "[]"),
            )
            for row in rows
        ]

    def search_summaries(self, query: str, *, limit: int = 5) -> list[sqlite3.Row]:
        cleaned = build_fts_query(query)
        if not cleaned:
            return []
        scope_sql, scope_params = self._memory_scope_sql("s")
        with self._connect() as connection:
            try:
                return list(
                    connection.execute(
                        """
                        SELECT s.id, s.importance, s.content, s.source_event_id,
                               s.session_id, s.task_id, s.run_id, s.created_at
                        FROM memory_summary_fts f
                        JOIN memory_summaries s ON s.id = f.summary_id
                        WHERE memory_summary_fts MATCH ?{scope_sql}
                        ORDER BY rank
                        LIMIT ?
                        """.format(scope_sql=scope_sql),
                        (cleaned, *scope_params, limit),
                    )
                )
            except sqlite3.OperationalError:
                return []

    def search_insights(self, query: str, *, limit: int = 5) -> list[sqlite3.Row]:
        cleaned = build_fts_query(query)
        if not cleaned:
            return []
        scope_sql, scope_params = self._memory_scope_sql("i")
        with self._connect() as connection:
            try:
                return list(
                    connection.execute(
                        """
                        SELECT i.id, i.importance, i.content, i.source_event_id,
                               i.tags_json, i.session_id, i.task_id, i.run_id, i.created_at
                        FROM memory_insight_fts f
                        JOIN memory_insights i ON i.id = f.insight_id
                        WHERE memory_insight_fts MATCH ?{scope_sql}
                        ORDER BY rank
                        LIMIT ?
                        """.format(scope_sql=scope_sql),
                        (cleaned, *scope_params, limit),
                    )
                )
            except sqlite3.OperationalError:
                return []

    def search_memories(self, query: str, *, limit: int = 5) -> list[sqlite3.Row]:
        cleaned = build_fts_query(query)
        if not cleaned:
            return []
        scope_sql, scope_params = self._scope_sql("m")
        with self._connect() as connection:
            try:
                return list(
                    connection.execute(
                        """
                        SELECT m.id, m.type, m.content, m.source, m.created_at
                        FROM memory_fts f
                        JOIN memories m ON m.id = f.memory_id
                        WHERE memory_fts MATCH ?{scope_sql}
                        ORDER BY rank
                        LIMIT ?
                        """.format(scope_sql=scope_sql),
                        (cleaned, *scope_params, limit),
                    )
                )
            except sqlite3.OperationalError:
                return self._fallback_memory_search(connection, query, limit=limit)

    def search_evidence(self, query: str, *, limit: int = 5) -> list[sqlite3.Row]:
        cleaned = build_fts_query(query)
        if not cleaned:
            return []
        scope_sql, scope_params = self._scope_sql("e")
        with self._connect() as connection:
            try:
                return list(
                    connection.execute(
                        """
                        SELECT e.id, e.run_id, e.url, e.title, e.claim, e.source_type,
                               e.source_quality, e.created_at
                        FROM evidence_fts f
                        JOIN evidence e ON e.id = f.evidence_id
                        WHERE evidence_fts MATCH ?{scope_sql}
                        ORDER BY rank
                        LIMIT ?
                        """.format(scope_sql=scope_sql),
                        (cleaned, *scope_params, limit),
                    )
                )
            except sqlite3.OperationalError:
                return self._fallback_evidence_search(connection, query, limit=limit)

    def _fallback_memory_search(
        self,
        connection: sqlite3.Connection,
        query: str,
        *,
        limit: int,
    ) -> list[sqlite3.Row]:
        pattern = _like_pattern(query)
        scope_sql, scope_params = self._scope_sql()
        return list(
            connection.execute(
                """
                SELECT id, type, content, source, created_at
                FROM memories
                WHERE content LIKE ?{scope_sql}
                ORDER BY created_at DESC
                LIMIT ?
                """.format(scope_sql=scope_sql),
                (pattern, *scope_params, limit),
            )
        )

    def _fallback_evidence_search(
        self,
        connection: sqlite3.Connection,
        query: str,
        *,
        limit: int,
    ) -> list[sqlite3.Row]:
        pattern = _like_pattern(query)
        scope_sql, scope_params = self._scope_sql()
        return list(
            connection.execute(
                """
                SELECT id, run_id, url, title, claim, source_type, source_quality, created_at
                FROM evidence
                WHERE (claim LIKE ? OR url LIKE ?){scope_sql}
                ORDER BY created_at DESC
                LIMIT ?
                """.format(scope_sql=scope_sql),
                (pattern, pattern, *scope_params, limit),
            )
        )

    def vector_search(self, query: str, *, limit: int = 5) -> list[VectorHit]:
        return self.embedding_index.search(query, limit=limit)

    def get_memory(self, memory_id: str) -> sqlite3.Row | None:
        scope_sql, scope_params = self._scope_sql()
        return self._fetch_one(
            """
            SELECT id, type, content, source, created_at
            FROM memories
            WHERE id = ?{scope_sql}
            """.format(scope_sql=scope_sql),
            (memory_id, *scope_params),
        )

    def get_evidence(self, evidence_id: str) -> sqlite3.Row | None:
        scope_sql, scope_params = self._scope_sql()
        return self._fetch_one(
            """
            SELECT id, run_id, url, title, claim, source_type, source_quality, created_at
            FROM evidence
            WHERE id = ?{scope_sql}
            """.format(scope_sql=scope_sql),
            (evidence_id, *scope_params),
        )

    def get_summary(self, summary_id: str) -> sqlite3.Row | None:
        scope_sql, scope_params = self._memory_scope_sql("memory_summaries")
        return self._fetch_one(
            """
            SELECT id, importance, content, source_event_id, session_id, task_id, run_id, created_at
            FROM memory_summaries
            WHERE id = ?{scope_sql}
            """.format(scope_sql=scope_sql),
            (summary_id, *scope_params),
        )

    def get_insight(self, insight_id: str) -> sqlite3.Row | None:
        scope_sql, scope_params = self._memory_scope_sql("memory_insights")
        return self._fetch_one(
            """
            SELECT id, importance, content, source_event_id, tags_json, session_id, task_id, run_id, created_at
            FROM memory_insights
            WHERE id = ?{scope_sql}
            """.format(scope_sql=scope_sql),
            (insight_id, *scope_params),
        )

    def load_core(self, *, max_lines: int = 120, max_chars: int = 12_000) -> str:
        if self.user_id is not None or not self.index_path.exists():
            return ""
        lines = self.index_path.read_text(encoding="utf-8").splitlines()
        text = "\n".join(lines[:max_lines])
        return text[:max_chars]

    def recent_runs(self, *, limit: int = 5) -> list[sqlite3.Row]:
        where_sql, params = self._where_scope()
        return self._fetch_all(
            """
            SELECT id, user_query, status, final_output_path, created_at, updated_at
            FROM research_runs
            {where_sql}
            ORDER BY updated_at DESC
            LIMIT ?
            """.format(where_sql=where_sql),
            (*params, limit),
        )

    def get_run(self, run_id: str) -> sqlite3.Row | None:
        scope_sql, scope_params = self._scope_sql()
        return self._fetch_one(
            """
            SELECT id, user_query, status, state_json, final_output_path, created_at, updated_at
            FROM research_runs
            WHERE id = ?{scope_sql}
            """.format(scope_sql=scope_sql),
            (run_id, *scope_params),
        )

    def evidence_for_run(self, run_id: str, *, limit: int = 20) -> list[sqlite3.Row]:
        scope_sql, scope_params = self._scope_sql()
        return self._fetch_all(
            """
            SELECT id, url, title, claim, source_type, source_quality, raw_path, created_at
            FROM evidence
            WHERE run_id = ?{scope_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """.format(scope_sql=scope_sql),
            (run_id, *scope_params, limit),
        )

    def failures_for_run(self, run_id: str, *, limit: int = 20) -> list[sqlite3.Row]:
        scope_sql, scope_params = self._scope_sql()
        return self._fetch_all(
            """
            SELECT id, query, error, retry_count, created_at
            FROM failed_queries
            WHERE run_id = ?{scope_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """.format(scope_sql=scope_sql),
            (run_id, *scope_params, limit),
        )

    def rebuild_fts(self) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM memory_fts")
            connection.execute("DELETE FROM evidence_fts")
            connection.execute("DELETE FROM memory_summary_fts")
            connection.execute("DELETE FROM memory_insight_fts")
            connection.execute(
                """
                INSERT INTO memory_fts (memory_id, content)
                SELECT id, content FROM memories
                """
            )
            connection.execute(
                """
                INSERT INTO evidence_fts (evidence_id, claim, url)
                SELECT id, claim, COALESCE(url, '') FROM evidence
                """
            )
            connection.execute(
                """
                INSERT INTO memory_summary_fts (summary_id, content)
                SELECT id, content FROM memory_summaries
                """
            )
            connection.execute(
                """
                INSERT INTO memory_insight_fts (insight_id, content, tags)
                SELECT id, content, tags_json FROM memory_insights
                """
            )

    def rebuild_embeddings(self) -> None:
        records: list[tuple[str, str, str]] = []
        with self._connect() as connection:
            for row in connection.execute("SELECT id, content FROM memories"):
                records.append(("memory", row["id"], row["content"]))
            for row in connection.execute("SELECT id, claim, title, url FROM evidence"):
                records.append(
                    (
                        "evidence",
                        row["id"],
                        f"{row['claim']}\n{row['title'] or ''}\n{row['url'] or ''}",
                    )
                )
            for row in connection.execute("SELECT id, content FROM memory_summaries"):
                records.append(("summary", row["id"], row["content"]))
            for row in connection.execute("SELECT id, content, tags_json FROM memory_insights"):
                records.append(("insight", row["id"], f"{row['content']}\n{row['tags_json']}"))
        self.embedding_index.rebuild(records)

    def insert_failed_query(
        self,
        *,
        failure_id: str,
        run_id: str,
        query: str,
        error: str,
        retry_count: int,
        created_at: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO failed_queries (
                    id, user_id, run_id, query, error, retry_count, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (failure_id, self.user_id, run_id, query, error, retry_count, created_at),
            )

    def has_content_hash(self, table: str, content_hash: str) -> bool:
        if table not in {"memories", "evidence"}:
            raise ValueError(f"Unsupported table for hash lookup: {table}")
        with self._connect() as connection:
            scope_sql, scope_params = self._scope_sql()
            row = connection.execute(
                f"SELECT 1 FROM {table} WHERE content_hash = ?{scope_sql} LIMIT 1",
                (content_hash, *scope_params),
            ).fetchone()
        return row is not None

    def _scope_sql(self, alias: str | None = None) -> tuple[str, tuple[int, ...]]:
        if self.user_id is None:
            return "", ()
        prefix = f"{alias}." if alias else ""
        return f" AND {prefix}user_id = ?", (self.user_id,)

    def _where_scope(self, alias: str | None = None) -> tuple[str, tuple[int, ...]]:
        if self.user_id is None:
            return "", ()
        prefix = f"{alias}." if alias else ""
        return f"WHERE {prefix}user_id = ?", (self.user_id,)

    def _memory_scope(
        self,
        *,
        session_id: str | None = None,
        run_id: str | None = None,
        alias: str | None = None,
    ) -> tuple[str, tuple]:
        clauses: list[str] = []
        params: list[object] = []
        prefix = f"{alias}." if alias else ""
        if self.user_id is not None:
            clauses.append(f"{prefix}user_id = ?")
            params.append(self.user_id)
        scoped_session_id = session_id if session_id is not None else self.session_id
        if scoped_session_id:
            clauses.append(f"{prefix}session_id = ?")
            params.append(scoped_session_id)
        if run_id:
            clauses.append(f"{prefix}run_id = ?")
            params.append(run_id)
        if not clauses:
            return "", ()
        return "WHERE " + " AND ".join(clauses), tuple(params)

    def _memory_scope_sql(self, alias: str) -> tuple[str, tuple]:
        clauses: list[str] = []
        params: list[object] = []
        if self.user_id is not None:
            clauses.append(f"{alias}.user_id = ?")
            params.append(self.user_id)
        if self.session_id:
            clauses.append(f"{alias}.session_id = ?")
            params.append(self.session_id)
        if not clauses:
            return "", ()
        return " AND " + " AND ".join(clauses), tuple(params)


def _like_pattern(query: str) -> str:
    tokens = [token for token in query.replace("%", " ").replace("_", " ").split() if token]
    return "%" + "%".join(tokens[:4]) + "%"
