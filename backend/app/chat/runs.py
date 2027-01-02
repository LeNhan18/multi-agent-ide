"""What the agents really did for each message: who worked, with which AI, which tools, who handed over to whom."""
from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Callable
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

from backend.app.chat.cli import Provider
from backend.app.chat.store import ChatStore
from backend.app.core.events import AgentEventPayload, EventType
from backend.app.graphs.office import AUDIT, PRODUCER, REVIEWER, SPECIALIST

Status = Literal["running", "done", "needs_human", "failed", "stopped"]
KEEP_RUNS = 60
_SQUADS = Path(__file__).parents[3] / "frontend" / "public" / "workflow-lab" / "squads.js"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  squad TEXT NOT NULL, request TEXT NOT NULL, agents TEXT NOT NULL, config TEXT NOT NULL,
  status TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS run_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, role INTEGER NOT NULL, label TEXT NOT NULL, detail TEXT NOT NULL, provider TEXT NOT NULL,
  to_role INTEGER, status TEXT NOT NULL, tokens INTEGER NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS run_events_run ON run_events(run_id, id);
CREATE TABLE IF NOT EXISTS token_use(
  day TEXT NOT NULL, provider TEXT NOT NULL, tokens INTEGER NOT NULL, replies INTEGER NOT NULL, PRIMARY KEY(day, provider));
CREATE TABLE IF NOT EXISTS cache_use(
  day TEXT NOT NULL, provider TEXT NOT NULL, read INTEGER NOT NULL, cached INTEGER NOT NULL, PRIMARY KEY(day, provider));
