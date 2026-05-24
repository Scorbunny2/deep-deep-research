from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / ".memory" / "app.db"


@dataclass(frozen=True)
class AuthUser:
    id: int
    username: str


class AuthStore:
    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def register(self, username: str, password: str) -> tuple[AuthUser, str]:
        username = _clean_username(username)
        _validate_password(password)
        salt = secrets.token_hex(16)
        password_hash = _hash_password(password, salt)
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    "insert into users(username, password_hash, salt) values (?, ?, ?)",
                    (username, password_hash, salt),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("用户名已存在。") from exc
            user = AuthUser(id=int(cursor.lastrowid), username=username)
        return user, self.create_session(user.id)

    def login(self, username: str, password: str) -> tuple[AuthUser, str]:
        username = _clean_username(username)
        with self._connect() as conn:
            row = conn.execute(
                "select id, username, password_hash, salt from users where username = ?",
                (username,),
            ).fetchone()
        if row is None or not secrets.compare_digest(row["password_hash"], _hash_password(password, row["salt"])):
            raise ValueError("用户名或密码错误。")
        user = AuthUser(id=int(row["id"]), username=row["username"])
        return user, self.create_session(user.id)

    def create_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        token_hash = _hash_token(token)
        with self._connect() as conn:
            conn.execute(
                "insert into sessions(token_hash, user_id) values (?, ?)",
                (token_hash, user_id),
            )
        return token

    def user_for_token(self, token: str | None) -> AuthUser | None:
        if not token:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                select users.id, users.username
                from sessions
                join users on users.id = sessions.user_id
                where sessions.token_hash = ?
                """,
                (_hash_token(token),),
            ).fetchone()
        if row is None:
            return None
        return AuthUser(id=int(row["id"]), username=row["username"])

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as conn:
            conn.execute("delete from sessions where token_hash = ?", (_hash_token(token),))

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                create table if not exists users(
                    id integer primary key autoincrement,
                    username text not null unique,
                    password_hash text not null,
                    salt text not null,
                    created_at text not null default current_timestamp
                )
                """
            )
            conn.execute(
                """
                create table if not exists sessions(
                    token_hash text primary key,
                    user_id integer not null references users(id) on delete cascade,
                    created_at text not null default current_timestamp
                )
                """
            )


def _clean_username(username: str) -> str:
    cleaned = " ".join(username.strip().split())
    if len(cleaned) < 2:
        raise ValueError("用户名至少需要 2 个字符。")
    if len(cleaned) > 40:
        raise ValueError("用户名不能超过 40 个字符。")
    if not all(char.isalnum() or char in {"_", "-", "."} for char in cleaned):
        raise ValueError("用户名只能包含字母、数字、下划线、横线和点。")
    return cleaned


def _validate_password(password: str) -> None:
    if len(password) < 8:
        raise ValueError("密码至少需要 8 个字符。")
    if password.strip() != password:
        raise ValueError("密码开头和结尾不能是空格。")
    if not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
        raise ValueError("密码需要同时包含字母和数字。")


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        120_000,
    ).hex()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
