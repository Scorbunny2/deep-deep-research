from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from .embeddings import EmbeddingIndex, VectorHit
from .fts import build_fts_query
from .schema import initialize_database, initialize_index


class MemoryStore:
    def __init__(self, root: str | Path | None = None, *, user_id: int | None = None) -> None:
        self.root = Path(root or os.getenv("MEMORY_ROOT", ".memory"))
        self.user_id = user_id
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


def _like_pattern(query: str) -> str:
    tokens = [token for token in query.replace("%", " ").replace("_", " ").split() if token]
    return "%" + "%".join(tokens[:4]) + "%"