"""


Saving = Literal["save", "balanced", "deep"]  # how much a message may cost


class Usage(BaseModel):
    """Tokens the CLIs reported, cache included. They are a measure of work, not a price."""
    provider: str
    today: int = 0
    week: int = 0
    replies: int = 0  # in the last 7 days
    cache: int | None = None  # percent of the input taken from the prompt cache, in the last 7 days


class Squad(BaseModel):
    id: str
    name: str
    product: str
    roles: list[str]


@cache
def squads() -> dict[str, Squad]:
    """Read from the file the office pages use, so names exist in one place."""
    rows = re.findall(r"^ (\w+):\['([^']*)','([^']*)',\[([^\]]*)\]\]", _SQUADS.read_text(encoding="utf-8"), re.M)
    return {key: Squad(id=key, name=name, product=product, roles=re.findall(r"'([^']*)'", roles))
            for key, name, product, roles in rows}


def assign(targets: list[Provider]) -> list[str]:
    """One AI per role, by role number. The reviewer is a different AI than the producer whenever there are two."""
    agents: list[str] = [targets[0]] * 6
    agents[REVIEWER] = targets[1 % len(targets)]
    agents[SPECIALIST] = targets[2 % len(targets)]
    agents[AUDIT] = ""
    return agents


MAX_TRAIL = 60


class Run(BaseModel):
    id: str
    session_id: str
    squad: str  # "" when the selected AIs answered directly
    request: str
    agents: list[str]
    status: Status
    created_at: float
    kids: list[dict] = []  # branches of a squad's producer, with the role numbers after the six fixed ones
    team: list[dict] = []  # members of a team made for this request, by role number: name, goal, provider

    @model_validator(mode="before")
    @classmethod
    def _members(cls, data: object) -> object:
        if isinstance(data, dict) and isinstance(data.get("config"), str):
            config = json.loads(data["config"])
            data = {**data, "team": config.get("team", []), "kids": config.get("kids", [])}
        return data

    @field_validator("agents", mode="before")
    @classmethod
    def _parse(cls, value: object) -> object:
        return json.loads(value) if isinstance(value, str) else value


class RunEvent(BaseModel):
    id: int
    kind: Literal["start", "tool", "plan", "done", "pass", "end"]
    role: int
    label: str = ""
    detail: str = ""
    provider: str = ""
    to_role: int | None = None
    status: str = ""
    tokens: int = 0
    at: float


_BUS = {"tool": EventType.TOOL_CALL_START, "plan": EventType.ARTIFACT_UPDATED}


class Runs:
    def __init__(self, store: ChatStore, publish: Callable[[AgentEventPayload], None] | None = None) -> None:
        self.store, self.publish = store, publish
        self.heard: Callable[[], None] | None = None  # told about every event
        with store._db() as db:
            db.executescript(_SCHEMA)
            # Nothing survives a restart of the backend, so a run still marked as running was cut off.
            db.execute("UPDATE runs SET status='stopped' WHERE status='running'")

    def create(self, session_id: str, squad: str, request: str, agents: list[str], config: dict) -> Run:
        run = Run(id=uuid.uuid4().hex, session_id=session_id, squad=squad, request=" ".join(request.split())[:200],
                  agents=agents, status="running", created_at=time.time())
        with self.store._db() as db:
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)", (
                run.id, session_id, squad, run.request, json.dumps(agents), json.dumps(config), run.status, run.created_at))
            db.execute("DELETE FROM runs WHERE status!='running' AND id NOT IN "
                       "(SELECT id FROM runs ORDER BY created_at DESC LIMIT ?)", (KEEP_RUNS,))
        return run

    def add(self, run_id: str, kind: str, role: int, *, label: str = "", detail: str = "", provider: str = "",
            to: int | None = None, status: str = "", tokens: int = 0) -> None:
        detail = detail if kind == "plan" else detail[:6000]
        with self.store._db() as db:
            db.execute("INSERT INTO run_events(run_id,kind,role,label,detail,provider,to_role,status,tokens,at) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (run_id, kind, role, label[:200], detail, provider, to, status, tokens, time.time()))
            if tokens and provider:
                db.execute("INSERT INTO token_use VALUES(?,?,?,1) ON CONFLICT(day,provider) DO UPDATE SET "
                           "tokens=tokens+excluded.tokens, replies=replies+1", (date.today().isoformat(), provider, tokens))
        if self.heard:
            self.heard()
        if self.publish:
            event = EventType.HITL_INTERRUPT_REQUIRED if status in ("WAITING_FOR_HUMAN", "needs_human") else (
                _BUS.get(kind, EventType.AGENT_STATE_CHANGE))
            self.publish(AgentEventPayload(event_type=event, agent_id=f"office-{role}", task_id=run_id, payload={
                "kind": kind, "label": label, "detail": detail[:300], "provider": provider, "to": to, "status": status,
                "tokens": tokens}))

    def finish(self, run_id: str, status: Status) -> None:
        with self.store._db() as db:
            db.execute("UPDATE runs SET status=? WHERE id=?", (status, run_id))
        self.add(run_id, "end", PRODUCER, status=status)

    def count_cache(self, provider: str, read: int, cached: int) -> None:
        if read <= 0:
            return
        with self.store._db() as db:
            db.execute("INSERT INTO cache_use VALUES(?,?,?,?) ON CONFLICT(day,provider) DO UPDATE SET read=read+excluded.read, "
                       "cached=cached+excluded.cached", (date.today().isoformat(), provider, read, cached))

    def set_agents(self, run_id: str, agents: list[str]) -> None:
        with self.store._db() as db:
            db.execute("UPDATE runs SET agents=? WHERE id=?", (json.dumps(agents), run_id))

    def usage(self) -> list[Usage]:
        today = date.today()
        with self.store._db() as db:
            rows = db.execute("SELECT * FROM token_use WHERE day>?", ((today - timedelta(days=7)).isoformat(),)).fetchall()
            cache = {r["provider"]: round(100 * r["c"] / r["r"]) for r in db.execute(
                "SELECT provider, SUM(read) r, SUM(cached) c FROM cache_use WHERE day>? GROUP BY provider", ((today - timedelta(days=7)).isoformat(),))}
        return [Usage(provider=p, today=sum(r["tokens"] for r in rows if r["provider"] == p and r["day"] == today.isoformat()),
                      week=sum(r["tokens"] for r in rows if r["provider"] == p), replies=sum(r["replies"] for r in rows if r["provider"] == p),
                      cache=cache.get(p))
                for p in ("claude", "gpt", "gemini")]

    def restart(self, run_id: str) -> None:
        with self.store._db() as db:
            db.execute("UPDATE runs SET status='running' WHERE id=?", (run_id,))

    def list(self, limit: int = 20) -> list[Run]:
        with self.store._db() as db:
            return [Run(**dict(r)) for r in db.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))]

    def get(self, run_id: str) -> Run | None:
        with self.store._db() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return Run(**dict(row)) if row else None

    def config(self, run_id: str) -> dict:
        with self.store._db() as db:
            return json.loads(db.execute("SELECT config FROM runs WHERE id=?", (run_id,)).fetchone()["config"])

    def set_config(self, run_id: str, config: dict) -> None:
        with self.store._db() as db:
            db.execute("UPDATE runs SET config=? WHERE id=?", (json.dumps(config), run_id))

    def delete_newest(self, session_id: str, count: int) -> None:
        with self.store._db() as db:
            db.execute("DELETE FROM runs WHERE id IN (SELECT id FROM runs WHERE session_id=? ORDER BY created_at DESC LIMIT ?)", (session_id, count))

    def latest(self, session_id: str) -> Run | None:
        with self.store._db() as db:
            row = db.execute("SELECT * FROM runs WHERE session_id=? ORDER BY created_at DESC LIMIT 1",
                             (session_id,)).fetchone()
        return Run(**dict(row)) if row else None

    def trail(self, run_id: str, provider: str, after: float, tokens: int = 0) -> dict:
        """What one assistant did since ``after``, short enough to keep with its answer. Repeats are counted once."""
        with self.store._db() as db:
            rows = db.execute("SELECT label,detail FROM run_events WHERE run_id=? AND provider=? AND kind='tool' AND at>=? ORDER BY id",
                              (run_id, provider, after)).fetchall()
        steps = list(dict.fromkeys((r["label"], r["detail"][:200]) for r in rows))
        return {"seconds": round(time.time() - after), "tokens": tokens, "steps": [list(s) for s in steps[-MAX_TRAIL:]], "more": max(len(steps) - MAX_TRAIL, 0)}

    def events(self, run_id: str, after: int = 0) -> list[RunEvent]:
        with self.store._db() as db:
            return [RunEvent(**dict(r)) for r in db.execute(
                "SELECT * FROM run_events WHERE run_id=? AND id>? ORDER BY id", (run_id, after))]
