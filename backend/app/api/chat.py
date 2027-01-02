"""REST API and page for the shared chat. Local use only."""
from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from backend.app import update
from backend.app.chat import decide, project
from backend.app.chat.cli import COMMANDS, PROVIDERS, CLIError, Login, Model, Provider, executable
from backend.app.chat.files import MAX_FILE_BYTES, MAX_PER_MESSAGE, AttachmentError
from backend.app.chat.hub import ChatHub
from backend.app.chat.skills import PACKS, SOURCES, SkillCatalog, SkillError
from backend.app.chat.schedules import LIMIT, Plan, Schedule, Schedules
from backend.app.chat.store import Action, Memory, Message, PinLimitError, Session, Skill, SkillLimitError
from backend.app.chat.runs import Run, RunEvent, Saving, Squad, Usage, squads
from backend.app.chat.workspace import ConflictError, DraftView, FileSides, Grant, Workspace, WorkspaceError, pick_folder
from backend.app.chat.worklog import Work
from backend.app.tools import connectors, desktop, notion
from backend.app.tools.browser import BrowserError
from backend.app.tools.connectors import ToolError
from backend.app.tools.isolation import DraftError
from backend.app.tools.office import OfficeError

PAGE = Path(__file__).resolve().parents[3] / "frontend" / "public" / "shared-chat" / "index.html"
TEMPLATES = Path(project.__file__).with_name("templates.json")
# The Workflow Lab shows this page in a frame; no other site may.
FRAME_POLICY = f"frame-ancestors 'self' http://127.0.0.1:{int(os.environ.get('WORKFLOW_LAB_PORT') or 8080)}"
SITE_KEYS = {"Enter", "Backspace", "Delete", "Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End", "Control+a"}
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def local_only(request: Request) -> None:
    """This API starts programs, so other websites must not reach it.

    The Host check stops DNS rebinding. The custom header forces a CORS preflight, which fails
    because the app sends no CORS headers.
    """
    if request.url.hostname not in LOOPBACK or request.headers.get("x-ai-office") != "1":
        raise HTTPException(403, "Local requests only")


router = APIRouter(prefix="/api/chat", tags=["Shared chat"], dependencies=[Depends(local_only)])
page_router = APIRouter()


class GrantRequest(BaseModel):
    path: str = Field(default="", max_length=1000)


class Found(BaseModel):
    id: str
    title: str
    text: str


class RewindView(BaseModel):
    text: str
    files: list[str]
    note: str


class PackRequest(BaseModel):
    packs: list[str] = Field(min_length=1, max_length=20)


class RetryRequest(BaseModel):
    provider: Provider


class SwitchRequest(BaseModel):
    enabled: bool


class AnswerRequest(BaseModel):
    allow: bool
    always: bool = False  # for a command: also from now on


class FreefallRequest(BaseModel):
    plan: Literal["", "chatgpt", "own"]


class KeyRequest(BaseModel):
    key: str = Field(min_length=20, max_length=300, pattern=r"^\s*[\x21-\x7e]+\s*$")


class ConnectorView(BaseModel):
    notion: bool
    jev: bool = False
    freefall: str = ""  # whose model it uses: "chatgpt", "own", or "" while off
    freefall_installed: bool = False
    fixed: bool = False  # the key comes from an environment variable, so it cannot be removed here
    name: str = ""


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class SendRequest(BaseModel):
    text: str = Field(default="", max_length=100_000)
    files: list[str] = Field(default_factory=list, max_length=MAX_PER_MESSAGE)
    squad: str = Field(default="", max_length=40)  # a squad id has its six roles work on the message
    auto: bool = False  # the app picks the AI and its model
    saving: Saving = "save"  # how much the message may cost
    team: bool = False  # a lead divides the work among specialists made for it
    divide: bool = False  # the same, by itself, for large work
    through: bool = False  # the app sends the AI on until its work log has no next step
    backup: bool = False  # another AI may step in when one has reached its limit
    web: bool = False  # the assistants may search the web
    browser: bool = False  # an assistant may use a browser window the user watches
    plan: bool = False  # read only, and reply with a plan to approve
    targets: list[Provider] = Field(min_length=1, max_length=3)
    models: dict[Provider, str] = Field(default_factory=dict)
    skill: str = Field(default="auto", max_length=400)


class MemoryRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class MemoryPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=1000)
    pinned: bool | None = None


class BrowseRequest(BaseModel):
    repo: str = Field(min_length=3, max_length=300)


class InstallRequest(BaseModel):
    repo: str = Field(min_length=3, max_length=300)
    commit: str = Field(pattern="^[0-9a-f]{40}$")
    paths: list[str] = Field(min_length=1, max_length=80)


class SkillPatch(BaseModel):
    id: str = Field(max_length=400)
    enabled: bool


class CompleteRequest(BaseModel):
    provider: Provider
    instructions: str = Field(max_length=8000)
    prompt: str = Field(min_length=1, max_length=200_000)
    json_schema: dict


class ClarifyRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    provider: Provider


class ApplyRequest(BaseModel):
    choices: dict[str, Literal["mine", "draft"]] = Field(default_factory=dict, max_length=1000)
    only: list[str] | None = Field(default=None, min_length=1, max_length=5000)  # the rest stays in the draft


class DraftFile(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    text: str = Field(max_length=5_000_000)
    hash: str = Field(max_length=64)


class DropRequest(BaseModel):
    files: list[str] = Field(min_length=1, max_length=5000)


class StarterResult(BaseModel):
    skills: list[Skill]
    problems: list[str]


class RunView(BaseModel):
    run: Run
    events: list[RunEvent]


class SiteRequest(BaseModel):
    kind: Literal["click", "scroll", "text", "key", "go", "back", "reload", "window", "size", "close"]
    text: str = Field(default="", max_length=5000)
    x: float = Field(default=0, ge=0, le=1)
    y: float = Field(default=0, ge=0, le=1)
    y2: float = Field(default=0, ge=-5000, le=5000)  # how far to scroll
    width: int = Field(default=1280, ge=500, le=2000)
    height: int = Field(default=900, ge=400, le=2000)

    @field_validator("text")
    @classmethod
    def _key(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("kind") == "key" and value not in SITE_KEYS:
            raise ValueError("unknown key")
        return value


class SessionView(BaseModel):
    beat: int = 0  # give it back to wait for the next change
    session: Session
    messages: list[Message]
    waiting: list[Provider]
    live: dict[Provider, str] = Field(default_factory=dict)  # replies being written
    workspace: Workspace | None = None
    draft: bool = False
    rewindable: list[int] = Field(default_factory=list)  # messages that can be taken back
    rules: str = ""  # the project's rules file, when it has one
    team: list[dict] = Field(default_factory=list)  # members of a team at work, and how far they are
    doings: dict[Provider, dict] = Field(default_factory=dict)  # what each assistant has done so far in this answer
    actions: list[Action] = Field(default_factory=list)  # writes waiting for the user's yes
    work: Work = Field(default_factory=Work)  # goal, plan, decisions and what was done
    site: str = ""  # address of the page the assistants have open for this chat
    run: Run | None = None
    doing: RunEvent | None = None  # newest event of a run that is still going


def hub(request: Request) -> ChatHub:
    return request.app.state.chat


def known(session_id: str, chat: ChatHub = Depends(hub)) -> Session:
    session = chat.store.get_session(session_id)
    if session is None:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.")
    return session


@page_router.get("/chat", include_in_schema=False)
async def page() -> FileResponse:
    return FileResponse(PAGE, headers={"Cache-Control": "no-cache", "Content-Security-Policy": FRAME_POLICY})


@page_router.get("/chat/review.js", include_in_schema=False)
async def review_script() -> FileResponse:
    return FileResponse(PAGE.with_name("review.js"), headers={"Cache-Control": "no-cache"}, media_type="text/javascript")


@page_router.get("/chat/code.js", include_in_schema=False)
async def code_script() -> FileResponse:
    return FileResponse(PAGE.with_name("code.js"), headers={"Cache-Control": "no-cache"}, media_type="text/javascript")


@page_router.get("/chat/site.js", include_in_schema=False)
async def site_script() -> FileResponse:
    return FileResponse(PAGE.with_name("site.js"), headers={"Cache-Control": "no-cache"}, media_type="text/javascript")


@page_router.get("/chat/vendor/{name:path}", include_in_schema=False)
async def vendor(name: str) -> FileResponse:
    """The editor that shows changes, from this folder only."""
    root = PAGE.parents[1] / "vendor"
    file = (root / name).resolve()
    if not file.is_relative_to(root.resolve()) or not file.is_file():
        raise HTTPException(404, "Không có tệp này.")
    kind = {".js": "text/javascript", ".css": "text/css", ".ttf": "font/ttf"}.get(file.suffix)  # Windows may call .js text/plain
    return FileResponse(file, headers={"Cache-Control": "max-age=86400"}, media_type=kind)


@router.get("/providers")
async def providers() -> list[dict]:
    return [{"id": p, "command": COMMANDS[p], "installed": executable(p) is not None} for p in PROVIDERS]


@router.get("/models")
async def models(chat: ChatHub = Depends(hub)) -> dict[Provider, list[Model]]:
    lists = await asyncio.gather(*(asyncio.to_thread(chat.runner.models, p) for p in PROVIDERS))
    return dict(zip(PROVIDERS, lists))


# ------------------------------------------------------------------- sign-in
@router.get("/logins")
async def logins(chat: ChatHub = Depends(hub)) -> list[Login]:
    return await asyncio.gather(*(asyncio.to_thread(chat.runner.login_status, p) for p in PROVIDERS))


@router.post("/logins/{provider}", status_code=202)
async def login(provider: Provider, chat: ChatHub = Depends(hub)) -> None:
    try:
        await asyncio.to_thread(chat.runner.start_login, provider)
    except CLIError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/logins/{provider}/install", status_code=202)
async def install(provider: Provider, chat: ChatHub = Depends(hub)) -> None:
    chat.runner.start_install(provider)


@router.delete("/logins/{provider}", status_code=204)
async def logout(provider: Provider, chat: ChatHub = Depends(hub)) -> None:
    try:
        await asyncio.to_thread(chat.runner.logout, provider)
    except CLIError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/complete")
async def complete(body: CompleteRequest, request: Request, chat: ChatHub = Depends(hub)) -> dict[str, str]:
    """One structured answer from a signed-in CLI, for the Workflow Lab planner and file assistant."""
    prompt = (f"{body.instructions}\n\nReply with one JSON object matching this schema and nothing else:\n"
              f"{json.dumps(body.json_schema, ensure_ascii=False)}\n\n# INPUT\n{body.prompt}")
    group = f"complete-{uuid.uuid4().hex}"
    task = asyncio.create_task(asyncio.to_thread(chat.runner.run, body.provider, prompt, None, group))
    while not (await asyncio.wait({task}, timeout=0.5))[0]:
        if await request.is_disconnected():
            await chat.cancel(group)
    try:
        text = (await task).text
    except CLIError as exc:
        limited = re.search(r"limit|quota|\b429\b|hạn mức", str(exc), re.I)
        raise HTTPException(401 if exc.needs_login else 429 if limited else 502, str(exc)) from exc
    finally:
        chat.runner.begin(group)
    # Models sometimes wrap the object in a code fence.
    return {"text": text[text.find("{"):text.rfind("}") + 1]}


@router.post("/sessions/{session_id}/clarify")
async def clarify(body: ClarifyRequest, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> dict[str, str]:
    try:
        return {"text": await chat.clarify(session.id, body.provider, body.text)}
    except CLIError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/sessions")
async def sessions(chat: ChatHub = Depends(hub)) -> list[Session]:
    return chat.store.list_sessions()


@router.get("/home")
async def home(chat: ChatHub = Depends(hub)) -> dict:
    """What the start page shows: the newest conversations, and the work of each assistant."""
    everyone = [s for s in chat.store.list_sessions() if s.updated_at]
    rows = []
    for s in everyone[:8]:
        place = chat.workspaces.get(s)
        rows.append({"id": s.id, "title": s.title, "at": s.updated_at, "busy": bool(chat.waiting(s.id)), "draft": bool(s.draft),
                     "project": Path(place.path).name if place else "", "path": place.path if place else ""})
    return {"recent": rows, "usage": chat.runs.usage()}


@router.get("/update")
async def newer_version() -> update.Update:
    return await update.state()


@router.post("/update", status_code=204)
async def get_newer_version() -> None:
    try:
        await update.install()
    except update.UpdateError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/sessions", status_code=201)
async def create_session(chat: ChatHub = Depends(hub)) -> Session:
    return chat.store.create_session()


@router.get("/sessions/{session_id}")
async def read_session(since: int = 0, beat: int = -1, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> SessionView:
    if beat >= 0 and chat.waiting(session.id):  # a page that has the rest waits here, and sees each piece as it is written
        await chat.changed(beat, 1.0)
        session = known(session.id, chat)
    beat = chat.beat
    # Read `waiting` first: a reply landing in between is then shown early, never missed.
    waiting = chat.waiting(session.id)
    run = chat.runs.latest(session.id)
    workspace = chat.workspaces.get(session)
    events = chat.runs.events(run.id) if run and run.status == "running" else []
    return SessionView(beat=beat, session=session, messages=chat.store.messages(session.id, max(since - 1, 0)), waiting=waiting, live=chat.live(session.id),
                       workspace=workspace, draft=bool(session.draft),
                       rewindable=[i for i in chat.checkpoints.ids(session.id) if i > session.summary_upto],
                       rules=project.rules_file(Path(workspace.path)) if workspace else "",
                       doings={p: chat.runs.trail(run.id, p, chat.began(run, events, p)) for p in waiting}
                       if events and not run.squad and not (run.team and events[-1].role != len(run.team) - 1) else {},
                       team=chat.team(run, events) if events and (run.team or run.squad) else [],
                       actions=chat.store.actions(session.id), site=connectors.window().site(session.id), work=chat.work.get(session.id), run=run, doing=events[-1] if events else None)


@router.get("/sessions/{session_id}/site")
async def see_site(after: int = 0, session: Session = Depends(known)) -> dict | None:
    """The page the assistants use, as a picture. Waits a moment for a newer one than ``after``."""
    return await connectors.window().look(session.id, after)


@router.post("/sessions/{session_id}/site")
async def use_site(body: SiteRequest, session: Session = Depends(known)) -> dict[str, str]:
    """What the user presses or types in that picture themselves."""
    try:
        return {"note": await connectors.window().act(session.id, body.model_dump())}
    except BrowserError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/sessions/{session_id}/actions/{action_id}", status_code=204)
async def answer_action(action_id: int, body: AnswerRequest, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> None:
    try:
        await chat.answer_action(session.id, action_id, body.allow, body.always)
    except ToolError as exc:
        raise HTTPException(409, str(exc)) from exc


# ------------------------------------------------------------------- connections
@router.get("/connectors")
async def list_connectors(chat: ChatHub = Depends(hub)) -> ConnectorView:
    return ConnectorView(notion=bool(chat.keys.get("notion")), jev=bool(chat.keys.get("jev")), freefall=chat.keys.get("freefall"), freefall_installed=bool(desktop.client()), fixed=bool(os.environ.get("NOTION_API_KEY", "").strip()))


@router.put("/connectors/notion")
async def connect_notion(body: KeyRequest, chat: ChatHub = Depends(hub)) -> ConnectorView:
    try:
        name = await notion.check(body.key.strip())  # a key that does not work is never stored
        await asyncio.to_thread(chat.keys.set, "notion", body.key.strip())
    except notion.NotionError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "Không lưu được khóa trên máy này.") from exc
    return ConnectorView(notion=True, jev=bool(chat.keys.get("jev")), name=name)


@router.put("/connectors/freefall", status_code=204)
async def set_freefall(body: FreefallRequest, chat: ChatHub = Depends(hub)) -> None:
    """Let the assistants ask for work inside one app of this computer, or stop it with an empty plan."""
    if body.plan and not desktop.client():
        raise HTTPException(409, "Chưa cài Freefall trên máy này.")
    chat.keys.set("freefall", body.plan)


@router.post("/connectors/freefall/consent", status_code=204)
async def freefall_consent(chat: ChatHub = Depends(hub)) -> None:
    try:
        desktop.ask_consent(chat.keys.get("freefall"))
    except (desktop.DesktopError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/connectors/jev", status_code=204)
async def connect_jev(body: KeyRequest, chat: ChatHub = Depends(hub)) -> None:
    try:
        await decide.check(body.key.strip())
        await asyncio.to_thread(chat.keys.set, "jev", body.key.strip())
    except decide.DecideError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "Không lưu được khóa trên máy này.") from exc


@router.delete("/connectors/jev", status_code=204)
async def disconnect_jev(chat: ChatHub = Depends(hub)) -> None:
    await asyncio.to_thread(chat.keys.set, "jev", "")


@router.delete("/connectors/notion", status_code=204)
async def disconnect_notion(chat: ChatHub = Depends(hub)) -> None:
    await asyncio.to_thread(chat.keys.set, "notion", "")


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> None:
    await chat.cancel(session.id)
    await chat.wait(session.id)
    try:
        with chat.changing(session.id):
            await chat.workspaces.discard(chat.store.get_session(session.id))
    except (WorkspaceError, DraftError) as exc:
        raise HTTPException(409, str(exc)) from exc
    await chat.forget(session.id)
    chat.store.delete_session(session.id)
    await asyncio.to_thread(chat.attachments.delete, session.id)
    await asyncio.to_thread(chat.checkpoints.delete, session.id)
    await asyncio.to_thread(connectors.library().prune)  # text of its attachments


@router.patch("/sessions/{session_id}")
async def rename_session(body: RenameRequest, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Session:
    if not body.title.strip():
        raise HTTPException(422, "Tên trống.")
    chat.store.rename_session(session.id, body.title)
    return chat.store.get_session(session.id)


# --------------------------------------------------------------------- files
@router.get("/folders")
async def folders(chat: ChatHub = Depends(hub)) -> list[Grant]:
    """Folders the user has granted, each with the projects in it."""
    return await asyncio.to_thread(chat.workspaces.grants)


@router.post("/folders", status_code=201)
async def grant_folder(body: GrantRequest, chat: ChatHub = Depends(hub)) -> dict[str, str]:
    """Without a path, the system's folder dialog opens on this computer. An empty path back means it was closed."""
    try:
        path = body.path.strip() or await asyncio.to_thread(pick_folder)
        return {"path": chat.workspaces.grant(path) if path else ""}
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/folders", status_code=204)
async def revoke_folder(path: str, chat: ChatHub = Depends(hub)) -> None:
    chat.workspaces.revoke(path)


@router.post("/sessions/{session_id}/files", status_code=201)
async def upload(name: str, request: Request, session: Session = Depends(known),
                 chat: ChatHub = Depends(hub)) -> dict[str, str]:
    """The request body is the file itself."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(413, f"Tệp lớn hơn {MAX_FILE_BYTES // 1024 ** 2} MB.")
    try:
        return {"file": await asyncio.to_thread(chat.attachments.save, session.id, name, bytes(data))}
    except AttachmentError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/sessions/{session_id}/messages/{message_id}/file")
async def message_file(message_id: int, kind: Literal["docx", "pdf"], session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Response:
    """One reply as a Word or PDF file."""
    message = next((m for m in chat.store.messages(session.id, message_id - 1) if m.id == message_id), None)
    if message is None:
        raise HTTPException(404, "Tin nhắn này không còn nữa.")
    try:
        data = await asyncio.to_thread(connectors.file_bytes, f".{kind}", message.text, title=session.title)
    except OfficeError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(data, media_type="application/octet-stream", headers={"X-Content-Type-Options": "nosniff"})


@router.get("/sessions/{session_id}/files/{name}")
async def download(name: str, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Response:
    try:
        file = chat.attachments.path(session.id, name)
    except AttachmentError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(file, media_type="application/octet-stream", headers={"X-Content-Type-Options": "nosniff"})


# ---------------------------------------------------------------------- runs
@router.get("/templates")
async def templates() -> dict:
    """Ready-made tasks by field of work."""
    return json.loads(TEMPLATES.read_text(encoding="utf-8"))


@router.get("/squads")
async def list_squads() -> list[Squad]:
    return list(squads().values())


@router.get("/runs")
async def list_runs(chat: ChatHub = Depends(hub)) -> list[Run]:
    return chat.runs.list()


@router.get("/runs/{run_id}")
async def read_run(run_id: str, after: int = 0, chat: ChatHub = Depends(hub)) -> RunView:
    if (run := chat.runs.get(run_id)) is None:
        raise HTTPException(404, "Không tìm thấy lượt làm việc.")
    return RunView(run=run, events=chat.runs.events(run_id, after))


@router.put("/sessions/{session_id}/work", status_code=204)
async def edit_work(body: Work, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> None:
    """The user's own changes to the work log."""
    if chat.busy(session.id):
        raise HTTPException(409, "AI đang làm việc. Hãy chờ xong rồi sửa sổ công việc.")
    last = chat.store.messages(session.id)[-1:]
    chat.work.set(session.id, last[0].id if last else 0, body)


@router.post("/sessions/{session_id}/retry", status_code=202)
async def retry(body: RetryRequest, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Run:
    try:
        return chat.retry(session.id, body.provider)
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError:
        raise HTTPException(409, "AI đang làm việc.") from None


@router.post("/sessions/{session_id}/resume", status_code=202)
async def resume(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Run:
    try:
        return chat.resume(session.id)
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError:
        raise HTTPException(409, "AI đang làm việc.") from None


# ----------------------------------------------------------------- workspace
def idle(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Session:
    if chat.busy(session.id):
        raise HTTPException(409, "AI đang làm việc. Hãy chờ xong hoặc bấm Dừng.")
    return session


@router.put("/sessions/{session_id}/workspace")
async def set_workspace(body: Workspace, session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> Workspace:
    try:
        with chat.changing(session.id):
            chat.workspaces.set(session, body)
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc
    return chat.workspaces.get(chat.store.get_session(session.id))


@router.delete("/sessions/{session_id}/workspace", status_code=204)
async def clear_workspace(session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> None:
    try:
        with chat.changing(session.id):
            chat.workspaces.set(session, None)
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/sessions/{session_id}/draft")
async def read_draft(session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> DraftView | None:
    try:
        with chat.changing(session.id):
            return await chat.workspaces.view(session)
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc
    except DraftError as exc:
        raise HTTPException(409, f"Không đọc được bản nháp: {exc}") from exc


@router.get("/sessions/{session_id}/draft/file")
async def read_draft_file(path: str, session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> FileSides:
    try:
        return await chat.workspaces.file(session, path)
    except (WorkspaceError, DraftError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/sessions/{session_id}/draft/file")
async def save_draft_file(body: DraftFile, session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> FileSides:
    try:
        with chat.changing(session.id):
            return await chat.workspaces.save_file(session, body.path, body.text, body.hash)
    except (WorkspaceError, DraftError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/sessions/{session_id}/draft/apply")
async def apply_draft(body: ApplyRequest | None = None, session: Session = Depends(idle),
                      chat: ChatHub = Depends(hub)) -> dict[str, list[str]]:
    """``conflicts`` lists files both sides changed; nothing was applied, and the page asks again with ``choices``."""
    try:
        with chat.changing(session.id):
            files, joined = await chat.workspaces.apply(chat.store.get_session(session.id), body.choices if body else None, body.only if body else None)
            return {"files": files, "joined": joined, "conflicts": []}
    except ConflictError as exc:
        return {"files": [], "conflicts": exc.files}
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/sessions/{session_id}/draft/drop", status_code=204)
async def drop_from_draft(body: DropRequest, session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> None:
    try:
        with chat.changing(session.id):
            await chat.workspaces.drop(chat.store.get_session(session.id), body.files)
    except (WorkspaceError, DraftError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/sessions/{session_id}/draft", status_code=204)
async def discard_draft(session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> None:
    try:
        with chat.changing(session.id):
            await chat.workspaces.discard(chat.store.get_session(session.id))
    except (WorkspaceError, DraftError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/sessions/{session_id}/messages", status_code=202)
async def send(body: SendRequest, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Message:
    if body.squad and body.squad not in squads():
        raise HTTPException(422, "Không có đội này.")
    if not body.text.strip() and not body.files:
        raise HTTPException(422, "Tin nhắn trống.")
    try:
        return chat.send(session.id, body.text.strip(), list(dict.fromkeys(body.targets)), body.models,
                         body.skill, list(dict.fromkeys(body.files)), body.squad, body.plan, body.web, body.backup, body.saving, body.auto, body.browser, body.through,
                         body.team, body.divide)
    except AttachmentError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, "Đang chờ câu trả lời trước.") from exc


@router.get("/sessions/{session_id}/project-files")
async def project_files(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> list[str]:
    """Names to choose from after typing @."""
    workspace = chat.workspaces.get(session)
    if workspace is None:
        return []
    try:
        chat.workspaces.require_grant(workspace.path)
    except WorkspaceError as exc:
        raise HTTPException(409, str(exc)) from exc
    return await asyncio.to_thread(project.list_files, Path(workspace.path))


@router.post("/sessions/{session_id}/messages/{message_id}/rewind")
async def rewind(message_id: int, session: Session = Depends(idle), chat: ChatHub = Depends(hub)) -> RewindView:
    try:
        with chat.changing(session.id):
            message, note = await chat.rewind(session.id, message_id)
    except (WorkspaceError, DraftError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return RewindView(text=message.text, files=message.files, note=note)


@router.post("/sessions/{session_id}/cancel", status_code=204)
async def cancel(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> None:
    await chat.cancel(session.id)


@router.get("/search")
async def search(q: str, chat: ChatHub = Depends(hub)) -> list[Found]:
    return [Found(id=s.id, title=s.title, text=text) for s, text in await asyncio.to_thread(chat.store.search, q[:200])]


def planned(request: Request) -> Schedules:
    return request.app.state.schedules


@router.get("/schedules")
async def list_schedules(schedules: Schedules = Depends(planned)) -> list[Schedule]:
    return schedules.list()


@router.post("/sessions/{session_id}/schedules", status_code=201)
async def add_schedule(body: Plan, session: Session = Depends(known), schedules: Schedules = Depends(planned)) -> list[Schedule]:
    if body.squad and body.squad not in squads():
        raise HTTPException(422, "Không có đội này.")
    if len(schedules.list()) >= LIMIT:
        raise HTTPException(409, f"Đã có {LIMIT} lịch. Hãy xóa bớt.")
    schedules.add(session.id, body)
    return schedules.list()


@router.patch("/schedules/{schedule_id}")
async def switch_schedule(schedule_id: int, body: SwitchRequest, schedules: Schedules = Depends(planned)) -> list[Schedule]:
    if not schedules.enable(schedule_id, body.enabled):
        raise HTTPException(404, "Không tìm thấy lịch.")
    return schedules.list()


@router.delete("/schedules/{schedule_id}")
async def delete_schedule(schedule_id: int, schedules: Schedules = Depends(planned)) -> list[Schedule]:
    schedules.delete(schedule_id)
    return schedules.list()


@router.get("/usage")
async def usage(chat: ChatHub = Depends(hub)) -> list[Usage]:
    return chat.runs.usage()


@router.get("/memories")
async def memories(chat: ChatHub = Depends(hub)) -> list[Memory]:
    return chat.store.list_memories()


@router.post("/memories", status_code=201)
async def add_memory(body: MemoryRequest, chat: ChatHub = Depends(hub)) -> list[Memory]:
    chat.store.add_memory(body.text, "user")
    return chat.store.list_memories()


@router.patch("/memories/{memory_id}")
async def change_memory(memory_id: int, body: MemoryPatch, chat: ChatHub = Depends(hub)) -> list[Memory]:
    if chat.store.get_memory(memory_id) is None:
        raise HTTPException(404, "Mục nhớ này không còn nữa.")
    if body.text is not None and chat.store.update_memory(memory_id, body.text, "user") is None:
        raise HTTPException(422, "Nội dung trống.")
    if body.pinned is not None:
        try:
            chat.store.pin_memory(memory_id, body.pinned)
        except PinLimitError as exc:
            raise HTTPException(409, str(exc)) from exc
    return chat.store.list_memories()


@router.delete("/memories/{memory_id}", status_code=204)
async def delete_memory(memory_id: int, chat: ChatHub = Depends(hub)) -> None:
    chat.store.delete_memory(memory_id)


# -------------------------------------------------------------------- skills
def catalog(request: Request) -> SkillCatalog:
    return request.app.state.skills


def _save(chat: ChatHub, skills: list[Skill]) -> None:
    try:
        chat.store.save_skills(skills)
    except SkillLimitError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/skills")
async def skills(chat: ChatHub = Depends(hub)) -> list[Skill]:
    return chat.store.list_skills()


@router.get("/skills/sources")
async def skill_sources() -> dict:
    return {"sources": SOURCES, "packs": [{"id": p.id, "name": p.name, "about": p.about, "ids": [f"{repo}:{path}" for (repo, _), paths in p.skills for path in paths]} for p in PACKS]}


@router.post("/skills/browse")
async def browse_skills(body: BrowseRequest, found: SkillCatalog = Depends(catalog)) -> list[Skill]:
    try:
        return await asyncio.to_thread(found.browse, body.repo)
    except SkillError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/skills/install", status_code=201)
async def install_skills(body: InstallRequest, chat: ChatHub = Depends(hub),
                         found: SkillCatalog = Depends(catalog)) -> list[Skill]:
    try:
        chosen = await asyncio.to_thread(found.pick, body.repo, body.commit, body.paths)
    except SkillError as exc:
        raise HTTPException(502, str(exc)) from exc
    _save(chat, chosen)
    return chat.store.list_skills()


@router.post("/skills/starter", status_code=201)
async def install_starter(body: PackRequest, chat: ChatHub = Depends(hub), found: SkillCatalog = Depends(catalog)) -> StarterResult:
    """Install the chosen packs. One unreachable repository does not stop the others."""
    wanted: dict[tuple[str, str], list[str]] = {}  # one download for each repository
    for pack in PACKS:
        if pack.id in body.packs:
            for source, paths in pack.skills:
                wanted.setdefault(source, []).extend(paths)
    if not wanted:
        raise HTTPException(422, "Không có gói này.")
    results = await asyncio.gather(
        *(asyncio.to_thread(found.pick, repo, commit, paths) for (repo, commit), paths in wanted.items()),
        return_exceptions=True)
    problems = []
    for result in results:
        if isinstance(result, SkillError):
            problems.append(str(result))
        elif isinstance(result, BaseException):
            raise result
        else:
            _save(chat, result)
    return StarterResult(skills=chat.store.list_skills(), problems=problems)


@router.patch("/skills")
async def change_skill(body: SkillPatch, chat: ChatHub = Depends(hub)) -> list[Skill]:
    if not chat.store.enable_skill(body.id, body.enabled):
        raise HTTPException(404, "Skill này không còn nữa.")
    return chat.store.list_skills()


@router.delete("/skills", status_code=204)
async def delete_skill(id: str, chat: ChatHub = Depends(hub)) -> None:
    chat.store.delete_skill(id)
