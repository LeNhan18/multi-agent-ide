"""MCP stdio server giving interactive CLIs the shared memory and chat history.

Run with ``python -m backend.app.chat.mcp_server``. Newline-delimited JSON-RPC, no extra dependency.
"""
from __future__ import annotations

import json
import sys
from typing import Any

from backend.app.chat.store import ChatStore

TOOLS = [
    {"name": "memory_search",
     "description": "Search the long-term memory shared by Claude, GPT and Gemini. Empty query lists the newest entries.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}},
    {"name": "memory_save",
     "description": "Save one lasting fact, preference or decision to the shared memory. Never save secrets.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "chat_history",
     "description": "Read a shared chat session: its summary and newest messages. Without session_id, the latest session.",
     "inputSchema": {"type": "object", "properties": {"session_id": {"type": "string"}}}},
]


def call_tool(store: ChatStore, name: str, args: dict[str, Any], source: str) -> str:
    if name == "memory_search":
        query = str(args.get("query") or "").strip()
        found = store.search_memories(query) if query else store.list_memories()[:20]
        return "\n".join(f"- {m.text}" for m in found) or "No matching memory."
    if name == "memory_save":
        return "Saved." if store.add_memory(str(args.get("text") or ""), source) else "Nothing saved: blank or already stored."
    if name == "chat_history":
        wanted = str(args.get("session_id") or "")
        session = store.get_session(wanted) if wanted else next(iter(store.list_sessions()), None)
        if session is None:
            raise ValueError("Session not found. Call chat_history without session_id for the latest one.")
        messages = [m for m in store.messages(session.id) if not m.error][-30:]
        body = "\n".join(f"[{m.author}] {m.text}" for m in messages)
        return f"{session.title} ({session.id})\nSummary: {session.summary or '-'}\n{body}"
    raise ValueError(f"Unknown tool {name}. Available: {', '.join(t['name'] for t in TOOLS)}")


class Server:
    def __init__(self, store: ChatStore) -> None:
        self.store, self.client = store, "mcp"

    def handle(self, request: dict[str, Any]) -> dict[str, Any] | None:
        if "id" not in request:
            return None  # notification
        method, params = request.get("method"), request.get("params") or {}
        reply: dict[str, Any] = {"jsonrpc": "2.0", "id": request["id"]}
        if method == "initialize":
            self.client = str((params.get("clientInfo") or {}).get("name") or "mcp")[:40]
            return reply | {"result": {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                                       "capabilities": {"tools": {}},
                                       "serverInfo": {"name": "shared-memory", "version": "1.0.0"}}}
        if method == "ping":
            return reply | {"result": {}}
        if method == "tools/list":
            return reply | {"result": {"tools": TOOLS}}
        if method == "tools/call":
            try:
                text, failed = call_tool(self.store, params.get("name", ""), params.get("arguments") or {}, self.client), False
            except Exception as exc:  # the model reads the error and corrects its call
                text, failed = str(exc), True
            return reply | {"result": {"content": [{"type": "text", "text": text}], "isError": failed}}
        return reply | {"error": {"code": -32601, "message": f"Method not found: {method}"}}


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    server = Server(ChatStore())
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            response = server.handle(json.loads(line))
        except (ValueError, AttributeError):
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
