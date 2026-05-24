from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .auth import DB_PATH


CONTEXT_TURNS = 10
SUMMARY_RECENT_TURNS = 8
USER_LIMIT = 1800
ASSISTANT_LIMIT = 6000


@dataclass(frozen=True)
class ConversationTurn:
    role: str
    content: str


class ConversationStore:
    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def append(self, *, user_id: int, session_id: str, role: str, content: str) -> None:
        session_id = _clean_session_id(session_id)
        role = role.strip()
        content = _clean_content(content)
        if role not in {"user", "assistant"} or not content:
            return
        with self._connect() as conn:
            if role == "user":
                conn.execute(
                    """
                    insert into conversation_sessions(user_id, session_id, title, updated_at)
                    values (?, ?, ?, current_timestamp)
                    on conflict(user_id, session_id) do update set updated_at = current_timestamp
                    """,
                    (user_id, session_id, content[:80]),
                )
            else:
                conn.execute(
                    """
                    insert into conversation_sessions(user_id, session_id, updated_at)
                    values (?, ?, current_timestamp)
                    on conflict(user_id, session_id) do update set updated_at = current_timestamp
                    """,
                    (user_id, session_id),
                )
            conn.execute(
                """
                insert into conversation_messages(user_id, session_id, role, content)
                values (?, ?, ?, ?)
                """,
                (user_id, session_id, role, content),
            )

    def message_count(self, *, user_id: int, session_id: str) -> int:
        session_id = _clean_session_id(session_id)
        with self._connect() as conn:
            row = conn.execute(
                """
                select count(*) as count
                from conversation_messages
                where user_id = ? and session_id = ?
                """,
                (user_id, session_id),
            ).fetchone()
        return int(row["count"]) if row is not None else 0

    def get_summary(self, *, user_id: int, session_id: str) -> str:
        session_id = _clean_session_id(session_id)
        with self._connect() as conn:
            row = conn.execute(
                """
                select summary
                from conversation_sessions
                where user_id = ? and session_id = ?
                """,
                (user_id, session_id),
            ).fetchone()
        return (row["summary"] or "") if row is not None else ""

    def update_summary(self, *, user_id: int, session_id: str, summary: str) -> None:
        session_id = _clean_session_id(session_id)
        summary = _clean_content(summary)
        if not summary:
            return
        with self._connect() as conn:
            conn.execute(
                """
                insert into conversation_sessions(
                    user_id, session_id, summary, summary_updated_at, updated_at
                )
                values (?, ?, ?, current_timestamp, current_timestamp)
                on conflict(user_id, session_id) do update set
                    summary = excluded.summary,
                    summary_updated_at = excluded.summary_updated_at,
                    updated_at = excluded.updated_at
                """,
                (user_id, session_id, summary),
            )

    def recent(self, *, user_id: int, session_id: str, limit: int = CONTEXT_TURNS) -> list[ConversationTurn]:
        session_id = _clean_session_id(session_id)
        with self._connect() as conn:
            rows = conn.execute(
                """
                select role, content
                from conversation_messages
                where user_id = ? and session_id = ?
                order by id desc
                limit ?
                """,
                (user_id, session_id, limit),
            ).fetchall()
        return [
            ConversationTurn(role=row["role"], content=row["content"])
            for row in reversed(rows)
        ]

    def context_text(self, *, user_id: int, session_id: str) -> str:
        lines: list[str] = []
        summary = self.get_summary(user_id=user_id, session_id=session_id)
        if summary:
            lines.append("会话摘要:\n" + summary)
            recent_limit = SUMMARY_RECENT_TURNS
        else:
            recent_limit = CONTEXT_TURNS
        recent_lines: list[str] = []
        for turn in self.recent(user_id=user_id, session_id=session_id, limit=recent_limit):
            label = "用户" if turn.role == "user" else "助手"
            limit = ASSISTANT_LIMIT if turn.role == "assistant" else USER_LIMIT
            recent_lines.append(f"{label}: {_compact_content(turn.content, turn.role, limit)}")
        if recent_lines:
            lines.append("最近消息:\n" + "\n".join(recent_lines))
        return "\n\n".join(lines)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                create table if not exists conversation_sessions(
                    user_id integer not null references users(id) on delete cascade,
                    session_id text not null,
                    title text,
                    summary text not null default '',
                    summary_updated_at text,
                    updated_at text not null default current_timestamp,
                    created_at text not null default current_timestamp,
                    primary key(user_id, session_id)
                )
                """
            )
            conn.execute(
                """
                create table if not exists conversation_messages(
                    id integer primary key autoincrement,
                    user_id integer not null references users(id) on delete cascade,
                    session_id text not null,
                    role text not null,
                    content text not null,
                    created_at text not null default current_timestamp
                )
                """
            )
            conn.execute(
                """
                create index if not exists idx_conversation_messages_session
                on conversation_messages(user_id, session_id, id)
                """
            )


def _clean_session_id(session_id: str) -> str:
    cleaned = " ".join((session_id or "").strip().split())
    if not cleaned:
        raise ValueError("session_id is required.")
    return cleaned[:120]


def _clean_content(content: str) -> str:
    return " ".join((content or "").split())


def _compact_content(content: str, role: str, limit: int) -> str:
    normalized = _clean_content(content)
    if len(normalized) <= limit:
        return normalized
    if role != "assistant":
        return normalized[-limit:]
    keywords = ["结论", "建议", "推荐", "最推荐", "购买", "选型", "优先", "适合", "不建议", "总结"]
    fragments = [
        _clean_content(part)
        for part in content.replace("\n", "。").split("。")
        if any(keyword in part for keyword in keywords)
    ][-14:]
    parts = [
        f"报告开头：{normalized[:1400]}",
        f"报告关键片段：{'。'.join(fragments)}" if fragments else "",
        f"报告末尾：{normalized[-2600:]}",
    ]
    return "\n".join(part for part in parts if part)[:limit]
