"""Messages that are sent again on chosen days, while the app is open."""

import asyncio
import json
import logging
from datetime import datetime, timedelta

from pydantic import BaseModel, Field, field_validator

from backend.app.chat.cli import Provider
from backend.app.chat.runs import Saving
from backend.app.chat.store import ChatStore

log = logging.getLogger(__name__)
LIMIT = 30
_TABLE = """CREATE TABLE IF NOT EXISTS schedules(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  plan TEXT NOT NULL, next_at TEXT NOT NULL, last_at TEXT NOT NULL DEFAULT '', problem TEXT NOT NULL DEFAULT '',
  enabled INTEGER NOT NULL DEFAULT 1)"""


class Plan(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    targets: list[Provider] = Field(min_length=1, max_length=3)
    models: dict[Provider, str] = Field(default_factory=dict)
    squad: str = Field(default="", max_length=40)
    web: bool = False
    backup: bool = False
    saving: Saving = "save"
    auto: bool = False
    days: list[int] = Field(min_length=1, max_length=7)  # 0 is Monday
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @field_validator("days")
    @classmethod
    def _days(cls, value: list[int]) -> list[int]:
        if any(d not in range(7) for d in value):
            raise ValueError("a day is 0 to 6")
        return sorted(set(value))


class Schedule(BaseModel):
    id: int
    session_id: str
    title: str
    plan: Plan
    next_at: str
    last_at: str
    problem: str
    enabled: bool


def next_time(plan: Plan, after: datetime) -> datetime:
    """The first chosen day and time later than ``after``, in the computer's own time."""
    hour, minute = map(int, plan.time.split(":"))
    for ahead in range(8):
        at = (after + timedelta(days=ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if at > after and at.weekday() in plan.days:
            return at
    raise ValueError("no day chosen")


class Schedules:
    def __init__(self, store: ChatStore) -> None:
        self.store = store
        with store._db() as db:
            db.execute(_TABLE)

    def list(self) -> list[Schedule]:
        with self.store._db() as db:
            rows = db.execute("SELECT s.*, c.title FROM schedules s JOIN sessions c ON c.id = s.session_id ORDER BY s.next_at").fetchall()
        return [Schedule(**{**dict(r), "plan": json.loads(r["plan"])}) for r in rows]

    def add(self, session_id: str, plan: Plan, now: datetime | None = None) -> None:
        with self.store._db() as db:
            db.execute("INSERT INTO schedules(session_id, plan, next_at) VALUES (?, ?, ?)",
                       (session_id, plan.model_dump_json(), next_time(plan, now or datetime.now()).isoformat()))

    def enable(self, schedule_id: int, enabled: bool, now: datetime | None = None) -> bool:
        """Turning one on again waits for its next time; what was missed while off is not made up."""
        found = next((s for s in self.list() if s.id == schedule_id), None)
        if found:
            with self.store._db() as db:
                db.execute("UPDATE schedules SET enabled = ?, next_at = ?, problem = '' WHERE id = ?",
                           (enabled, next_time(found.plan, now or datetime.now()).isoformat(), schedule_id))
        return found is not None

    def delete(self, schedule_id: int) -> None:
        with self.store._db() as db:
            db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))

    def due(self, hub, now: datetime | None = None) -> int:
        """Send what is due. A time missed while the app was closed is made up once, not once per missed day."""
        now, sent = now or datetime.now(), 0
        for one in self.list():
            if not one.enabled or datetime.fromisoformat(one.next_at) > now or hub.busy(one.session_id):
                continue  # a busy conversation is tried again at the next look
            with self.store._db() as db:  # moved on first, so a failure cannot send it again and again
                db.execute("UPDATE schedules SET next_at = ?, last_at = ?, problem = '' WHERE id = ?",
                           (next_time(one.plan, now).isoformat(), now.isoformat(timespec="seconds"), one.id))
            try:
                p = one.plan
                hub.send(one.session_id, p.text, p.targets, p.models, squad=p.squad, web=p.web, backup=p.backup, saving=p.saving, auto=p.auto)
                sent += 1
            except Exception as exc:  # one broken schedule must not stop the others
                log.exception("schedule %s failed", one.id)
                with self.store._db() as db:
                    db.execute("UPDATE schedules SET problem = ? WHERE id = ?", (str(exc)[:300], one.id))
        return sent

    async def watch(self, hub, every: float = 20) -> None:
        while True:
            try:
                self.due(hub)
            except Exception:
                log.exception("schedules")
            await asyncio.sleep(every)
