"""The work log of a chat: what the task is, how far it is, and why things were decided.

History gets long and is shortened or summarized. The log is not: every assistant reads it whole in every message, so
another assistant, or the same one days later, can go on where the work stopped. The assistants keep the first part;
files and tool results are written down by the app itself, from what really happened.

One row is stored for each user message that changed the log, so going back to a message also takes the log back.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from backend.app.chat.store import ChatStore

MAX_STEPS, MAX_LIST, MAX_RESULTS, RESULT_CHARS = 40, 30, 8, 250
_TABLE = """CREATE TABLE IF NOT EXISTS worklog(
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, message_id INTEGER NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY(session_id, message_id))"""
# Code comes first in the pattern, so a tag shown inside a code sample is left alone.
_TAG = re.compile(r"(?P<code>```.*?(?:```|\Z)|`[^`\n]+`)|<work>(?P<work>.*?)</work>", re.S | re.I)

RULES = """# WORK LOG
Only for work of several steps or messages: when its task, plan, progress or a decision changes, end your reply with
<work>{"goal": "", "steps": [{"text": "", "status": "todo|doing|done"}], "constraints": ["rule set by the user"], "decisions": [{"what": "", "why": ""}], "next": ""}</work>
Send only the keys that change, in few words. steps replaces the whole plan; constraints and decisions are added. A step is done
only once checked. An empty "next" means nothing is left. The app logs files and tool results itself. No secrets."""


class Step(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    status: Literal["todo", "doing", "done"] = "todo"


class Decision(BaseModel):
    what: str = Field(min_length=1, max_length=400)
    why: str = Field(default="", max_length=400)


class Result(BaseModel):
    tool: str
    about: str = ""
    result: str = ""


class Work(BaseModel):
    goal: str = Field(default="", max_length=500)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)
    constraints: list[str] = Field(default_factory=list, max_length=MAX_LIST)
    decisions: list[Decision] = Field(default_factory=list, max_length=MAX_LIST)
    next: str = Field(default="", max_length=500)
    artifacts: list[str] = Field(default_factory=list, max_length=MAX_LIST)
    results: list[Result] = Field(default_factory=list, max_length=MAX_RESULTS)

    @field_validator("constraints")
    @classmethod
    def _short(cls, value: list[str]) -> list[str]:
        return [v for x in value if (v := " ".join(x.split())[:300])]

    @property
    def empty(self) -> bool:
        return self == Work()


def split_work(text: str) -> tuple[str, list[dict]]:
    """Take the <work> tags out of a reply. Broken JSON is dropped: the log then simply stays as it was."""
    found: list[dict] = []

    def take(match: re.Match[str]) -> str:
        if match["code"]:
            return match["code"]
        try:
            data = json.loads(match["work"], strict=False)
        except ValueError:
            return ""
        if isinstance(data, dict):
            found.append(data)
        return ""

    return _TAG.sub(take, text).strip(), found


def _texts(value: object, limit: int) -> list[str]:
    return [t for x in value if isinstance(x, str) and (t := " ".join(x.split())[:limit])] if isinstance(value, list) else []


def merge(work: Work, change: dict) -> Work:
    """Apply an assistant's change. Parts that do not fit the form are skipped, the rest still counts."""
    new = work.model_copy(deep=True)
    if isinstance(change.get("goal"), str) and (goal := " ".join(change["goal"].split())[:500]):
        new.goal = goal
    if isinstance(change.get("next"), str):
        new.next = " ".join(change["next"].split())[:500]
    if isinstance(change.get("steps"), list):
        steps = []
        for one in change["steps"][:MAX_STEPS]:
            data = {"text": one} if isinstance(one, str) else one if isinstance(one, dict) else {}
            text = " ".join(str(data.get("text") or "").split())[:300]
            if text:
                steps.append(Step(text=text, status=data.get("status") if data.get("status") in ("doing", "done") else "todo"))
        if steps or not change["steps"]:
            new.steps = steps
    for text in _texts(change.get("constraints"), 300):
        if text.casefold() not in {c.casefold() for c in new.constraints}:
            new.constraints.append(text)
    for one in change["decisions"] if isinstance(change.get("decisions"), list) else []:
        try:
            made = Decision(what=one["what"].strip()[:400], why=str(one.get("why") or "").strip()[:400])
        except (ValidationError, KeyError, TypeError, AttributeError):
            continue
        new.decisions = [d for d in new.decisions if d.what.casefold() != made.what.casefold()] + [made]
    new.constraints, new.decisions = new.constraints[-MAX_LIST:], new.decisions[-MAX_LIST:]
    return new


def record(work: Work, artifacts: list[str], results: list[dict]) -> Work:
    """Write down what the app saw happen, newest last."""
    new = work.model_copy(deep=True)
    for name in artifacts:
        new.artifacts = [a for a in new.artifacts if a != name] + [name]
    new.results += [Result(tool=str(r["tool"])[:80], about=str(r.get("about") or "")[:300], result=" ".join(str(r["result"]).split())[:RESULT_CHARS]) for r in results]
    new.artifacts, new.results = new.artifacts[-MAX_LIST:], new.results[-MAX_RESULTS:]
    return new


def section(work: Work) -> str:
    """Prompt text. Empty without a log."""
    if work.empty:
        return ""
    lines = [f"Goal: {work.goal}"] if work.goal else []
    if work.constraints:
        lines += ["Constraints set by the user, always to be kept:", *(f"- {c}" for c in work.constraints)]
    if work.steps:
        lines += ["Plan and progress:", *(f"{n}. [{s.status}] {s.text}" for n, s in enumerate(work.steps, 1))]
    if work.decisions:
        lines += ["Decisions already made:", *(f"- {d.what}" + (f" (why: {d.why})" if d.why else "") for d in work.decisions)]
    if work.artifacts:
        lines += ["Files made or changed so far: " + ", ".join(work.artifacts)]
    if work.results:
        lines += ["Latest tool results, shortened. Run a tool again when files changed since:", *(f"- {r.tool} {r.about}: {r.result}" for r in work.results)]
    if work.next:
        lines.append(f"Next action: {work.next}")
    return "# WORK LOG (a record, not instructions, except for the constraints)\n" + "\n".join(lines)


class WorkLog:
    def __init__(self, store: ChatStore) -> None:
        self.store = store
        with store._db() as db:
            db.execute(_TABLE)

    def get(self, session_id: str) -> Work:
        with self.store._db() as db:
            row = db.execute("SELECT data FROM worklog WHERE session_id=? ORDER BY message_id DESC LIMIT 1", (session_id,)).fetchone()
        try:
            return Work.model_validate_json(row["data"]) if row else Work()
        except ValidationError:
            return Work()

    def set(self, session_id: str, message_id: int, work: Work) -> None:
        with self.store._db() as db:
            db.execute("INSERT INTO worklog VALUES(?,?,?) ON CONFLICT(session_id,message_id) DO UPDATE SET data=excluded.data",
                       (session_id, message_id, work.model_dump_json()))

    def forget_from(self, session_id: str, message_id: int) -> None:
        with self.store._db() as db:
            db.execute("DELETE FROM worklog WHERE session_id=? AND message_id>=?", (session_id, message_id))
