"""REST API and page for the shared chat. Local use only."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.app.chat.cli import COMMANDS, PROVIDERS, Provider, executable
from backend.app.chat.hub import ChatHub
from backend.app.chat.store import Memory, Message, PinLimitError, Session

PAGE = Path(__file__).resolve().parents[3] / "frontend" / "public" / "shared-chat" / "index.html"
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


class SendRequest(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)
    targets: list[Provider] = Field(min_length=1, max_length=3)
    models: dict[Provider, str] = Field(default_factory=dict)


class MemoryRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class MemoryPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=1000)
    pinned: bool | None = None


class SessionView(BaseModel):
    session: Session
    messages: list[Message]
    waiting: list[Provider]


def hub(request: Request) -> ChatHub:
    return request.app.state.chat


def known(session_id: str, chat: ChatHub = Depends(hub)) -> Session:
    session = chat.store.get_session(session_id)
    if session is None:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.")
    return session


@page_router.get("/chat", include_in_schema=False)
async def page() -> FileResponse:
    return FileResponse(PAGE, headers={"Cache-Control": "no-cache", "X-Frame-Options": "DENY"})


@router.get("/providers")
async def providers() -> list[dict]:
    return [{"id": p, "command": COMMANDS[p], "installed": executable(p) is not None} for p in PROVIDERS]


@router.get("/sessions")
async def sessions(chat: ChatHub = Depends(hub)) -> list[Session]:
    return chat.store.list_sessions()


@router.post("/sessions", status_code=201)
async def create_session(chat: ChatHub = Depends(hub)) -> Session:
    return chat.store.create_session()


@router.get("/sessions/{session_id}")
async def read_session(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> SessionView:
    # Read `waiting` first: a reply landing in between is then shown early, never missed.
    waiting = chat.waiting(session.id)
    return SessionView(session=session, messages=chat.store.messages(session.id), waiting=waiting)


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> None:
    await chat.cancel(session.id)
    await chat.wait(session.id)
    chat.store.delete_session(session.id)


@router.post("/sessions/{session_id}/messages", status_code=202)
async def send(body: SendRequest, session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> Message:
    if not body.text.strip():
        raise HTTPException(422, "Tin nhắn trống.")
    try:
        return chat.send(session.id, body.text.strip(), list(dict.fromkeys(body.targets)), body.models)
    except RuntimeError as exc:
        raise HTTPException(409, "Đang chờ câu trả lời trước.") from exc


@router.post("/sessions/{session_id}/cancel", status_code=204)
async def cancel(session: Session = Depends(known), chat: ChatHub = Depends(hub)) -> None:
    await chat.cancel(session.id)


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
