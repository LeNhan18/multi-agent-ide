"""SQLite store for shared chat sessions and long-term memory.

The default path is in the user's home folder so the web chat and the MCP server, which each CLI
starts from its own working directory, always open the same file.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Author = Literal["user", "claude", "gpt", "gemini"]
MAX_MEMORY_CHARS = 1000
MAX_SKILLS = 150            # the names of the enabled ones go along with every message
MAX_PINNED = 30             # pinned entries go into every prompt, so their number is bounded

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
CREATE TABLE IF NOT EXISTS skills(
  id TEXT PRIMARY KEY, repo TEXT NOT NULL, path TEXT NOT NULL, commit_sha TEXT NOT NULL, name TEXT NOT NULL,
  description TEXT NOT NULL, body TEXT NOT NULL, auto INTEGER NOT NULL, scripts INTEGER NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS actions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  author TEXT NOT NULL, tool TEXT NOT NULL, args TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting');
"""
# Columns added after the first release; existing databases gain them on open.
_ADDED = (
    ("messages", "note", "TEXT NOT NULL DEFAULT ''"),
    ("messages", "files", "TEXT NOT NULL DEFAULT '[]'"),
    ("messages", "kind", "TEXT NOT NULL DEFAULT ''"),
    ("messages", "trail", "TEXT NOT NULL DEFAULT ''"),
    ("sessions", "workspace", "TEXT NOT NULL DEFAULT ''"),
    ("sessions", "draft", "TEXT NOT NULL DEFAULT ''"),
    ("memories", "pinned", "INTEGER NOT NULL DEFAULT 0"),
    ("memories", "updated_at", "TEXT NOT NULL DEFAULT ''"),
)


class SkillLimitError(ValueError):
    """Too many installed skills; the message is shown to the user."""


class PinLimitError(ValueError):
    """Too many pinned memories; the message is shown to the user."""


class Session(BaseModel):
    id: str
    title: str
    summary: str = ""
    summary_upto: int = 0
    workspace: str = Field(default="", exclude=True)  # JSON, read through chat.workspace
    draft: str = Field(default="", exclude=True)
    updated_at: str


class Message(BaseModel):
    id: int
    session_id: str
    author: Author
    text: str
    error: bool = False
    note: str = ""  # shown to the user under the message, never sent to an assistant
    files: list[str] = Field(default_factory=list)  # stored attachment names
    kind: str = ""  # "plan" for a plan that waits for the user's go-ahead, "auto" for one the app sent to go on
    trail: dict | None = None  # how the answer came about: seconds, tokens, steps [[what, detail]]
    created_at: str

    @field_validator("files", "trail", mode="before")
    @classmethod
    def _parse(cls, value: object) -> object:
        return (json.loads(value) if value else None) if isinstance(value, str) else value


class Memory(BaseModel):
    id: int
    text: str
    source: str
    pinned: bool = False
    created_at: str
    updated_at: str = ""

    @property
    def day(self) -> str:
        """Local date the entry was last written."""
        return datetime.fromisoformat(self.updated_at or self.created_at).astimezone().date().isoformat()


class Skill(BaseModel):
    id: str                 # owner/repo:folder
    repo: str
    path: str
    commit: str
    name: str
    description: str
    body: str = ""
    auto: bool = True       # False when its author wants it started by hand only
    scripts: bool = False   # it bundles scripts, which the chat never runs
    enabled: bool = True


class Action(BaseModel):
    """A write to an outside service that an assistant asked for and the user has not answered."""
    id: int
    author: Author
    tool: str
    args: dict

    @field_validator("args", mode="before")
    @classmethod
    def _parse(cls, value: object) -> object:
        return json.loads(value) if isinstance(value, str) else value


