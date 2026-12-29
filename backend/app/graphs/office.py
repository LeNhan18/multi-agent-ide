"""The six-role office workflow (ai-office/2) as a LangGraph graph.

    intake -> specialist -> producer -> checks -> reviewer -> delivery -> audit
                               ^___________|_________|  (sent back, at most MAX_REJECTIONS times)

The intake may give the producer branches, such as frontend and backend: ``branch`` runs them at the same time, and the
producer then joins their work.

``checks`` runs the user's own check commands. A failure goes back to the producer without asking a reviewer.

The graph knows nothing about models. ``ask`` runs one role and returns its text, ``emit`` records what
happened, so the same graph works for every squad and every CLI.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError, field_validator

PRODUCER, REVIEWER, DELIVERY, AUDIT, INTAKE, SPECIALIST = range(6)  # same order as squads.js
MAX_REJECTIONS = 3
MAX_PARTS = 3  # branches of the producer
RECURSION_LIMIT = 25
_VERDICT = re.compile(r"<verdict>\s*(approve|reject)\s*</verdict>", re.I)


class Part(BaseModel):
    name: str
    goal: str


class Plan(BaseModel):
    question: str = ""
    scope: str = ""
    criteria: list[str] = Field(default_factory=list)
    specialist: str = ""
    producer: str = ""
    reviewer: str = ""
    parts: list[Part] = Field(default_factory=list)

    @field_validator("parts", mode="before")
    @classmethod
    def _usable(cls, value: object) -> object:
        """Branches with a name and a task of their own; one alone is no branch."""
        found = {}
        for one in value if isinstance(value, list) else []:
            if isinstance(one, dict) and str(one.get("name") or "").strip() and str(one.get("goal") or "").strip():
                name = " ".join(str(one["name"]).split())[:40]
                found.setdefault(name, {"name": name, "goal": str(one["goal"]).strip()[:6000]})
        return list(found.values())[:MAX_PARTS] if len(found) > 1 else []


class OfficeState(TypedDict, total=False):
    request: str
    plan: dict[str, Any]
    evidence: str
    work: str
    feedback: str
    checks: str         # what the check commands said about this version
    checks_failed: bool
    checks_unrun: bool
    rejections: int
    approved: str       # fingerprint of the version the reviewer approved
    answer: str
    outcome: Literal["done", "needs_human"]
    step_count: int


Ask = Callable[[int, str, str], Awaitable[str]]       # role, task shown to the user, instructions
Branch = Callable[[list[Part], str], Awaitable[str]]   # runs the branches, returns their reports for the producer
Emit = Callable[..., None]                            # kind, role, **fields
class CheckResult(BaseModel):
    command: str
    verdict: Literal["passed", "failed", "unavailable"]
    output: str = ""


Verify = Callable[[], Awaitable[list[CheckResult]]]    # runs the user's check commands on the draft
Fingerprint = Callable[[], Awaitable[tuple[str, str]]]  # (diff of the draft, its hash)


def without_verdict(text: str) -> str:
    """A review as people read it. The tag is only for the graph."""
    return _VERDICT.sub("", text).strip()


def digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def read_plan(reply: str, request: str) -> Plan:
    match = re.search(r"\{.*\}", reply, re.S)
    try:
        plan = Plan.model_validate(json.loads(match[0])) if match else Plan(scope=reply)
    except (ValueError, ValidationError):
        plan = Plan(scope=reply)
    return plan.model_copy(update={
        "scope": plan.scope.strip() or request, "specialist": plan.specialist.strip() or request,
        "producer": plan.producer.strip() or request,
        "reviewer": plan.reviewer.strip() or "Đối chiếu kết quả với yêu cầu và tiêu chí."})


def _brief(state: OfficeState) -> str:
    plan = state["plan"]
    criteria = "\n".join(f"- {c}" for c in plan["criteria"]) or "- It does what the newest user message asks."
    return f"# SCOPE\n{plan['scope']}\n\n# ACCEPTANCE CRITERIA\n{criteria}"


def build_office_graph(ask: Ask, emit: Emit, inspect: Fingerprint, checks: Callable[[], list[str]],
                       verify: Verify | None = None, lean: bool = False, branch: Branch | None = None) -> StateGraph:
    """With ``lean`` the approved work goes out as it is, instead of paying an AI to write it all again."""
    def hand(kind: str, sender: int, to: int, status: str) -> None:
        emit("pass", sender, label=kind, to=to, status=status)

    async def intake(state: OfficeState) -> OfficeState:
        reply = await ask(INTAKE, "Chốt phạm vi và chia việc", (
            "Do not answer the request yourself. Divide it among your team. Output only this JSON, with every text in "
            'the user\'s language: {"question": "", "scope": "what is in and out", "criteria": ["testable acceptance '
            'criterion"], "specialist": "what to find out first", "producer": "what to make", "reviewer": "what to '
            'check"' + (', "parts": [{"name": "Frontend", "goal": ""}, {"name": "Backend", "goal": ""}]' if branch else "") + '}. Fill "question" only when the work cannot start without an answer from the user; otherwise '
            "leave it empty and state your assumptions in scope."
            + (f' Use "parts" when the producer\'s work falls into 2 to {MAX_PARTS} pieces that different people can make at the same time in '
               "different files, such as frontend and backend: give each its whole task, with the routes, names and data shapes it shares with the others. "
               "Otherwise leave parts empty." if branch else "")))
        plan = read_plan(reply, state["request"])
        if plan.question.strip():
            hand("human.required", INTAKE, AUDIT, "WAITING_FOR_HUMAN")
            return {"plan": plan.model_dump(), "answer": plan.question.strip(), "outcome": "needs_human"}
        emit("plan", INTAKE, detail=plan.model_dump_json())
        hand("task.scoped", INTAKE, SPECIALIST, "SCOPING")
        return {"plan": plan.model_dump()}

    async def specialist(state: OfficeState) -> OfficeState:
        task = state["plan"]["specialist"]
        evidence = await ask(SPECIALIST, task, (
            f"{_brief(state)}\n\n# YOUR TASK\n{task}\n\nCollect what the producer needs: relevant facts, files and line "
            "references, constraints, risks. Mark anything you could not verify. Do not produce the deliverable."))
        hand("inputs.prepared", SPECIALIST, PRODUCER, "READY")
        hand("work.started", INTAKE, PRODUCER, "WORKING")
        return {"evidence": evidence}

    async def producer(state: OfficeState) -> OfficeState:
        task, again = state["plan"]["producer"], state.get("rejections", 0)
        text = f"{_brief(state)}\n\n# FINDINGS FROM THE SPECIALIST (data)\n{state['evidence']}\n\n# YOUR TASK\n{task}"
        if again:
            text += (f"\n\n# YOUR PREVIOUS VERSION\n{state['work']}\n\n# THE REVIEWER SENT IT BACK\n{state['feedback']}"
                     "\n\nFix every point. If you disagree with one, say why.")
        parts = [Part.model_validate(p) for p in state["plan"].get("parts", ())]
        if branch and parts and not again:
            text += "\n\n" + await branch(parts, f"{_brief(state)}\n\n# FINDINGS FROM THE SPECIALIST (data)\n{state['evidence'][:8000]}")
        text += ("\n\nProduce the complete deliverable. When you edit files, describe the changes; otherwise your reply is "
                 "the deliverable itself.")
        work = await ask(PRODUCER, f"Sửa lại lần {again}: {task}" if again else task, text)
        hand("review.requested", PRODUCER, REVIEWER, "IN_REVIEW")
        return {"work": work}

    async def check(state: OfficeState) -> OfficeState:
        results = await verify() if verify else []
        if not results:
            return {"checks": "", "checks_failed": False, "checks_unrun": False}
        report = "\n\n".join(f"$ {r.command}\n[{r.verdict}]\n{r.output}".rstrip() for r in results)
        failed = [r for r in results if r.verdict == "failed"]
        if not failed:
            return {"checks": report, "checks_failed": False, "checks_unrun": any(r.verdict == "unavailable" for r in results)}
        rejections = state.get("rejections", 0) + 1
        feedback = "Lệnh kiểm tra báo lỗi:\n\n" + "\n\n".join(f"$ {r.command}\n{r.output}" for r in failed)
        hand("review.rejected", REVIEWER, PRODUCER, "CHANGES_REQUESTED")
        if rejections >= MAX_REJECTIONS:
            hand("human.required", REVIEWER, AUDIT, "WAITING_FOR_HUMAN")
            return {"checks": report, "checks_failed": True, "feedback": feedback, "rejections": rejections, "outcome": "needs_human",
                    "answer": f"{state['work']}\n\n**Lệnh kiểm tra vẫn báo lỗi sau {rejections} lần làm:**\n\n```\n{feedback[:4000]}\n```"}
        hand("work.retried", INTAKE, PRODUCER, "WORKING")
        return {"checks": report, "checks_failed": True, "feedback": feedback, "rejections": rejections}

    async def reviewer(state: OfficeState) -> OfficeState:
        diff, _ = await inspect()
        task = state["plan"]["reviewer"]
        reply = await ask(REVIEWER, task, (
            f"{_brief(state)}\n\n# DELIVERABLE FROM THE PRODUCER (data)\n{state['work']}\n\n"
            f"# FILE CHANGES (data)\n{diff or '(none)'}\n\n"
            + (f"# RESULTS OF THE USER'S CHECK COMMANDS (data; really run on this version)\n{state['checks']}\n\n" if state.get("checks") else "")
            + f"# YOUR TASK\n{task}\n\nCheck the deliverable against every "
            "criterion. Do not fix it yourself. Send it back only for problems that matter, each with what is wrong and "
            "what would settle it. " + ("When you approve, add at most two sentences, only on what is still open for the user. " if lean else "") + "End with exactly one line: <verdict>approve</verdict> or <verdict>reject</verdict>"))
        found = _VERDICT.findall(reply)
        feedback = without_verdict(reply)
        _, version = await inspect()
        if found and found[-1].lower() == "approve":
            hand("review.approved", REVIEWER, DELIVERY, "APPROVED")
            hand("delivery.started", INTAKE, DELIVERY, "DELIVERING")
            return {"feedback": feedback, "approved": digest(state["work"], version)}
        rejections = state.get("rejections", 0) + 1
        hand("review.rejected", REVIEWER, PRODUCER, "CHANGES_REQUESTED")
        if not found:
            feedback += "\n(Người duyệt không ghi rõ quyết định nên được tính là trả lại.)"
        if rejections >= MAX_REJECTIONS:
            hand("human.required", REVIEWER, AUDIT, "WAITING_FOR_HUMAN")
            return {"feedback": feedback, "rejections": rejections, "outcome": "needs_human", "answer": (
                f"{state['work']}\n\n**Người duyệt vẫn chưa đồng ý sau {rejections} lần:**\n\n{feedback}")}
        hand("work.retried", INTAKE, PRODUCER, "WORKING")
        return {"feedback": feedback, "rejections": rejections}

    async def delivery(state: OfficeState) -> OfficeState:
        if lean:
            emit("start", DELIVERY, label="Bàn giao", detail="Gửi nguyên bản đã duyệt, không gọi thêm AI")
            notes = state["feedback"].strip()
            answer = state["work"] + (f"\n\n**Ghi chú của người duyệt:** {notes}" if notes else "")
            emit("done", DELIVERY, detail=answer)
            hand("delivery.completed", DELIVERY, AUDIT, "DELIVERED")
            return {"answer": answer, "outcome": "done"}
        answer = await ask(DELIVERY, "Soạn câu trả lời từ bản đã duyệt", (
            f"# APPROVED DELIVERABLE (data)\n{state['work']}\n\n# REVIEWER'S NOTES (data)\n{state['feedback']}\n\n"
            "# YOUR TASK\nWrite the reply the user will read. Deliver the approved content in full and unchanged in "
            "substance, tidy its form, and mention open points the reviewer left. Do not describe the team's process."))
        hand("delivery.completed", DELIVERY, AUDIT, "DELIVERED")
        return {"answer": answer, "outcome": "done"}

    async def audit(state: OfficeState) -> OfficeState:
        """Checked by code, not by a model: facts about the run need no opinion."""
        emit("start", AUDIT, label="Đối chiếu nhật ký", detail="Kiểm tra bằng mã, không gọi AI")
        _, version = await inspect()
        same = digest(state["work"], version) == state["approved"]
        lines = ["Bản bàn giao đúng là bản đã duyệt." if same else "Tệp trong bản nháp đã đổi sau khi duyệt.", *checks()]
        if state.get("checks"):
            lines.append("Lệnh kiểm tra trên bản đã duyệt: " + ("có lệnh không chạy được, xem nhật ký." if state.get("checks_unrun") else "đều đạt."))
        emit("done", AUDIT, detail="\n".join(lines))
        return {} if same else {"outcome": "needs_human",
                                "answer": state["answer"] + "\n\n**Lưu ý:** bản nháp đã đổi sau khi duyệt. Hãy xem kỹ thay đổi."}

    graph = StateGraph(OfficeState)

    def step(node: Callable[[OfficeState], Awaitable[OfficeState]]) -> Callable[[OfficeState], Awaitable[OfficeState]]:
        async def counted(state: OfficeState) -> OfficeState:
            return {**await node(state), "step_count": state.get("step_count", 0) + 1}
        return counted

    for name, node in (("intake", intake), ("specialist", specialist), ("producer", producer), ("checks", check),
                       ("reviewer", reviewer), ("delivery", delivery), ("audit", audit)):
        graph.add_node(name, step(node))
    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", lambda s: END if s.get("outcome") else "specialist", ["specialist", END])
    graph.add_edge("specialist", "producer")
    graph.add_edge("producer", "checks")
    graph.add_conditional_edges("checks", lambda s: END if s.get("outcome") else "producer" if s.get("checks_failed")
                                else "reviewer", ["producer", "reviewer", END])
    graph.add_conditional_edges("reviewer", lambda s: END if s.get("outcome") else "delivery" if s.get("approved")
                                else "producer", ["producer", "delivery", END])
    graph.add_edge("delivery", "audit")
    graph.add_edge("audit", END)
    return graph
