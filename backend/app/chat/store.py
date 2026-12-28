"""SQLite store for shared chat sessions and long-term memory.

The default path is in the user's home folder so the web chat and the MCP server, which each CLI
starts from its own working directory, always open the same file.
"""
from __future__ import annotations

import os
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

Author = Literal["user", "claude", "gpt", "gemini"]
MAX_MEMORY_CHARS = 1000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions(
  id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
  summary_upto INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  author TEXT NOT NULL, text TEXT NOT NULL, error INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS messages_session ON messages(session_id, id);
CREATE TABLE IF NOT EXISTS memories(
  id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL UNIQUE, source TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(text, tokenize='unicode61 remove_diacritics 2');
"""


class Session(BaseModel):
    id: str
    title: str
    summary: str = ""
    summary_upto: int = 0
    updated_at: str


class Message(BaseModel):
    id: int
    session_id: str
    author: Author
    text: str
    error: bool = False
    created_at: str


class Memory(BaseModel):
    id: int
    text: str
    source: str
    created_at: str


def default_db_path() -> Path:
    return Path(os.environ.get("AI_OFFICE_CHAT_DB") or Path.home() / ".ai-office" / "chat.db")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ChatStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    # ---------------------------------------------------------------- sessions
    def create_session(self, title: str = "Cuộc trò chuyện mới") -> Session:
        session = Session(id=uuid.uuid4().hex, title=title.strip()[:80] or "Cuộc trò chuyện mới", updated_at=_now())
        with self._db() as db:
            db.execute("INSERT INTO sessions(id,title,updated_at) VALUES(?,?,?)",
                       (session.id, session.title, session.updated_at))
        return session

    def list_sessions(self) -> list[Session]:
        with self._db() as db:
            return [Session(**dict(r)) for r in db.execute("SELECT * FROM sessions ORDER BY updated_at DESC, rowid DESC")]

    def get_session(self, session_id: str) -> Session | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        return Session(**dict(row)) if row else None

    def rename_session(self, session_id: str, title: str) -> None:
        with self._db() as db:
            db.execute("UPDATE sessions SET title=? WHERE id=?", (title.strip()[:80], session_id))

    def delete_session(self, session_id: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE id=?", (session_id,))

    def set_summary(self, session_id: str, summary: str, upto: int) -> None:
        with self._db() as db:
            db.execute("UPDATE sessions SET summary=?, summary_upto=? WHERE id=?", (summary, upto, session_id))

    # ---------------------------------------------------------------- messages
    def add_message(self, session_id: str, author: Author, text: str, error: bool = False) -> Message:
        now = _now()
        with self._db() as db:
            cur = db.execute("INSERT INTO messages(session_id,author,text,error,created_at) VALUES(?,?,?,?,?)",
                             (session_id, author, text, int(error), now))
            db.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, session_id))
        return Message(id=cur.lastrowid, session_id=session_id, author=author, text=text, error=error, created_at=now)

    def messages(self, session_id: str, after: int = 0) -> list[Message]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM messages WHERE session_id=? AND id>? ORDER BY id", (session_id, after))
            return [Message(**dict(r)) for r in rows]

    # ---------------------------------------------------------------- memory
    def add_memory(self, text: str, source: str) -> Memory | None:
        """Save one fact. Returns None when it is blank or already stored."""
        text = " ".join(text.split())[:MAX_MEMORY_CHARS]
        if not text:
            return None
        now = _now()
        with self._db() as db:
            cur = db.execute("INSERT OR IGNORE INTO memories(text,source,created_at) VALUES(?,?,?)", (text, source, now))
            if not cur.rowcount:
                return None
            db.execute("INSERT INTO memories_fts(rowid,text) VALUES(?,?)", (cur.lastrowid, text))
        return Memory(id=cur.lastrowid, text=text, source=source, created_at=now)

    def list_memories(self) -> list[Memory]:
        with self._db() as db:
            return [Memory(**dict(r)) for r in db.execute("SELECT * FROM memories ORDER BY id DESC")]

    def delete_memory(self, memory_id: int) -> None:
        with self._db() as db:
            db.execute("DELETE FROM memories WHERE id=?", (memory_id,))
            db.execute("DELETE FROM memories_fts WHERE rowid=?", (memory_id,))

    def search_memories(self, query: str, limit: int = 20) -> list[Memory]:
        """Full-text search that ignores Vietnamese diacritics (except đ/d)."""
        words = list(dict.fromkeys(re.findall(r"\w+", query.lower())))[:40]
        if not words:
            return []
        match = " OR ".join(f'"{w}"' for w in words)
        with self._db() as db:
            rows = db.execute(
                "SELECT m.* FROM memories_fts f JOIN memories m ON m.id=f.rowid "
                "WHERE memories_fts MATCH ? ORDER BY bm25(memories_fts) LIMIT ?", (match, limit))
            return [Memory(**dict(r)) for r in rows]
