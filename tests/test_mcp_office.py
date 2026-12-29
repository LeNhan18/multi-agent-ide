import asyncio
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from backend.app.api.mcp import router, provider_call


class OfficeMcpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"MCP_BRIDGE_TOKEN": "b" * 40, "MCP_WORD_WORKSPACE": self.tmp.name})
        self.env.start()
        self.app = FastAPI()
        self.app.include_router(router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test")
        self.headers = {"Authorization": "Bearer " + "b" * 40, "MCP-Protocol-Version": "2025-06-18"}

    async def asyncTearDown(self):
        await self.client.aclose()
        self.env.stop()
        self.tmp.cleanup()

    async def rpc(self, method, params=None, service="word", headers=None):
        return await self.client.post("/mcp/" + service, headers=headers if headers is not None else self.headers,
                                      json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

    async def test_auth_origin_and_schema(self):
        self.assertEqual((await self.rpc("tools/list", headers={})).status_code, 401)
        self.assertEqual((await self.rpc("tools/list", headers={**self.headers, "Origin": "https://evil.test"})).status_code, 403)
        self.assertEqual((await self.rpc("initialize")).json()["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len((await self.rpc("tools/list")).json()["result"]["tools"]), 5)
        res = await self.rpc("tools/call", {"name": "word_read", "arguments": {"path": 123}})
        self.assertEqual(res.json()["error"]["code"], -32602)
        res = await self.rpc("tools/call", {"name": "word_write", "arguments": {"path": "t.docx", "text": "x"}})
        self.assertIn("confirmation", res.json()["error"]["message"])
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    async def test_invalid_header_and_json_do_not_raise_server_errors(self):
        response = await self.client.post(
            "/mcp/word", headers=[(b"authorization", b"Bearer \xff")], content=b"{}",
        )
        self.assertEqual(response.status_code, 401)
        invalid_json = b'{"jsonrpc":"2.0","id":NaN,"method":"initialize"}'
        response = await self.client.post("/mcp/word", headers=self.headers, content=invalid_json)
        self.assertEqual(response.status_code, 400)
        response = await self.client.post(
            "/mcp/word", headers=self.headers,
            json={"jsonrpc": "2.0", "id": [], "method": "initialize"},
        )
        self.assertEqual(response.json()["error"]["code"], -32600)
        self.assertIsNone(response.json()["id"])

    async def test_corrupt_docx_returns_tool_error(self):
        malformed = Path(self.tmp.name) / "invalid.docx"
        with zipfile.ZipFile(malformed, "w") as archive:
            archive.writestr("unrelated.txt", "Not a Word document")
        response = await self.rpc(
            "tools/call", {"name": "word_read", "arguments": {"path": malformed.name}},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["result"]["isError"])

    async def call(self, tool, args, service="word"):
        response = await self.rpc("tools/call", {"name": tool, "arguments": args, "_meta": {"ai-office/confirmed": True}}, service)
        return response.json()["result"]

    async def test_roundtrips_leave_the_originals_alone(self):
        text = "# Báo cáo\n\nNội dung **kiểm chứng**"
        self.assertFalse((await self.call("word_write", {"path": "a.docx", "text": text}))["isError"])
        self.assertFalse((Path(self.tmp.name) / "a.docx").exists())
        self.assertIn("Nội dung kiểm chứng", (await self.call("word_read", {"path": ".agent-drafts/a.docx"}))["content"][0]["text"])
        self.assertTrue((await self.call("word_read", {"path": "../outside.docx"}))["isError"])
        (Path(self.tmp.name) / "a.docx").write_bytes((Path(self.tmp.name) / ".agent-drafts/a.docx").read_bytes())
        (Path(self.tmp.name) / ".agent-drafts/a.docx").unlink()
        before = (Path(self.tmp.name) / "a.docx").read_bytes()
        self.assertFalse((await self.call("word_edit", {"path": "a.docx", "find": "kiểm chứng", "replace": "mới"}))["isError"])
        self.assertEqual((Path(self.tmp.name) / "a.docx").read_bytes(), before)
        self.assertIn("mới", (await self.call("word_read", {"path": ".agent-drafts/a.docx"}))["content"][0]["text"])
        rows = {"path": "b.xlsx", "rows": [["Tên", "Giá"], ["Trà", 20000]], "cells": {"D1": "=SUM(B2:B2)"}}
        self.assertFalse((await self.call("excel_write", rows, "excel"))["isError"])
        self.assertIn("B=20000", (await self.call("excel_read", {"path": ".agent-drafts/b.xlsx"}, "excel"))["content"][0]["text"])

    async def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as other:
            (Path(self.tmp.name) / ".agent-drafts").symlink_to(other, target_is_directory=True)
            res = await self.rpc("tools/call", {"name": "word_write", "arguments": {"path": "t.docx", "text": "x"}, "_meta": {"ai-office/confirmed": True}})
            self.assertTrue(res.json()["result"]["isError"])
            self.assertEqual(list(Path(other).iterdir()), [])

    async def test_provider_requests_are_bounded_and_draft_only(self):
        calls = []
        def respond(request):
            calls.append(request)
            return httpx.Response(200, json={"id": "example", "isDraft": True})
        original = httpx.AsyncClient
        with patch.dict(os.environ, {"NOTION_API_KEY": "notion-secret", "OUTLOOK_ACCESS_TOKEN": "graph-secret"}), patch("backend.app.api.mcp.httpx.AsyncClient", side_effect=lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs)), patch("backend.app.tools.notion.httpx.AsyncClient", side_effect=lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs)):
            await provider_call("outlook", "outlook_create_draft", {"subject": "Test", "text": "Draft", "to": "person@example.com"})
            self.assertEqual(str(calls[-1].url), "https://graph.microsoft.com/v1.0/me/messages")
            self.assertEqual(calls[-1].method, "POST")
            self.assertEqual(json.loads(calls[-1].content)["body"]["contentType"], "Text")
            await provider_call("notion", "notion_search", {"query": "Roadmap"})
            self.assertEqual(json.loads(calls[-1].content)["page_size"], 20)
            self.assertEqual(calls[-1].headers["Notion-Version"], "2025-09-03")
            with self.assertRaises(ValueError):
                await provider_call("notion", "notion_read", {"page": "../escape"})
            self.assertEqual(len(calls), 2)
            await provider_call("notion", "notion_append", {"page": "https://www.notion.so/Trang-" + "a" * 32 + "?v=1", "text": "# Mục\n- việc"})
            self.assertEqual(calls[-1].method, "PATCH")
            self.assertEqual([b["type"] for b in json.loads(calls[-1].content)["children"]], ["heading_1", "bulleted_list_item"])


if __name__ == "__main__":
    unittest.main()
