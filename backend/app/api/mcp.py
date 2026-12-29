"""Small stateless Streamable HTTP MCP bridge for owner-configured office tools.

Provider credentials stay in the backend process. The Office tools work on one folder and change
copies only. They edit the files themselves and never drive the Office programs.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import shutil
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from backend.app.chat.store import default_db_path
from backend.app.tools.connectors import TOOLS, Keys, Place, Tool, ToolError, call
from backend.app.tools.notion import NotionError

router = APIRouter(prefix="/mcp", tags=["MCP Office"])
PROTOCOL = "2025-06-18"


DRAFTS = ".agent-drafts"
OUTLOOK = [Tool("outlook_list", "outlook", "Đọc thông tin cơ bản của 20 email mới nhất; không đọc toàn bộ nội dung.", "", {}, lambda: ""),
           Tool("outlook_create_draft", "outlook", "Tạo email nháp; không gửi email.", "",
                {"subject": ("string", "Tiêu đề"), "text": ("string", "Nội dung"), "to": ("string", "Một địa chỉ email (có thể để trống)")},
                lambda: "", ("to",), "outside")]
SERVICES = {name: [t for t in TOOLS.values() if t.service == name or (t.service == "office" and name != "notion")]
            for name in ("word", "excel", "powerpoint", "pdf", "data", "notion")} | {"outlook": OUTLOOK}


def listed(tool: Tool) -> dict:
    return {"name": tool.name, "description": tool.about, "inputSchema": tool.schema,
            "annotations": {"readOnlyHint": tool.effect == "read", "destructiveHint": False}}


def workspace() -> Path:
    configured = os.environ.get("MCP_WORD_WORKSPACE")
    if not configured:
        raise ValueError("Chưa cấu hình thư mục tài liệu")
    root = Path(configured).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Thư mục tài liệu không hợp lệ")
    return root


async def file_call(tool: Tool, args: dict) -> str:
    """Files are read from the folder; every change lands in a copy under .agent-drafts."""
    root = workspace()
    drafts = root / DRAFTS
    if drafts.is_symlink():
        raise ValueError("Thư mục draft không được là symlink")
    if tool.name == "table_export":
        raise ToolError("Công cụ này chỉ dùng trong Chat chung.")
    if tool.effect == "read" and "path" not in args:
        return await call(tool.name, args, Place(root))
    path = str(args["path"]).replace("\\", "/")
    inner = path.removeprefix(DRAFTS + "/")
    if tool.effect == "read":
        return await call(tool.name, {**args, "path": inner}, Place(drafts if inner != path else root))
    target = Place(drafts, write=True).path(inner, write=True)
    if inner == path and not target.exists() and (root / inner).exists():
        original = Place(root).path(inner)
        target.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copyfile, original, target)
    done = await call(tool.name, {**args, "path": inner}, Place(drafts, write=True))
    return f"{done} Bản nháp: {DRAFTS}/{inner}"


async def provider_call(service: str, name: str, args: dict) -> object:
    if service != "outlook":
        tool = TOOLS[name]
        return await call(name, args, Place(), Keys(default_db_path().parent / "keys").get("notion")) if service == "notion" else await file_call(tool, args)
    token = os.environ.get("OUTLOOK_ACCESS_TOKEN", "").strip()
    if not token:
        raise ValueError("Chưa cấu hình tài khoản nhà cung cấp")
    headers = {"Authorization": "Bearer " + token}
    payload = None
    method = "GET"
    url = "https://graph.microsoft.com/v1.0/me/messages"
    if name == "outlook_list":
        url += "?$top=20&$select=id,subject,from,receivedDateTime,isRead&$orderby=receivedDateTime%20desc"
    else:
        recipient = args.get("to", "").strip()
        if recipient and not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", recipient):
            raise ValueError("Địa chỉ email không hợp lệ")
        method = "POST"
        payload = {"subject": args["subject"], "body": {"contentType": "Text", "content": args["text"]},
                   "toRecipients": [{"emailAddress": {"address": recipient}}] if recipient else []}
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        async with client.stream(method, url, headers=headers, json=payload) as response:
            if response.status_code >= 300:
                raise ValueError("Nhà cung cấp trả HTTP " + str(response.status_code) + "; kiểm tra quyền hoặc token")
            data = bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > 400000:
                    raise ValueError("Kết quả quá lớn; thu hẹp truy vấn")
            # Credential values must never be relayed, even if reflected upstream.
            return json.loads(bytes(data).decode().replace(token, "[REDACTED]"))


def reject_json_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


@router.post("/{service}")
async def mcp(service: str, request: Request) -> Response:
    if service not in SERVICES:
        raise HTTPException(404)
    expected = os.environ.get("MCP_BRIDGE_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(503, "MCP bridge chưa được cấu hình")
    authorization = request.headers.get("authorization", "")
    if not secrets.compare_digest(authorization.encode("utf-8"), ("Bearer " + expected).encode("utf-8")):
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    origin = request.headers.get("origin")
    allowed = os.environ.get("MCP_ALLOWED_ORIGINS", "").split(",")
    if origin and origin not in allowed:
        raise HTTPException(403)
    data = bytearray()
    async for part in request.stream():
        data.extend(part)
        if len(data) > 200_000:
            raise HTTPException(413)
    try:
        body = json.loads(data, parse_constant=reject_json_constant)
    except (ValueError, RecursionError):
        raise HTTPException(400, "JSON không hợp lệ")
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0":
        raise HTTPException(400)
    request_id, method = body.get("id"), body.get("method")
    def result(value: dict) -> JSONResponse:
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": value}, headers={"Cache-Control": "no-store"})
    def error(code: int, message: str) -> JSONResponse:
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}, headers={"Cache-Control": "no-store"})
    if method == "notifications/initialized" and request_id is None:
        return Response(status_code=202)
    if type(request_id) not in (int, str):
        request_id = None
        return error(-32600, "Request id must be a string or integer")
    if isinstance(request_id, str):
        try:
            request_id.encode("utf-8")
        except UnicodeEncodeError:
            request_id = None
            return error(-32600, "Request id is not valid Unicode")
    if method == "initialize":
        return result({"protocolVersion": PROTOCOL, "capabilities": {"tools": {}}, "serverInfo": {"name": "ai-office-" + service, "version": "1.0.0"}})
    if request.headers.get("mcp-protocol-version") not in (PROTOCOL, "2025-11-25"):
        return error(-32600, "Unsupported protocol version")
    if method == "tools/list":
        return result({"tools": [listed(t) for t in SERVICES[service]]})
    if method != "tools/call":
        return error(-32601, "Method not supported")
    params = body.get("params")
    if not isinstance(params, dict):
        return error(-32602, "Invalid parameters")
    spec = next((t for t in SERVICES[service] if t.name == params.get("name")), None)
    if not spec:
        return error(-32602, "Tool or arguments invalid")
    try:
        args = spec.check(params.get("arguments", {}))
    except ToolError as exc:
        return error(-32602, "Arguments do not match schema. " + str(exc))
    if spec.effect != "read" and (not isinstance(params.get("_meta"), dict) or params["_meta"].get("ai-office/confirmed") is not True):
        return error(-32602, "Explicit confirmation required")
    try:
        output = await provider_call(service, spec.name, args)
        return result({"content": [{"type": "text", "text": output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)}], "isError": False})
    except (ToolError, NotionError) as exc:  # written for the user, without credentials
        return result({"content": [{"type": "text", "text": str(exc)}], "isError": True})
    except (ValueError, OSError, httpx.HTTPError):
        # Do not expose provider bodies, filesystem paths or credential values.
        return result({"content": [{"type": "text", "text": "Công cụ thất bại. Kiểm tra token/quyền, tham số, workspace và giới hạn dữ liệu; không tự thử lại thao tác ghi."}], "isError": True})