def default_db_path() -> Path:
    return Path(os.environ.get("AI_OFFICE_CHAT_DB") or Path.home() / ".ai-office" / "chat.db")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fold(text: str) -> str:
    """Lower case without accents, one character for each character."""
    return "".join("d" if c in "đĐ" else (unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in unicodedata.normalize("NFC", text))


def _clean(text: str) -> str:
    return " ".join(text.split())[:MAX_MEMORY_CHARS].rstrip()


class ChatStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            for table, column, kind in _ADDED:
                if column in {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}:
                    continue
                try:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
                except sqlite3.OperationalError as exc:
                    if "duplicate column" not in str(exc):  # another process added it first
                        raise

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

    def search(self, wanted: str, limit: int = 30) -> list[tuple[Session, str]]:
        """Conversations whose title or messages hold every word, accents and case aside, with a piece of the text."""
        words = fold(wanted).split()
        found: list[tuple[Session, str]] = []
        if not words:
            return found
        sessions = self.list_sessions()
        with self._db() as db:
            for session in sessions:
                if all(w in fold(session.title) for w in words):
                    found.append((session, ""))
                else:
                    for row in db.execute("SELECT text FROM messages WHERE session_id=? ORDER BY id DESC", (session.id,)):
                        plain = fold(row["text"])
                        if all(w in plain for w in words):
                            text = " ".join(row["text"].split())
                            at = max(fold(text).find(words[0]) - 40, 0)
                            found.append((session, ("…" if at else "") + text[at:at + 140]))
                            break
                if len(found) >= limit:
                    break
        return found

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

    def set_workspace(self, session_id: str, value: str) -> None:
        with self._db() as db:
            db.execute("UPDATE sessions SET workspace=? WHERE id=?", (value, session_id))

    def set_draft(self, session_id: str, value: str) -> None:
        with self._db() as db:
            db.execute("UPDATE sessions SET draft=? WHERE id=?", (value, session_id))

    def set_summary(self, session_id: str, summary: str, upto: int) -> None:
        with self._db() as db:
            db.execute("UPDATE sessions SET summary=?, summary_upto=? WHERE id=?", (summary, upto, session_id))

    # ---------------------------------------------------------------- messages
    def add_message(self, session_id: str, author: Author, text: str, error: bool = False, note: str = "",
                    files: list[str] | None = None, kind: str = "", trail: dict | None = None) -> Message:
        now = _now()
        with self._db() as db:
            cur = db.execute("INSERT INTO messages(session_id,author,text,error,note,files,kind,trail,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                             (session_id, author, text, int(error), note, json.dumps(files or []), kind, json.dumps(trail, ensure_ascii=False) if trail else "", now))
            db.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, session_id))
        return Message(id=cur.lastrowid, session_id=session_id, author=author, text=text, error=error, note=note,
                       files=files or [], kind=kind, trail=trail, created_at=now)

    def add_action(self, session_id: str, author: Author, tool: str, args: dict) -> bool:
        """False when the same request is waiting already."""
        packed = json.dumps(args, ensure_ascii=False, sort_keys=True)
        with self._db() as db:
            cur = db.execute("INSERT INTO actions(session_id,author,tool,args) SELECT ?,?,?,? WHERE NOT EXISTS("
                             "SELECT 1 FROM actions WHERE session_id=? AND tool=? AND args=? AND status='waiting')",
                             (session_id, author, tool, packed, session_id, tool, packed))
            return cur.rowcount > 0

    def was_refused(self, session_id: str, tool: str, args: dict) -> bool:
        with self._db() as db:
            return db.execute("SELECT 1 FROM actions WHERE session_id=? AND tool=? AND args=? AND status='refused'",
                              (session_id, tool, json.dumps(args, ensure_ascii=False, sort_keys=True))).fetchone() is not None

    def actions(self, session_id: str) -> list[Action]:
        with self._db() as db:
            return [Action(**dict(r)) for r in db.execute(
                "SELECT id,author,tool,args FROM actions WHERE session_id=? AND status='waiting' ORDER BY id", (session_id,))]

    def move_action(self, session_id: str, action_id: int, old: str, new: str) -> bool:
        """True for exactly one caller, so two clicks cannot write twice."""
        with self._db() as db:
            return db.execute("UPDATE actions SET status=? WHERE id=? AND session_id=? AND status=?",
                              (new, action_id, session_id, old)).rowcount > 0

    def delete_from(self, session_id: str, message_id: int) -> None:
        """Drop a message and everything after it, with the requests that still wait."""
        with self._db() as db:
            db.execute("DELETE FROM messages WHERE session_id=? AND id>=?", (session_id, message_id))
            db.execute("UPDATE actions SET status='refused' WHERE session_id=? AND status='waiting'", (session_id,))

    def set_note(self, message_id: int, note: str) -> None:
        with self._db() as db:
            db.execute("UPDATE messages SET note=? WHERE id=?", (note, message_id))

    def limited(self, minutes: int = 60) -> set[str]:
        """Assistants that refused for their usage limit a short while ago and have not answered since."""
        since = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with self._db() as db:
            rows = db.execute("SELECT author, error, kind FROM messages WHERE author<>'user' AND created_at>? ORDER BY id", (since,)).fetchall()
        return {author for author, (error, kind) in {r["author"]: (r["error"], r["kind"]) for r in rows}.items() if error and kind == "limit"}

    def messages(self, session_id: str, after: int = 0) -> list[Message]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM messages WHERE session_id=? AND id>? ORDER BY id", (session_id, after))
            return [Message(**dict(r)) for r in rows]

    # ---------------------------------------------------------------- memory
    def add_memory(self, text: str, source: str, pinned: bool = False) -> Memory | None:
        """Save one fact. Returns None when it is blank or already stored."""
        text = _clean(text)
        if not text:
            return None
        now = _now()
        with self._db() as db:
            cur = db.execute("INSERT OR IGNORE INTO memories(text,source,created_at,updated_at) VALUES(?,?,?,?)",
                             (text, source, now, now))
            if not cur.rowcount:
                return None
            db.execute("INSERT INTO memories_fts(rowid,text) VALUES(?,?)", (cur.lastrowid, text))
            if pinned:
                self._pin(db, cur.lastrowid)
            return self._memory(db, cur.lastrowid)

    def update_memory(self, memory_id: int, text: str, source: str, expected: str | None = None) -> Memory | None:
        """Replace an entry's text, keeping its id and pin.

        Returns None when the entry is gone, the text is blank, or it no longer reads ``expected``.
        If another entry already says the same, that entry is dropped so one remains.
        """
        text = _clean(text)
        if not text:
            return None
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = self._memory(db, memory_id)
            if old is None or (expected is not None and old.text != expected):
                return None
            twin = db.execute("SELECT id, pinned FROM memories WHERE text=? AND id<>?", (text, memory_id)).fetchone()
            if twin:
                self._drop(db, twin["id"])
            db.execute("UPDATE memories SET text=?, source=?, updated_at=?, pinned=? WHERE id=?",
                       (text, source, _now(), int(old.pinned or bool(twin and twin["pinned"])), memory_id))
            db.execute("UPDATE memories_fts SET text=? WHERE rowid=?", (text, memory_id))
            return self._memory(db, memory_id)

    def pin_memory(self, memory_id: int, pinned: bool) -> Memory | None:
        """Pinned entries are part of every prompt. Raises PinLimitError when full."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if pinned:
                self._pin(db, memory_id)
            else:
                db.execute("UPDATE memories SET pinned=0 WHERE id=?", (memory_id,))
            return self._memory(db, memory_id)

    def get_memory(self, memory_id: int) -> Memory | None:
        with self._db() as db:
            return self._memory(db, memory_id)

    def list_memories(self) -> list[Memory]:
        """Pinned entries first, then the most recently written."""
        with self._db() as db:
            return [Memory(**dict(r)) for r in db.execute(
                "SELECT * FROM memories ORDER BY pinned DESC, COALESCE(NULLIF(updated_at,''),created_at) DESC, id DESC")]

    def delete_memory(self, memory_id: int, expected: str | None = None) -> bool:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = self._memory(db, memory_id)
            if old is None or (expected is not None and old.text != expected):
                return False
            self._drop(db, memory_id)
        return True

    @staticmethod
    def _memory(db: sqlite3.Connection, memory_id: int) -> Memory | None:
        row = db.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        return Memory(**dict(row)) if row else None

    @staticmethod
    def _drop(db: sqlite3.Connection, memory_id: int) -> None:
        db.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        db.execute("DELETE FROM memories_fts WHERE rowid=?", (memory_id,))

    @staticmethod
    def _pin(db: sqlite3.Connection, memory_id: int) -> None:
        others = db.execute("SELECT COUNT(*) FROM memories WHERE pinned=1 AND id<>?", (memory_id,)).fetchone()[0]
        if others >= MAX_PINNED:
            raise PinLimitError(f"Chỉ ghim được {MAX_PINNED} mục. Hãy bỏ ghim một mục trước.")
        db.execute("UPDATE memories SET pinned=1 WHERE id=?", (memory_id,))

    # ---------------------------------------------------------------- skills
    def save_skills(self, skills: list[Skill]) -> None:
        """Install or replace skills, all or none. A replaced skill keeps its on/off state."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            for s in skills:
                db.execute(
                    "INSERT INTO skills(id,repo,path,commit_sha,name,description,body,auto,scripts) VALUES(?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET commit_sha=excluded.commit_sha, name=excluded.name, "
                    "description=excluded.description, body=excluded.body, auto=excluded.auto, scripts=excluded.scripts",
                    (s.id, s.repo, s.path, s.commit, s.name, s.description, s.body, int(s.auto), int(s.scripts)))
            if db.execute("SELECT COUNT(*) FROM skills").fetchone()[0] > MAX_SKILLS:
                raise SkillLimitError(f"Chỉ cài được {MAX_SKILLS} skill. Hãy gỡ bớt trước.")

    def list_skills(self) -> list[Skill]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM skills ORDER BY name COLLATE NOCASE, id")
            return [Skill(commit=r["commit_sha"], **{k: r[k] for k in r.keys() if k != "commit_sha"}) for r in rows]

    def enable_skill(self, skill_id: str, enabled: bool) -> bool:
        with self._db() as db:
            return bool(db.execute("UPDATE skills SET enabled=? WHERE id=?", (int(enabled), skill_id)).rowcount)

    def delete_skill(self, skill_id: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM skills WHERE id=?", (skill_id,))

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
