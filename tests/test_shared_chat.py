import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.chat import hub as hub_module
from backend.app.chat.cli import CLIError, CLIRunner, build_args, encode_prompt, parse_output, read_activity
from backend.app.chat.files import AttachmentError, Attachments
from backend.app.chat.hub import ChatHub, build_prompt, split_memories
from backend.app.chat.mcp_server import call_tool
from backend.app.chat.runs import squads
from backend.app.chat.store import MAX_PINNED, ChatStore, PinLimitError
from backend.app.graphs.office import build_office_graph
from backend.app.chat.workspace import Workspace, WorkspaceError, check_folder, find_projects, ConflictError
from backend.app.tools.isolation import DraftError

HEADERS = {"X-AI-Office": "1"}

# Speaks each CLI's real output format; behaviour is chosen by words in the newest user message.
FAKE = '''#!{python}
import json, os, sys, time
name = os.path.basename(sys.argv[0])
flag = os.path.join({log!r}, name + ".signed")
if sys.argv[1:] in (["auth", "login"], ["login"]): open(flag, "w").close(); sys.exit()
if sys.argv[-1] == "logout": os.remove(flag); sys.exit()
if sys.argv[-1] in ("--json", "status", "--status") and sys.argv[1] != "exec":
    ok = os.path.exists(flag) and "ANTHROPIC_API_KEY" not in os.environ
    if name == "claude": print(json.dumps({{"loggedIn": ok, "email": "le@example.com" if ok else None}}))
    sys.exit(0 if ok else 1)
if sys.argv[1:] == ["debug", "models"]:
    print(json.dumps({{"models": [{{"slug": "gpt-b", "display_name": "GPT-B", "visibility": "list", "priority": 2}},
        {{"slug": "gpt-a", "display_name": "GPT-A", "visibility": "list", "priority": 1}}, {{"slug": "ẩn", "visibility": "hide"}}]}})); sys.exit()
if sys.argv[1:] == ["models"]: print("Available models:\\n* gemini-3.5-flash   Gemini 3.5 Flash\\n  Claude Opus 4.6 (Thinking)"); sys.exit()
raw = sys.stdin.buffer.read().decode("utf-8")
prompt = json.loads(raw)["message"]["content"] if name == "agy" else raw
with open(os.path.join({log!r}, name + ".jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({{"args": sys.argv[1:], "prompt": prompt, "cwd": os.getcwd(),
                        "keys": [k for k in os.environ if k.endswith("API_KEY")]}}) + "\\n")
# Each CLI can go on with a conversation it had, and remembers what was said in it
after = lambda flag: next((b for a, b in zip(sys.argv, sys.argv[1:]) if a == flag), "")
talk = after("--session-id") or ("" if name == "claude" or "--ephemeral" in sys.argv else os.urandom(8).hex())
going = after("--resume") or after("resume") or after("--conversation")
if going:
    told = os.path.join({log!r}, "talk-" + going)
    if not os.path.exists(told): print("No conversation found", file=sys.stderr); sys.exit(1)
    prompt, talk = open(told, encoding="utf-8").read() + prompt, going
if talk: open(os.path.join({log!r}, "talk-" + talk), "w", encoding="utf-8").write(prompt)
ask = prompt.rsplit("# NEWEST USER MESSAGE", 1)[-1].rsplit("# INPUT", 1)[-1]
if name == "agy" and "SHELL" in ask and ("LUÔN" in ask or "NOTE FROM THE APP" not in ask):
    print(json.dumps({{"event": "result", "result": {{"status": "SUCCESS", "response": ""}}}}))
    print('jetski: no output produced \u2014 a tool required the "command" permission that headless mode cannot prompt for, so it was auto-denied. Add an allow-rule under permissions.allow in settings.json (e.g. command(<target>)). Alternatively, re-run with --dangerously-skip-permissions to auto-approve all tools.', file=sys.stderr); sys.exit()
if "SLOW" in ask: time.sleep(30)
if "QUOTA" in ask and name == "claude": print(json.dumps({{"type": "result", "is_error": True, "result": "You've hit your usage limit"}})); sys.exit(1)
if "EDIT" in ask and (name == "agy" or "acceptEdits" in sys.argv or "workspace-write" in sys.argv):
    with open("a.txt", "a") as f: f.write("sửa bởi " + name + "\\n")
fail = "LOGOUT" in ask and name == "codex"
if prompt.startswith("Decide what"):
    print(json.dumps({{"type": "result", "result": 'Đây: {{"task": "viết quảng cáo", "skills": [2, 99]}}'}})); sys.exit()
text = "SUMMARY" if prompt.startswith("Summarize") else "xin chào từ " + name
if "ECHO" in ask: text = ask.split("ECHO ", 1)[1].strip()
if "TOOL" in ask and "# RESULTS (data" not in prompt: text = open(os.path.join({log!r}, "tool.txt"), encoding="utf-8").read()
if "RUN" in ask and "# RESULTS (data" not in prompt: text += "\\n<run>cat a.txt</run><run>rm -rf x</run>"
if "NHỚ" in ask and name == "claude": text += "\\n<memory>Người dùng thích Python</memory>"
if "matching this schema" in prompt: text = '```json\\n{{"title": "từ ' + name + '"}}\\n```'
if "Output only this JSON" in ask:
    text = json.dumps({{"question": "Màu gì?" if "HỎI" in ask else "", "scope": "phạm vi", "criteria": ["đủ ý"], "specialist": "tìm", "producer": "làm", "reviewer": "soát"}})
elif "End with exactly one line" in ask:
    text = "nhận xét <verdict>" + ("reject" if "MÃI" in ask or ("LẦN1" in ask and "bản 2" not in ask) else "approve") + "</verdict>"
elif "FINDINGS FROM" in ask: text = "bản " + ("2" if "SENT IT BACK" in ask else "1")
elif "APPROVED DELIVERABLE" in ask:
    text = "bàn giao"
    if "HỎNG" in ask and not os.path.exists(flag + "x"): open(flag + "x", "w").close(); print(json.dumps({{"type": "result", "is_error": True, "result": "hết lượt"}})); sys.exit(1)
if "LIVE" in ask and name == "claude":
    for part in ({{"type": "message_start"}}, *({{"type": "content_block_delta", "delta": {{"type": "text_delta", "text": t}}}} for t in ("Đang ", "viết <tool na"))):
        print(json.dumps({{"type": "stream_event", "event": part}}), flush=True)
    time.sleep(1.5)
if name == "claude":
    print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "name": "Read", "input": {{"file_path": "a.txt"}}}}]}}}}), flush=True)
    print(json.dumps({{"type": "result", "usage": {{"input_tokens": 7, "output_tokens": 3}}, "is_error": False, "result": text}}))
elif name == "codex":
    print(json.dumps({{"type": "thread.started", "thread_id": talk}}))
    if fail: print("Error: Not logged in.", file=sys.stderr); sys.exit(1)
    print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": text}}}}))
else:
    print(json.dumps({{"event": "init", "conversation_id": talk}}))
    print(json.dumps({{"event": "result", "result": {{"status": "SUCCESS", "response": text}}}}))
'''


@pytest.fixture
def clis(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("fake CLIs are POSIX scripts")
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("claude", "codex", "agy"):
        file = folder / name
        file.write_text(FAKE.format(python=sys.executable, log=str(tmp_path)), encoding="utf-8")
        file.chmod(0o755)
        monkeypatch.setenv(f"AI_OFFICE_{name.upper()}_BIN", str(file))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-reach-the-cli")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-reach-the-cli")

    def calls(name):
        file = tmp_path / f"{name}.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []
    return calls


@pytest.fixture
def chat(tmp_path):
    return ChatHub(ChatStore(tmp_path / "hub.db"), CLIRunner(tmp_path / "work", timeout_s=20))


async def ask(chat, session, text, *targets):
    chat.send(session.id, text, list(targets), {})
    await chat.wait(session.id)
    return chat.store.messages(session.id)


async def test_switching_provider_keeps_the_conversation(chat, clis):
    session = chat.store.create_session()
    await ask(chat, session, "Tên dự án là Sao Mai", "claude")
    messages = await ask(chat, session, "Dự án tên gì?", "gpt")
    assert [(m.author, m.text) for m in messages][-1] == ("gpt", "xin chào từ codex")
    prompt = clis("codex")[0]["prompt"]
    assert "Tên dự án là Sao Mai" in prompt and '"from": "Claude", "text": "xin chào từ claude"' in prompt
    assert prompt.endswith("# NEWEST USER MESSAGE\nDự án tên gì?")
    assert chat.store.get_session(session.id).title == "Tên dự án là Sao Mai"


async def test_memory_crosses_providers_and_sessions(chat, clis):
    first = chat.store.create_session()
    messages = await ask(chat, first, "NHỚ giúp tôi", "claude")
    assert messages[-1].text == "xin chào từ claude"
    second = chat.store.create_session()
    await ask(chat, second, "Chào", "gemini")
    assert "] Người dùng thích Python" in clis("agy")[0]["prompt"]


async def test_ask_all_gives_the_same_history_to_each(chat, clis):
    session = chat.store.create_session()
    messages = await ask(chat, session, "Chào cả ba", "claude", "gpt", "gemini")
    assert {m.author for m in messages[1:]} == {"claude", "gpt", "gemini"}
    assert all("xin chào từ" not in clis(n)[0]["prompt"] for n in ("claude", "codex", "agy"))
    assert chat.waiting(session.id) == []


async def test_plan_login_is_used_and_prompt_stays_off_the_command_line(chat, clis):
    session = chat.store.create_session()
    await ask(chat, session, "bí mật & calc", "claude", "gpt", "gemini")
    for name in ("claude", "codex", "agy"):
        call = clis(name)[0]
        assert call["keys"] == [] and "bí mật" not in " ".join(call["args"])
        assert call["cwd"] == str(chat.runner.workdir.resolve())


async def test_failed_reply_is_shown_but_not_sent_on(chat, clis):
    session = chat.store.create_session()
    messages = await ask(chat, session, "LOGOUT", "gpt", "claude")
    failed = next(m for m in messages if m.author == "gpt")
    assert failed.error and "Not logged in" in failed.text and "codex login" in failed.text
    await ask(chat, session, "tiếp", "claude")
    assert "Not logged in" not in clis("claude")[-1]["prompt"]


async def test_cancel_and_busy(chat, clis):
    session = chat.store.create_session()
    chat.send(session.id, "SLOW", ["claude"], {})
    with pytest.raises(RuntimeError):
        chat.send(session.id, "chen ngang", ["gpt"], {})
    while not clis("claude"):
        await asyncio.sleep(0.05)
    started = time.monotonic()
    await chat.cancel(session.id)
    await chat.wait(session.id)
    assert time.monotonic() - started < 5
    assert chat.store.messages(session.id)[-1].text == "Đã dừng."
    assert (await ask(chat, session, "lại", "claude"))[-1].text == "xin chào từ claude"


async def test_timeout(chat, clis):
    chat.runner.timeout_s = 1
    session = chat.store.create_session()
    reply = (await ask(chat, session, "SLOW", "claude"))[-1]
    assert reply.error and "Quá 1 giây" in reply.text


async def test_long_history_is_summarized_after_the_answer(chat, clis, monkeypatch):
    monkeypatch.setattr(hub_module, "HISTORY_CHARS", 2000)
    session = chat.store.create_session()
    for n in range(20):
        chat.store.add_message(session.id, "user", f"tin {n} " + "x" * 200)
    messages = await ask(chat, session, "Hỏi tiếp", "claude")
    assert "tin cũ nhất không được gửi" in messages[-2].note
    await chat.settle(session.id)
    answer, summary = clis("claude")  # the user waits for the answer only
    assert "tin 19 " in answer["prompt"] and "tin 0 " in summary["prompt"]
    await ask(chat, session, "Nữa", "claude")
    await chat.settle(session.id)
    prompt = clis("claude")[-1]["prompt"]
    assert "# SUMMARY OF EARLIER MESSAGES\nSUMMARY" in prompt and "tin 0 " not in prompt and len(clis("claude")) == 3


async def test_a_summary_of_taken_back_messages_is_dropped(chat, clis):
    session = chat.store.create_session()
    for n in range(20):
        chat.store.add_message(session.id, "user", f"tin {n} " + "x" * 2000)
    real = chat.runner.run

    def run(*args, **kwargs):
        chat.store.delete_from(session.id, 1)  # the user goes back while it is written
        return real(*args, **kwargs)
    chat.runner.run = run
    assert not await chat._summarize(session.id, "claude", None, 5000, "save")
    assert chat.store.get_session(session.id).summary == ""


def test_prompt_is_bounded_without_a_summary(chat, monkeypatch):
    monkeypatch.setattr(hub_module, "HISTORY_CHARS", 1000)
    session = chat.store.create_session()
    for n in range(20):
        chat.store.add_message(session.id, "user", f"tin {n} " + "x" * 200)
    prompt = build_prompt(chat.store, session, "gpt", chat.store.messages(session.id))
    assert len(prompt) < 4000 and "tin 19 " in prompt and "tin 18 " in prompt


def test_memory_search_ignores_diacritics_and_duplicates(chat):
    assert chat.store.add_memory("Sống ở Thành phố Hồ Chí Minh", "user")
    assert chat.store.add_memory("Sống ở  Thành phố Hồ Chí Minh", "gpt") is None
    chat.store.add_memory("Thích bóng rổ", "user")
    assert [m.text for m in chat.store.search_memories('thanh pho "')] == ["Sống ở Thành phố Hồ Chí Minh"]
    chat.store.delete_memory(chat.store.search_memories("bong")[0].id)
    assert chat.store.search_memories("bong") == []


def test_parsers_and_args():
    text, edits = split_memories("Chào\n<memory> a </memory><memory></memory><memory pin>b</memory>"
                                 '<memory_update id="3">c</memory_update><memory_delete id="#4"/>')
    assert text == "Chào"
    assert [(e.action, e.id, e.text, e.pin) for e in edits] == [
        ("add", 0, "a", False), ("add", 0, "b", True), ("update", 3, "c", False), ("delete", 4, "", False)]
    sample = "Mẫu:\n```xml\n<memory>8GB</memory>\n```\nvà `<memory_delete id=\"1\"/>`"
    assert split_memories(sample) == (sample, [])
    with pytest.raises(CLIError, match="hết hạn mức"):
        parse_output("claude", json.dumps({"type": "result", "is_error": True, "result": "hết hạn mức"}))
    with pytest.raises(CLIError, match="quota"):
        parse_output("gpt", json.dumps({"type": "turn.failed", "error": {"message": "quota"}}))
    with pytest.raises(CLIError, match="unknown model"):
        parse_output("gemini", json.dumps({"event": "result", "result": {"status": "ERROR", "error": "unknown model"}}))
    with pytest.raises(CLIError):
        build_args("claude", "claude", "x & calc")
    assert build_args("gpt", "codex", "gpt-5")[-3:] == ["--model", "gpt-5", "-"]
    assert encode_prompt("gemini", "a\nb").count(b"\n") == 1


def test_api_end_to_end(clis):
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        assert all(p["installed"] for p in client.get("/api/chat/providers").json())
        path = f"/api/chat/sessions/{client.post('/api/chat/sessions').json()['id']}"
        assert client.post(path + "/messages", json={"text": "Chào", "targets": ["claude", "gemini"]}).status_code == 202
        for _ in range(100):
            view = client.get(path).json()
            if not view["waiting"]:
                break
            time.sleep(0.05)
        assert [m["author"] for m in view["messages"]][0] == "user" and len(view["messages"]) == 3
        assert client.post(path + "/messages", json={"text": "x", "targets": []}).status_code == 422
        assert client.post("/api/chat/memories", json={"text": "Thích trà"}).json()[0]["text"] == "Thích trà"
        memory = client.get("/api/chat/memories").json()[0]["id"]
        changed = client.patch(f"/api/chat/memories/{memory}", json={"text": "Thích cà phê", "pinned": True}).json()[0]
        assert (changed["id"], changed["text"], changed["pinned"]) == (memory, "Thích cà phê", True)
        assert client.patch("/api/chat/memories/999", json={"pinned": True}).status_code == 404
        assert client.delete(path).status_code == 204 and client.get(path).status_code == 404
        page = client.get("/chat")
        assert "Chat chung" in page.text
        assert page.headers["content-security-policy"] == "frame-ancestors 'self' http://127.0.0.1:8080"


@pytest.mark.parametrize("base,headers", [
    ("http://127.0.0.1:8000", {}), ("http://evil.example:8000", HEADERS)])
def test_api_rejects_other_sites(base, headers):
    with TestClient(main.app, base_url=base, headers=headers) as client:
        assert client.get("/api/chat/sessions").status_code == 403


def test_mcp_server_shares_the_same_store(tmp_path):
    db = tmp_path / "mcp.db"
    store = ChatStore(db)
    session = store.create_session("Kế hoạch")
    store.add_message(session.id, "user", "Ra mắt tháng 3")
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "codex"}}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "memory_save", "arguments": {"text": "Dùng PostgreSQL"}}},
        {"id": 4, "method": "tools/call", "params": {"name": "memory_search", "arguments": {"query": "postgresql"}}},
        {"id": 5, "method": "tools/call", "params": {"name": "chat_history", "arguments": {}}},
        {"id": 6, "method": "tools/call", "params": {"name": "nope"}},
    ]
    out = subprocess.run([sys.executable, "-m", "backend.app.chat.mcp_server"], capture_output=True, check=True,
                         input="\n".join(json.dumps({"jsonrpc": "2.0", **r}) for r in requests).encode(),
                         env={**os.environ, "AI_OFFICE_CHAT_DB": str(db)}).stdout.decode()
    replies = {r["id"]: r["result"] for r in map(json.loads, out.splitlines())}
    assert set(replies) == {1, 2, 3, 4, 5, 6} and len(replies[2]["tools"]) == 5
    assert "Dùng PostgreSQL" in replies[4]["content"][0]["text"]
    assert "Ra mắt tháng 3" in replies[5]["content"][0]["text"]
    assert replies[6]["isError"]
    assert store.list_memories()[0].source == "codex"


def _prompt(store, question):
    session = store.create_session()
    store.add_message(session.id, "user", question)
    return build_prompt(store, session, "gpt", store.messages(session.id))


def test_large_memory_keeps_pinned_newest_and_matching(chat):
    store = chat.store
    store.add_memory("Luôn trả lời ngắn gọn", "user", pinned=True)
    store.add_memory("Khách hàng chính là Sao Mai", "user")
    for n in range(60):
        store.add_memory(f"Ghi chú số {n} {'x' * 120}", "user")
    prompt = _prompt(store, "Viết email cho khách")
    assert "pinned] Luôn trả lời ngắn gọn" in prompt and "Sao Mai" in prompt and "Ghi chú số 59" in prompt
    assert "Ghi chú số 5 x" not in prompt and "(50 more entries" in prompt


def test_pins_are_bounded(chat):
    for n in range(MAX_PINNED):
        chat.store.add_memory(f"ghim {n}", "user", pinned=True)
    with pytest.raises(PinLimitError):
        chat.store.add_memory("thêm", "user", pinned=True)
    assert len(chat.store.list_memories()) == MAX_PINNED  # the refused entry is not half-saved


async def test_long_document_is_shortened_and_the_user_is_told(chat, clis):
    session = chat.store.create_session()
    await ask(chat, session, "Tên dự án là Sao Mai", "claude")
    document = "ĐẦU " + "x" * 90_000 + " CUỐI"
    await ask(chat, session, document, "claude")
    assert document in clis("claude")[-1]["prompt"]  # the newest message is always sent whole
    messages = await ask(chat, session, "Điều khoản phạt?", "gpt", "gemini")
    prompt = clis("codex")[-1]["prompt"]
    assert "ĐẦU" in prompt and "CUỐI" in prompt and "characters left out here" in prompt
    assert "Tên dự án là Sao Mai" in prompt and 12_000 < len(prompt) < 24_000
    question = next(m for m in messages if m.text == "Điều khoản phạt?")
    assert "1 tin dài" in question.note and question.note not in prompt
    assert all(not m.note for m in messages if m.id != question.id)


async def test_assistant_corrects_and_forgets(chat, clis):
    home = chat.store.add_memory("Sống ở Hà Nội", "claude")
    tea = chat.store.add_memory("Thích trà", "user")
    session = chat.store.create_session()
    reply = (await ask(chat, session, f'ECHO Đã sửa.<memory_update id="{home.id}">Sống ở Đà Nẵng</memory_update>'
                                      f'<memory_delete id="{tea.id}"/><memory_delete id="999"/>', "gpt"))[-1]
    assert reply.text == "Đã sửa." and "Sống ở Hà Nội" in reply.note and "Thích trà" in reply.note
    assert [(m.id, m.text, m.source) for m in chat.store.list_memories()] == [(home.id, "Sống ở Đà Nẵng", "gpt")]
    assert f"[#{home.id}, {home.day}] Sống ở Đà Nẵng" in _prompt(chat.store, "Tôi sống ở đâu?")
    assert chat.store.search_memories("Hà") == [] and chat.store.search_memories("Nẵng")


def test_stale_edits_and_duplicates(chat):
    store = chat.store
    first, second = store.add_memory("a", "user"), store.add_memory("b", "user", pinned=True)
    assert store.update_memory(first.id, "c", "gpt", expected="cũ") is None
    assert store.delete_memory(first.id, expected="cũ") is False
    merged = store.update_memory(first.id, "b", "gpt")
    assert [m.id for m in store.list_memories()] == [first.id] and merged.pinned
    assert store.get_memory(second.id) is None


def test_old_database_is_upgraded(tmp_path):
    db = sqlite3.connect(tmp_path / "old.db")
    db.executescript("""
CREATE TABLE sessions(id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
  summary_upto INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL);
CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES sessions(id),
  author TEXT NOT NULL, text TEXT NOT NULL, error INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL UNIQUE, source TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE VIRTUAL TABLE memories_fts USING fts5(text, tokenize='unicode61 remove_diacritics 2');
INSERT INTO sessions VALUES('s','Cũ','',0,'2026-01-02T03:04:05+00:00');
INSERT INTO messages VALUES(1,'s','user','chào',0,'2026-01-02T03:04:05+00:00');
INSERT INTO memories VALUES(1,'Thích trà','user','2026-01-02T03:04:05+00:00');
INSERT INTO memories_fts(rowid,text) VALUES(1,'Thích trà');""")
    db.close()
    ChatStore(tmp_path / "old.db")
    store = ChatStore(tmp_path / "old.db")
    assert store.messages("s")[0].text == "chào"
    assert store.list_memories()[0].day.startswith("2026-01-0") and store.pin_memory(1, True).pinned


def test_mcp_tools_update_and_delete(chat):
    saved = chat.store.add_memory("Dùng MySQL", "claude")
    listed = call_tool(chat.store, "memory_search", {}, "codex")
    assert f"#{saved.id}," in listed
    assert "It was: Dùng MySQL" in call_tool(chat.store, "memory_update", {"id": saved.id, "text": "Dùng PostgreSQL"}, "codex")
    assert "Dùng PostgreSQL" in call_tool(chat.store, "memory_delete", {"id": saved.id}, "codex")
    for args in ({"id": saved.id}, {}, {"id": "x"}):
        with pytest.raises(ValueError):
            call_tool(chat.store, "memory_delete", args, "codex")


def test_sign_in_status_and_sign_out(clis):
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        def state():
            return {row["id"]: row["signed_in"] for row in client.get("/api/chat/logins").json()}
        assert state() == {"claude": False, "gpt": False, "gemini": False}
        for provider in ("claude", "gemini"):
            assert client.post(f"/api/chat/logins/{provider}").status_code == 202
        for _ in range(100):
            if state() == {"claude": True, "gpt": False, "gemini": True}:
                break
            time.sleep(0.05)
        rows = {row["id"]: row for row in client.get("/api/chat/logins").json()}
        assert rows["claude"]["email"] == "le@example.com" and rows["gemini"]["signed_in"]
        assert client.delete("/api/chat/logins/claude").status_code == 204
        assert state()["claude"] is False
        assert client.delete("/api/chat/logins/gpt").status_code == 409
        assert client.post("/api/chat/logins/other").status_code == 422


def test_sign_in_without_the_cli(clis, monkeypatch):
    monkeypatch.setenv("AI_OFFICE_AGY_BIN", "/nowhere/agy")
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        assert not {r["id"]: r for r in client.get("/api/chat/logins").json()}["gemini"]["installed"]
        assert client.post("/api/chat/logins/gemini").status_code == 409


def test_complete_returns_json_from_each_cli(clis):
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        def ask_for(provider, prompt="việc"):
            return client.post("/api/chat/complete", json={
                "provider": provider, "instructions": "Lập việc", "prompt": prompt, "json_schema": {"type": "object"}})
        assert json.loads(ask_for("claude").json()["text"]) == {"title": "từ claude"}
        assert json.loads(ask_for("gemini").json()["text"]) == {"title": "từ agy"}
        assert ask_for("gpt", "LOGOUT").status_code == 401
        assert main.app.state.chat.store.list_sessions() == []


def project(tmp_path, git=False):
    folder = tmp_path / "du an"
    folder.mkdir()
    (folder / "a.txt").write_text("gốc\n", encoding="utf-8")
    if git:
        def run(*args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=folder, check=True, capture_output=True)
        run("init", "-b", "main")
        run("add", ".")
        run("commit", "-m", "init")
    return folder


def opened(chat, folder, access="edit", commands=()):
    session = chat.store.create_session()
    chat.workspaces.grant(str(folder.parent))
    chat.workspaces.set(session, Workspace(path=str(folder), access=access, commands=list(commands)))
    return chat.store.get_session(session.id)


@pytest.mark.parametrize("git", [False, True])
async def test_edits_wait_in_a_draft_until_applied(chat, clis, tmp_path, git):
    folder = project(tmp_path, git)
    session = opened(chat, folder)
    messages = await ask(chat, session, "EDIT", "claude", "gpt")
    assert "1 tệp thay đổi, chờ bạn duyệt" in messages[-1].note
    assert (folder / "a.txt").read_text(encoding="utf-8") == "gốc\n"
    session = chat.store.get_session(session.id)
    view = await chat.workspaces.view(session)
    assert view.files == ["a.txt"] and "+sửa bởi claude" in view.diffs["a.txt"] and "+sửa bởi codex" in view.diffs["a.txt"]
    with pytest.raises(WorkspaceError):
        chat.workspaces.set(session, None)
    assert await chat.workspaces.apply(session) == (["a.txt"], [])
    assert (folder / "a.txt").read_text(encoding="utf-8") == "gốc\nsửa bởi claude\nsửa bởi codex\n"
    assert not chat.store.get_session(session.id).draft
    claude, codex = clis("claude")[-1]["args"], clis("codex")[-1]["args"]
    assert "--restricted" in claude and claude[claude.index("--tools") + 1] == "Read,Glob,Grep,Edit,Write"
    assert "workspace-write" in codex


async def test_conflict_keeps_both_sides_and_can_be_retried(chat, clis, tmp_path):
    folder = project(tmp_path, git=True)
    session = opened(chat, folder)
    await ask(chat, session, "EDIT", "claude")
    (folder / "a.txt").write_text("đang sửa dở\n", encoding="utf-8")
    for _ in range(2):
        with pytest.raises(ConflictError):
            await chat.workspaces.apply(chat.store.get_session(session.id))
    assert (folder / "a.txt").read_text(encoding="utf-8") == "đang sửa dở\n"
    (folder / "a.txt").write_text("gốc\n", encoding="utf-8")
    assert await chat.workspaces.apply(chat.store.get_session(session.id)) == (["a.txt"], [])


async def test_read_access_never_changes_the_folder(chat, clis, tmp_path):
    folder = project(tmp_path)
    session = opened(chat, folder, "read")
    await ask(chat, session, "đọc giúp", "claude", "gpt")
    assert clis("claude")[-1]["cwd"] == str(folder)
    assert "Edit" not in " ".join(clis("claude")[-1]["args"]) and "read-only" in clis("codex")[-1]["args"]
    await ask(chat, session, "EDIT", "gemini")
    assert (folder / "a.txt").read_text(encoding="utf-8") == "gốc\n"
    assert clis("agy")[-1]["cwd"] != str(folder) and not any((folder / ".agent-drafts").iterdir())


async def test_only_listed_commands_run_and_their_output_returns(chat, clis, tmp_path):
    session = opened(chat, project(tmp_path), "run", ["cat a.txt"])
    reply = (await ask(chat, session, "RUN", "claude"))[-1]
    (first,) = clis("claude")
    assert "- cat a.txt" in first["prompt"] and "<run>" not in reply.text and "xin chạy lệnh" in reply.text
    assert reply.note == "Đã chạy `cat a.txt`: thành công."
    assert not chat.store.get_session(session.id).draft
    assert [a.args["command"] for a in chat.store.actions(session.id)] == ["rm -rf x"]  # waits, was not run


async def test_a_proposed_command_runs_once_the_user_allows_it(chat, clis, tmp_path):
    from backend.app.tools.connectors import ToolError

    folder = project(tmp_path)
    session = opened(chat, folder, "edit")
    await ask(chat, session, "RUN", "claude")
    assert "do not say that you cannot run it" in clis("claude")[-1]["prompt"]
    cat, rm = chat.store.actions(session.id)
    await chat.answer_action(session.id, rm.id, False)
    assert "Chưa chạy gì" in chat.store.messages(session.id)[-1].text
    await chat.answer_action(session.id, cat.id, True, always=True)
    last = chat.store.messages(session.id)[-1]
    assert last.author == "claude" and "thành công" in last.text and "gốc" in last.text
    kept = chat.workspaces.get(chat.store.get_session(session.id))
    assert kept.access == "run" and kept.commands == ["cat a.txt"] and not chat.store.get_session(session.id).draft
    with pytest.raises(ToolError):
        await chat.answer_action(session.id, cat.id, True)
    session = opened(chat, folder, "read")
    await ask(chat, session, "RUN", "claude")
    assert not chat.store.actions(session.id) and "<run>command</run>" not in clis("claude")[-1]["prompt"]


async def test_short_messages_keep_the_task_and_its_depth(chat, clis, tmp_path):
    session = opened(chat, project(tmp_path), "edit")
    task = "Xây dựng và tích hợp VAD, STT, LLM cho robot. " + "Yêu cầu chi tiết. " * 120 + "HẾT YÊU CẦU"
    await ask(chat, session, task, "gpt")
    for text in ("được chưa", "ổn không", "kiểm thử đi"):
        await ask(chat, session, text, "gpt")
    last = clis("codex")[-1]
    assert task in last["prompt"] and "orders you to test" in last["prompt"]
    assert "high" in " ".join(last["args"])
    assert chat.runs.config(chat.runs.latest(session.id).id)["level"] == "hard"


def test_the_projects_own_python_is_named(tmp_path):
    from backend.app.chat import project as files

    python = tmp_path / "server" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    assert files.runtime(tmp_path) == ""
    python.parent.mkdir(parents=True)
    python.touch()
    assert str(python) in files.runtime(tmp_path) and "of server" in files.runtime(tmp_path)


def test_command_timeout_and_secrets(chat, tmp_path, monkeypatch):
    monkeypatch.setenv("MCP_BRIDGE_TOKEN", "bí mật")
    assert "MCP_BRIDGE_TOKEN" not in chat.runner.command("env", tmp_path)[1]
    chat.runner.timeout_s = 0.2
    assert chat.runner.command("sleep 5", tmp_path)[0] == -1


def test_private_and_broad_folders_are_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE" if os.name == "nt" else "HOME", str(tmp_path))
    (tmp_path / ".ssh").mkdir()
    (tmp_path / "ok").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / ".ssh")
    for bad in ("/", str(tmp_path), str(tmp_path.parent), str(tmp_path / ".ssh"), str(tmp_path / "link"), "ok", str(tmp_path / "x")):
        with pytest.raises(WorkspaceError):
            check_folder(bad)
    assert check_folder(f'"{tmp_path / "ok"}"') == str(tmp_path / "ok")


async def test_attachments_reach_every_cli(chat, clis, tmp_path):
    session = chat.store.create_session()
    note = chat.attachments.save(session.id, "../ghi chú.txt", "mật khẩu wifi".encode())
    photo = chat.attachments.save(session.id, "ảnh.png", b"\x89PNG\0data")
    assert note.endswith("-ghi chú.txt")
    chat.send(session.id, "", ["claude", "gpt", "gemini"], {}, files=[note, photo])
    await chat.wait(session.id)
    folder = str(chat.attachments.folder(session.id))
    for name in ("claude", "codex", "agy"):
        call = clis(name)[0]
        assert "mật khẩu wifi" in call["prompt"] and f"Open this image: {folder}" in call["prompt"]
    args = clis("claude")[0]["args"]
    assert args[args.index("--add-dir") + 1] == folder
    assert f"--image={folder}/{photo}" in clis("codex")[0]["args"] and clis("codex")[0]["args"][-1] == "-"
    assert chat.store.messages(session.id)[0].files == [note, photo]
    assert chat.store.get_session(session.id).title == "ghi chú.txt"
    with pytest.raises(AttachmentError):
        chat.send(session.id, "x", ["claude"], {}, files=["../../chat.db"])


def test_word_and_long_files(tmp_path):
    attachments = Attachments(tmp_path)
    document = Document()
    document.add_paragraph("Nội dung hợp đồng")
    document.save(tmp_path / "a.docx")
    word = attachments.save("s", "a.docx", (tmp_path / "a.docx").read_bytes())
    long = attachments.save("s", "log.txt", b"x" * 70_000)
    section = attachments.section("s", [word, long])
    assert "Nội dung hợp đồng" in section and "Too long to include (70000" in section and len(section) < 2000


def test_files_folders_and_draft_api(clis, tmp_path):
    folder = project(tmp_path)
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        path = f"/api/chat/sessions/{client.post('/api/chat/sessions').json()['id']}"
        name = client.post(path + "/files?name=a%20b.txt", content=b"xin").json()["file"]
        assert client.get(f"{path}/files/{name}").content == b"xin"
        assert client.get(path + "/files/khong-co").status_code == 404
        assert client.post(path + "/files?name=a", content=b"").status_code == 422
        assert client.put(path + "/workspace", json={"path": str(folder), "access": "read"}).status_code == 409
        assert client.post("/api/chat/folders", json={"path": "x"}).status_code == 409
        assert client.post("/api/chat/folders", json={"path": str(tmp_path)}).json() == {"path": str(tmp_path)}
        listed = client.get("/api/chat/folders").json()
        assert str(folder) in [p["path"] for p in listed[0]["projects"]]
        assert client.put(path + "/workspace", json={"path": "/", "access": "read"}).status_code == 409
        assert client.put(path + "/workspace", json={"path": str(folder), "access": "edit"}).status_code == 200
        client.post(path + "/messages", json={"text": "EDIT", "targets": ["claude"]})
        for _ in range(100):
            view = client.get(path).json()
            if not view["waiting"]:
                break
            time.sleep(0.05)
        time.sleep(0.05)
        assert view["draft"] and view["workspace"]["access"] == "edit" and "draft" not in view["session"]
        assert client.get(path + "/draft").json()["files"] == ["a.txt"]
        assert client.delete(path + "/draft").status_code == 204 and client.get(path + "/draft").json() is None
        assert (folder / "a.txt").read_text(encoding="utf-8") == "gốc\n"
        assert client.patch(path, json={"title": "Tên mới"}).json()["title"] == "Tên mới"
        assert client.delete(path).status_code == 204
        assert not main.app.state.chat.attachments.folder(path.rsplit("/", 1)[1]).exists()


def test_models_are_listed_per_cli(clis):
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        found = client.get("/api/chat/models").json()
    assert [m["id"] for m in found["gpt"]] == ["gpt-a", "gpt-b"]
    assert found["gemini"] == [{"id": "gemini-3.5-flash", "name": "Gemini 3.5 Flash"},
                               {"id": "Claude Opus 4.6 (Thinking)", "name": "Claude Opus 4.6 (Thinking)"}]
    assert "opus" in [m["id"] for m in found["claude"]]


def trail(chat, session):
    run = chat.runs.latest(session.id)
    return run, chat.runs.events(run.id)


async def squad(chat, session, text, *targets, name="engineering"):
    chat.send(session.id, text, list(targets), {}, squad=name, saving="balanced")
    await chat.wait(session.id)
    return chat.store.messages(session.id)


async def test_squad_divides_reviews_and_delivers(chat, clis, tmp_path):
    folder = project(tmp_path, git=True)
    session = opened(chat, folder)
    published = []
    chat.runs.publish = published.append
    messages = await squad(chat, session, "EDIT LẦN1", "claude", "gpt")
    assert [m.author for m in messages] == ["user", "claude"] and messages[-1].text == "bàn giao"
    assert "trả lại 1 lần" in messages[-1].note and "chờ bạn duyệt" in messages[-1].note
    run, events = trail(chat, session)
    assert run.status == "done" and run.agents == ["claude", "gpt", "claude", "", "claude", "claude"]
    assert [e.label for e in events if e.kind == "pass"] == [
        "task.scoped", "inputs.prepared", "work.started", "review.requested", "review.rejected", "work.retried",
        "review.requested", "review.approved", "delivery.started", "delivery.completed"]
    tool = next(e for e in events if e.kind == "tool")
    assert (tool.label, tool.detail, tool.provider) == ("Đọc tệp", "a.txt", "claude")
    assert sum(e.tokens for e in events) > 0 and "đúng là bản đã duyệt" in events[-2].detail
    assert published and published[-1].payload["status"] == "done"
    assert next(e.detail for e in events if e.kind == "done" and e.role == 4) == "phạm vi"
    assert {e.detail for e in events if e.kind == "done" and e.role == 1} == {"nhận xét"}
    review = clis("codex")[-1]
    assert "+sửa bởi claude" in review["prompt"] and "read-only" in review["args"] and review["cwd"] != str(folder)
    # Only the producer may edit; every other role reads.
    editors = [c for c in clis("claude") if "acceptEdits" in c["args"]]
    assert len(editors) == 2 and all("FINDINGS FROM" in c["prompt"] for c in editors)
    assert (folder / "a.txt").read_text(encoding="utf-8") == "gốc\n"


async def test_squad_stops_for_a_person(chat, clis):
    session = chat.store.create_session()
    asked = await squad(chat, session, "HỎI", "claude")
    assert asked[-1].text == "Màu gì?" and len(clis("claude")) == 1
    stuck = await squad(chat, session, "MÃI", "claude")
    run, events = trail(chat, session)
    assert run.status == "needs_human" and sum(e.label == "review.rejected" for e in events) == 3
    assert "chưa đồng ý sau 3 lần" in stuck[-1].text


async def test_failed_squad_continues_from_the_failed_step(chat, clis):
    session = chat.store.create_session()
    failed = await squad(chat, session, "HỎNG", "claude")
    assert failed[-1].error and trail(chat, session)[0].status == "failed"
    before = len(clis("claude"))
    chat.resume(session.id)
    await chat.wait(session.id)
    assert len(clis("claude")) == before + 1 and chat.store.messages(session.id)[-1].text == "bàn giao"
    assert trail(chat, session)[0].status == "done"
    with pytest.raises(WorkspaceError):
        chat.resume(session.id)


async def test_direct_answers_are_logged_and_cancel_marks_the_run(chat, clis):
    session = chat.store.create_session()
    await ask(chat, session, "chào", "claude", "gpt")
    run, events = trail(chat, session)
    assert run.status == "done" and not run.squad and {e.provider for e in events if e.kind == "done"} >= {"claude", "gpt"}
    chat.send(session.id, "SLOW", ["claude"], {}, squad="general")
    await asyncio.sleep(0.5)
    await chat.cancel(session.id)
    await chat.wait(session.id)
    assert trail(chat, session)[0].status == "stopped"
    chat.runs.restart(run.id)
    assert ChatHub(chat.store, chat.runner).runs.get(run.id).status == "stopped"


def test_run_api_and_squad_names(clis):
    assert len(squads()) == 10 and all(len(s.roles) == 6 for s in squads().values())
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        path = f"/api/chat/sessions/{client.post('/api/chat/sessions').json()['id']}"
        assert client.post(path + "/messages", json={"text": "x", "targets": ["claude"], "squad": "zz"}).status_code == 422
        client.post(path + "/messages", json={"text": "làm đi", "targets": ["claude"], "squad": "legal"})
        for _ in range(200):
            view = client.get(path).json()
            if view["run"]["status"] != "running":
                break
            time.sleep(0.05)
        run = client.get("/api/chat/runs").json()[0]
        assert run["status"] == "done" and run["squad"] == "legal"
        events = client.get(f"/api/chat/runs/{run['id']}").json()["events"]
        assert client.get(f"/api/chat/runs/{run['id']}", params={"after": events[-2]["id"]}).json()["events"] == events[-1:]
        assert client.get("/api/chat/runs/none").status_code == 404
        assert client.post(path + "/resume").status_code == 409
        assert client.delete(path).status_code == 204 and client.get("/api/chat/runs").json() == []


def test_activity_of_each_cli():
    codex = {"type": "item.started", "item": {"type": "command_execution", "command": "cat a.py"}}
    changed = {"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": "a.py"}, {"path": "b.py"}]}}
    agy = {"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE", "tool_name": "run_command",
                                                   "tool_info": {"parameters": {"CommandLine": "npm test"}}}}
    assert read_activity("gpt", json.dumps(codex))[0].detail == "a.py"
    assert [a.detail for a in read_activity("gpt", json.dumps(changed))] == ["a.py", "b.py"]
    assert read_activity("gemini", json.dumps(agy))[0].model_dump(include={"label", "detail"}) == {"label": "Chạy lệnh", "detail": "npm test"}
    for broken in ("x", "[]", '{"type":"assistant","message":null}', '{"step_update":3}', '{"item":[1]}'):
        assert not any(read_activity(p, broken) for p in ("claude", "gpt", "gemini"))


async def test_audit_notices_a_change_after_approval():
    seen = []

    async def reply(role, task, instructions):
        return "<verdict>approve</verdict>" if role == 1 else "x"

    async def inspect():
        seen.append(1)
        return "", "v1" if len(seen) < 3 else "v2"

    graph = build_office_graph(reply, lambda *a, **k: None, inspect, lambda: []).compile()
    state = await graph.ainvoke({"request": "r"})
    assert state["outcome"] == "needs_human" and "đã đổi sau khi duyệt" in state["answer"]


async def test_withdrawn_folder_is_closed_to_the_assistants(chat, clis, tmp_path):
    folder = project(tmp_path)
    session = opened(chat, folder, "read")
    chat.workspaces.revoke(str(tmp_path))
    reply = (await ask(chat, session, "đọc", "claude"))[-1]
    assert reply.error and "Chưa cấp quyền" in reply.text and not clis("claude")
    outside = tmp_path / "link"
    outside.symlink_to(tmp_path.parent, target_is_directory=True)
    chat.workspaces.grant(str(folder))
    with pytest.raises(WorkspaceError):
        chat.workspaces.set(chat.store.create_session(), Workspace(path=str(outside)))


def test_projects_in_a_granted_folder(chat, tmp_path):
    for name in ("app/.git", "nhom/web/.git", "nhom/ghi chu", "node_modules/x", ".ssh"):
        (tmp_path / "code" / name).mkdir(parents=True)
    found = {p.name: p.git for p in find_projects(str(tmp_path / "code"))}
    assert found == {"code": False, "app": True, "nhom": False, os.path.join("nhom", "web"): True}


def test_projects_opened_before_grants_stay_open(chat, tmp_path):
    session = chat.store.create_session()
    chat.store.set_workspace(session.id, Workspace(path=str(tmp_path)).model_dump_json())
    with chat.store._db() as db:
        db.execute("DROP TABLE folder_grants")
    assert ChatHub(chat.store, chat.runner).workspaces.granted() == [str(tmp_path)]


@pytest.mark.parametrize("git", [True, False])
@pytest.mark.parametrize("name, access", [("read", "read"), ("chat", "edit")])
async def test_draft_left_by_a_closed_window_does_not_block_the_chat(chat, clis, tmp_path, git, name, access):
    project = tmp_path / "du-an"
    project.mkdir()
    (project / "a.txt").write_text("gốc\n", encoding="utf-8")
    if git:
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=project, check=True)
    session = chat.store.create_session()
    chat.workspaces.grant(str(project))
    chat.workspaces.set(session, Workspace(path=str(project), access=access))
    await chat.workspaces.temporary(chat.store.get_session(session.id), name)  # created, never cleaned up
    reply = (await ask(chat, session, "EDIT", "gemini"))[-1]
    assert not reply.error, reply.text
    assert (project / "a.txt").read_text(encoding="utf-8") == "gốc\n"


async def test_nothing_starts_while_a_draft_is_applied(chat, clis, tmp_path):
    session = chat.store.create_session()
    with chat.changing(session.id):
        with pytest.raises(RuntimeError):
            chat.send(session.id, "chen ngang", ["claude"], {})
        with pytest.raises(WorkspaceError):
            with chat.changing(session.id):
                pass
    assert (await ask(chat, session, "lại", "claude"))[-1].text == "xin chào từ claude"


async def test_unexpected_failure_is_shown_in_the_chat(chat, clis, monkeypatch):
    async def broken(*args, **kwargs):
        raise KeyError("lạ")

    monkeypatch.setattr(chat, "_choose", broken)
    reply = (await ask(chat, chat.store.create_session(), "chào", "claude"))[-1]
    assert reply.error and "ngoài dự kiến" in reply.text


async def test_two_chats_apply_to_one_project_in_turn(chat, clis, tmp_path):
    project = tmp_path / "du-an"
    project.mkdir()
    for name in ("a.txt", "b.txt"):
        (project / name).write_text("gốc\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=project, check=True)
    chat.workspaces.grant(str(project))
    sessions = [chat.store.create_session() for _ in "ab"]
    for session, name in zip(sessions, ("a.txt", "b.txt")):
        chat.workspaces.set(session, Workspace(path=str(project), access="edit"))
        draft, _ = await chat.workspaces.open_draft(chat.store.get_session(session.id))
        (tmp_path / draft.path / name).write_text("ai\n", encoding="utf-8")
    await asyncio.gather(*(chat.workspaces.apply(chat.store.get_session(s.id)) for s in sessions))
    assert subprocess.run(["git", "status", "--porcelain"], cwd=project, capture_output=True, text=True).stdout == ""
    assert [(project / n).read_text() for n in ("a.txt", "b.txt")] == ["ai\n", "ai\n"]


async def test_squad_runs_the_users_checks_on_every_version(chat, clis, tmp_path):
    project = tmp_path / "du-an"
    project.mkdir()
    (project / "a.txt").write_text("gốc\n", encoding="utf-8")
    chat.workspaces.grant(str(project))
    session = chat.store.create_session()
    # Passes once the producer has written twice; the second command does not exist.
    good = f'"{sys.executable}" -c "import sys; print(); print(\'[failed] 0\'); sys.exit(open(\'a.txt\', encoding=\'utf-8\').read().count(\'claude\') < 2)"'
    chat.workspaces.set(session, Workspace(path=str(project), access="run", checks=[good, "khong-co-lenh-nay"]))
    chat.send(session.id, "EDIT", ["claude", "gpt"], {}, squad="engineering")
    await chat.wait(session.id)
    reply, run = chat.store.messages(session.id)[-1], chat.runs.latest(session.id)
    events = chat.runs.events(run.id)
    assert run.status == "done", reply.text
    assert [e.label for e in events if e.kind == "pass"].count("review.rejected") == 1
    assert "đạt." in reply.note and "không chạy được" in reply.note
    review = next(c for c in clis("codex") if "End with exactly one line" in c["prompt"])
    assert "[passed]" in review["prompt"] and "[unavailable]" in review["prompt"]


def test_a_missing_library_is_told_from_a_broken_import(tmp_path):
    from backend.app.chat.hub import _cannot_run

    (tmp_path / "app").mkdir()
    assert _cannot_run(1, "ModuleNotFoundError: No module named 'numpy'", tmp_path)
    assert _cannot_run(1, "Error: Cannot find module 'vite'", tmp_path)
    assert _cannot_run(1, "'pytest' is not recognized as an internal or external command", tmp_path)
    assert not _cannot_run(1, "ModuleNotFoundError: No module named 'app.utils'", tmp_path)
    assert not _cannot_run(1, "Error: Cannot find module './parser'", tmp_path)
    assert not _cannot_run(1, "1 failed", tmp_path)


async def test_every_assistant_can_use_office_files_in_the_draft(chat, clis, tmp_path):
    from backend.app.tools import office

    project = tmp_path / "du-an"
    project.mkdir()
    office.excel_write(project / "gia.xlsx", "Bán", rows=[["Tên", "Giá"], ["Trà", 20000]])
    chat.workspaces.grant(str(project))
    (tmp_path / "tool.txt").write_text('Xem nhé.<tool name="excel_read">{"path": "gia.xlsx"}</tool>'
                                       '<tool name="excel_write">{"path": "gia.xlsx", "sheet": "Bán", "cells": {"B2": 25000}}</tool>', encoding="utf-8")
    for provider, cli in (("claude", "claude"), ("gpt", "codex"), ("gemini", "agy")):
        session = chat.store.create_session()
        chat.workspaces.set(session, Workspace(path=str(project), access="edit"))
        reply = (await ask(chat, session, "TOOL", provider))[-1]
        prompt = clis(cli)[-1]["prompt"]
        assert "xin chào" in reply.text and "B=20000" in prompt and "Đã ghi 1 ô" in prompt
        view = await chat.workspaces.view(chat.store.get_session(session.id))
        assert view.files == ["gia.xlsx"] and "-2: A=Trà | B=20000" in view.diffs["gia.xlsx"] and "+2: A=Trà | B=25000" in view.diffs["gia.xlsx"]
        assert "20000" in office.excel_text(project / "gia.xlsx")
        assert {"Đọc Excel", "Ghi Excel"} <= {e.label for e in chat.runs.events(chat.runs.latest(session.id).id)}
        await chat.workspaces.discard(chat.store.get_session(session.id))
    session = chat.store.create_session()
    chat.workspaces.set(session, Workspace(path=str(project), access="read"))
    await ask(chat, session, "TOOL", "claude")
    assert "Chưa có quyền sửa tệp" in clis("claude")[-1]["prompt"] and "excel_write {" not in clis("claude")[-1]["prompt"]


async def test_office_diff_in_a_git_draft_and_attached_files(chat, clis, tmp_path):
    import subprocess

    from backend.app.tools import office

    project = tmp_path / "repo"
    project.mkdir()
    office.word_write(project / "a.docx", "xin chào")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "1"]):
        subprocess.run(["git", *args], cwd=project, check=True)
    chat.workspaces.grant(str(project))
    session = chat.store.create_session()
    chat.workspaces.set(session, Workspace(path=str(project), access="edit"))
    (tmp_path / "tool.txt").write_text('<tool name="word_edit">{"path": "a.docx", "find": "chào", "replace": "tạm biệt"}</tool>', encoding="utf-8")
    await ask(chat, session, "TOOL", "claude")
    view = await chat.workspaces.view(chat.store.get_session(session.id))
    assert "-xin chào" in view.diffs["a.docx"] and "+xin tạm biệt" in view.diffs["a.docx"]
    session = chat.store.create_session()
    stored = chat.attachments.save(session.id, "gui.docx", (project / "a.docx").read_bytes())
    chat.send(session.id, "Đọc giúp", ["gpt"], {}, files=[stored])
    await chat.wait(session.id)
    assert "xin chào" in clis("codex")[-1]["prompt"]


async def test_writes_to_notion_wait_for_the_user(chat, clis, tmp_path, monkeypatch):
    from backend.app.tools import notion
    from backend.app.tools.connectors import ToolError

    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    calls = []

    async def request(token, method, path, body=None):
        calls.append((token, method, path))
        if len(calls) == 1:
            raise notion.NotionError("Notion đang giới hạn số lần gọi.")
        if len(calls) == 3:
            raise notion.NotionError("Mất kết nối.", sure=False)
        return {}
    monkeypatch.setattr(notion, "request", request)
    (tmp_path / "tool.txt").write_text('<tool name="notion_append">{"page": "' + "a" * 32 + '", "text": "- mua trà"}</tool>', encoding="utf-8")
    session = chat.store.create_session()
    await ask(chat, session, "TOOL", "claude")
    assert "notion_append" not in clis("claude")[0]["prompt"] and not chat.store.actions(session.id)
    chat.keys.set("notion", "ntn_bi-mat-khong-lo")
    await ask(chat, session, "TOOL", "claude")
    await ask(chat, session, "TOOL", "claude")
    (action,) = chat.store.actions(session.id)
    assert not calls and action.args["text"] == "- mua trà" and "ntn_bi-mat" not in clis("claude")[-1]["prompt"]
    with pytest.raises(ToolError):
        await chat.answer_action(session.id, action.id, True)
    assert chat.store.actions(session.id) == [action]  # can be tried again
    await chat.answer_action(session.id, action.id, True)
    assert len(calls) == 2 and not chat.store.actions(session.id) and "Đã thêm" in chat.store.messages(session.id)[-1].text
    with pytest.raises(ToolError):
        await chat.answer_action(session.id, action.id, True)
    await ask(chat, session, "TOOL", "claude")
    await chat.answer_action(session.id, chat.store.actions(session.id)[0].id, True)
    assert "Không chắc" in chat.store.messages(session.id)[-1].text and not chat.store.actions(session.id)
    await ask(chat, session, "TOOL", "claude")
    await chat.answer_action(session.id, chat.store.actions(session.id)[0].id, False)
    assert len(calls) == 3 and "không cho phép" in chat.store.messages(session.id)[-1].text


@pytest.mark.parametrize("git", [True, False])
async def test_going_back_to_a_message_restores_the_draft(chat, clis, tmp_path, git):
    import subprocess

    project = tmp_path / "du-an"
    project.mkdir()
    (project / "a.txt").write_text("gốc\n", encoding="utf-8")
    (project / "xoa.txt").write_text("x\n", encoding="utf-8")
    if git:
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "1"]):
            subprocess.run(["git", *args], cwd=project, check=True)
    chat.workspaces.grant(str(project))
    session = chat.store.create_session()
    chat.workspaces.set(session, Workspace(path=str(project), access="edit"))
    await ask(chat, session, "EDIT một", "claude")
    draft = Path(chat.workspaces.draft(chat.store.get_session(session.id)).path)
    (draft / "moi").mkdir()
    (draft / "moi" / "b.txt").write_text("b\n")
    (draft / "xoa.txt").unlink()
    messages = await ask(chat, session, "EDIT hai", "gpt")
    first, second = [m for m in messages if m.author == "user"]
    (draft / "moi" / "b.txt").unlink()
    (draft / "xoa.txt").write_text("lại\n")
    (draft / "c.txt").write_text("c\n")
    assert "codex" in (draft / "a.txt").read_text(encoding="utf-8")
    message, note = await chat.rewind(session.id, second.id)
    view = await chat.workspaces.view(chat.store.get_session(session.id))
    assert message.text == "EDIT hai" and not note and view.files == ["a.txt", "moi/b.txt", "xoa.txt"] and view.deleted == ["xoa.txt"]
    assert (draft / "a.txt").read_text(encoding="utf-8") == "gốc\nsửa bởi claude\n"
    assert [m.text for m in chat.store.messages(session.id)] == [m.text for m in messages[:2]]
    assert chat.checkpoints.ids(session.id) == [first.id] and chat.runs.latest(session.id).request == "EDIT một"
    await chat.rewind(session.id, first.id)
    assert not chat.store.messages(session.id) and not chat.store.get_session(session.id).draft
    assert (project / "a.txt").read_text(encoding="utf-8") == "gốc\n"
    # Applied work stays in the project, and the user is told
    await ask(chat, session, "EDIT", "claude")
    later = [m for m in await ask(chat, session, "EDIT", "claude") if m.author == "user"][-1]
    await chat.workspaces.apply(chat.store.get_session(session.id))
    _, note = await chat.rewind(session.id, later.id)
    assert "đã áp dụng" in note and "claude" in (project / "a.txt").read_text(encoding="utf-8")


async def test_plan_first_changes_nothing(chat, clis, tmp_path):
    project = tmp_path / "du-an"
    project.mkdir()
    chat.workspaces.grant(str(project))
    session = chat.store.create_session()
    chat.workspaces.set(session, Workspace(path=str(project), access="edit"))
    chat.send(session.id, "EDIT", ["claude", "gpt"], {}, plan=True)
    await chat.wait(session.id)
    assert [m.kind for m in chat.store.messages(session.id)] == ["", "plan", "plan"]
    call = clis("claude")[-1]
    assert "# PLAN FIRST" in call["prompt"] and "acceptEdits" not in call["args"] and not chat.store.get_session(session.id).draft


async def test_project_rules_and_pointed_files(chat, clis, tmp_path):
    from backend.app.chat import project as own

    project = tmp_path / "du-an"
    (project / "src").mkdir(parents=True)
    (project / "CLAUDE.md").write_text("@AGENTS.md\n")
    (project / "AGENTS.md").write_text("Luôn dùng tab.\n", encoding="utf-8")
    (project / "src" / "AGENTS.md").write_text("riêng", encoding="utf-8")
    (project / "src" / "a b.js").write_text("một\nhai\nba\n", encoding="utf-8")
    (tmp_path / "ngoai.txt").write_text("bí mật")
    chat.workspaces.grant(str(project))
    session = chat.store.create_session()
    chat.workspaces.set(session, Workspace(path=str(project), access="read"))
    reply = (await ask(chat, session, 'Xem @"src/a b.js:2-3" và @src/ với @khong.js, @../ngoai.txt. Mail a@b.vn, chào @Lan', "gpt"))[-1]
    prompt = clis("codex")[-1]["prompt"]
    assert "Luôn dùng tab." in prompt and "read the nearest one" in prompt and "src/AGENTS.md" in prompt
    assert "## src/a b.js, lines 2-3\n<file>\nhai\nba\n</file>" in prompt and "## src/ (folder)" in prompt and "bí mật" not in prompt
    assert "khong.js, ../ngoai.txt" in reply.note and "Lan" not in reply.note
    assert prompt.endswith("chào @Lan") and own.rules_file(project) == "AGENTS.md" and own.rules_file(project / "src") == "AGENTS.md"


async def test_checks_send_a_direct_answer_back_for_repair(chat, clis, tmp_path):
    project = tmp_path / "du-an"
    project.mkdir()
    (project / "a.txt").write_text("gốc\n", encoding="utf-8")
    chat.workspaces.grant(str(project))
    session = chat.store.create_session()
    twice = f'"{sys.executable}" -c "import sys; sys.exit(open(\'a.txt\', encoding=\'utf-8\').read().count(\'claude\') < 2)"'
    chat.workspaces.set(session, Workspace(path=str(project), access="run", checks=[twice]))
    note = (await ask(chat, session, "EDIT", "claude"))[-1].note
    assert "đạt." in note and "tự sửa 1 lần" in note and "THE USER'S CHECK COMMANDS FAILED" in clis("claude")[-1]["prompt"]
    chat.workspaces.store.set_draft(session.id, "")
    session = chat.store.create_session()
    chat.workspaces.set(session, Workspace(path=str(project), access="run", checks=["false"]))
    before = len(clis("claude"))
    note = (await ask(chat, session, "EDIT", "claude"))[-1].note
    assert len(clis("claude")) - before == 3 and "báo lỗi, mã 1" in note
    before = len(clis("claude"))
    await ask(chat, session, "Chào", "claude")  # nothing changed, so nothing to check
    assert len(clis("claude")) - before == 1


async def test_replies_show_while_they_are_written(chat, clis):
    session = chat.store.create_session()
    chat.send(session.id, "LIVE", ["claude"], {})
    seen = set()
    while chat.busy(session.id):
        seen.add(chat.live(session.id).get("claude", ""))
        await asyncio.sleep(0.05)
    assert "Đang viết" in seen and chat.live(session.id) == {}
    assert chat.runs.usage()[0].today == 10 and chat.runs.usage()[0].replies == 1


def test_search_ignores_accents_and_reads_messages(tmp_path):
    store = ChatStore(tmp_path / "s.db")
    one, two = store.create_session(), store.create_session()
    store.rename_session(one.id, "Báo cáo Đà Nẵng")
    store.add_message(two.id, "user", "Hãy tính tiền hoàn cho đơn hàng số 7 giúp mình nhé")
    assert [s.id for s, _ in store.search("da nang")] == [one.id]
    ((found, text),) = store.search("TIEN don")
    assert found.id == two.id and "tính tiền hoàn" in text and not store.search("  ") and not store.search("khong co")


async def test_web_search_is_on_only_when_asked(chat, clis, tmp_path):
    session = chat.store.create_session()
    for web in (False, True):
        chat.send(session.id, "Giá vàng", ["claude", "gpt"], {}, web=web)
        await chat.wait(session.id)
    (off, on), (gpt_off, gpt_on) = clis("claude"), clis("codex")
    assert "WebSearch" not in " ".join(off["args"]) and "# WEB SEARCH" not in off["prompt"]
    assert on["args"][on["args"].index("--allowedTools") + 1] == "WebSearch,WebFetch" and "# WEB SEARCH" in on["prompt"]
    assert 'web_search="live"' in gpt_on["args"] and 'web_search="live"' not in gpt_off["args"]
    chat.workspaces.grant(str(tmp_path / "bin"))
    chat.workspaces.set(chat.store.get_session(session.id), Workspace(path=str(tmp_path / "bin"), access="read"))
    chat.send(session.id, "Giá vàng", ["claude"], {}, web=True)
    await chat.wait(session.id)
    tools = clis("claude")[-1]["args"]
    assert "Read,Glob,Grep,WebSearch" in tools and "WebFetch" not in " ".join(tools)  # a page cannot ask for project files


async def test_another_ai_steps_in_at_a_limit_only_when_allowed(chat, clis):
    session = chat.store.create_session()
    chat.send(session.id, "QUOTA", ["claude"], {})
    await chat.wait(session.id)
    failed = chat.store.messages(session.id)[-1]
    assert failed.error and failed.kind == "limit" and not clis("codex")
    chat.retry(session.id, "gpt")  # the user's own choice, without asking the question again
    await chat.wait(session.id)
    messages = chat.store.messages(session.id)
    assert messages[-1].author == "gpt" and not messages[-1].error and sum(m.author == "user" for m in messages) == 1
    with pytest.raises(WorkspaceError):
        chat.retry(chat.store.create_session().id, "gpt")
    chat.send(session.id, "QUOTA nữa", ["claude"], {}, backup=True)
    await chat.wait(session.id)
    last = chat.store.messages(session.id)[-1]
    assert last.author == "gpt" and not last.error and "Claude hết lượt nên GPT" in last.note


async def test_squad_goes_on_with_another_ai_at_a_limit(chat, clis):
    session = chat.store.create_session()
    chat.send(session.id, "QUOTA viết bài", ["claude"], {}, squad="general", backup=True)
    await chat.wait(session.id)
    run, last = chat.runs.latest(session.id), chat.store.messages(session.id)[-1]
    assert run.status == "done" and run.agents[0] == "gpt" and "Claude hết lượt nên GPT làm thay" in last.note
    chat.send(session.id, "QUOTA viết bài", ["claude"], {}, squad="general")
    await chat.wait(session.id)
    assert chat.store.messages(session.id)[-1].kind == "limit" and chat.runs.latest(session.id).status == "failed"
    chat.retry(session.id, "gemini")
    await chat.wait(session.id)
    assert chat.runs.latest(session.id).status == "done"


async def test_the_same_tool_call_is_not_repeated_for_ever(chat, clis, tmp_path):
    from backend.app.tools.connectors import Place
    session = chat.store.create_session()
    kept, done, asked = [], {}, [("calculate", {"steps": "1+1"})]
    results = [(await chat._use_tools(session, "gpt", asked, Place(), lambda *a, **k: None, kept, done))[0] for _ in range(3)]
    assert "result" in results[0] and "result" in results[1] and "2 lần" in results[2]["error"]


def test_newer_api_paths(clis, monkeypatch):
    from backend.app.chat import decide

    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        path = f"/api/chat/sessions/{client.post('/api/chat/sessions').json()['id']}"

        def send(**body):
            assert client.post(path + "/messages", json={"targets": ["claude"], **body}).status_code == 202
            return settle()

        def settle():
            for _ in range(200):
                view = client.get(path).json()
                if view["run"]["status"] != "running":
                    return view
                time.sleep(0.05)
            raise AssertionError("still running")

        assert send(text="QUOTA")["messages"][-1]["kind"] == "limit"
        assert client.post(path + "/retry", json={"provider": "gpt"}).status_code == 202
        view = settle()
        assert view["messages"][-1]["author"] == "gpt"
        last = view["messages"][-1]["id"]
        assert [m["id"] for m in client.get(path, params={"since": last}).json()["messages"]] == [last]
        assert client.get(f"{path}/messages/{last}/file", params={"kind": "pdf"}).content[:4] == b"%PDF"
        assert client.get(f"{path}/messages/{last}/file", params={"kind": "docx"}).content[:2] == b"PK"
        assert client.get(f"{path}/messages/{last}/file", params={"kind": "exe"}).status_code == 422
        assert client.get(f"{path}/messages/999999/file", params={"kind": "pdf"}).status_code == 404
        assert client.post(path + "/retry", json={"provider": "gemini"}).status_code == 202  # the error is still in this exchange
        settle()
        assert send(text="QUOTA", backup=True)["messages"][-1]["author"] == "gpt"
        assert {u["provider"]: u["cache"] for u in client.get("/api/chat/usage").json()}["gemini"] is None
        assert len(client.get("/api/chat/templates").json()["fields"]) >= 8
        assert len(client.get("/api/chat/skills/sources").json()["packs"]) >= 8
        assert client.post("/api/chat/skills/starter", json={"packs": ["không có"]}).status_code == 422
        assert client.post(path + "/messages", json={"text": "chào", "targets": ["claude"], "auto": True}).status_code == 202
        settle()

        assert client.put(path + "/work", json={"goal": "Mở quán", "constraints": ["Không vay"]}).status_code == 204
        assert client.get(path).json()["work"]["constraints"] == ["Không vay"]
        assert client.put(path + "/work", json={"steps": [{"text": "x", "status": "sai"}]}).status_code == 422
        plan = {"text": "Tin tuần", "targets": ["claude"], "days": [0], "time": "08:00", "web": True, "backup": True}
        made = client.post(path + "/schedules", json=plan).json()[0]
        assert made["plan"]["backup"] and client.post(path + "/schedules", json={**plan, "days": []}).status_code == 422
        assert not client.patch(f"/api/chat/schedules/{made['id']}", json={"enabled": False}).json()[0]["enabled"]
        assert client.delete(f"/api/chat/schedules/{made['id']}").json() == []

        async def check(key):
            if key != "good-" * 5:
                raise decide.DecideError("Jev không nhận khóa này.")
        monkeypatch.setattr(decide, "check", check)
        assert client.put("/api/chat/connectors/jev", json={"key": "bad-" * 6}).status_code == 409
        assert not client.get("/api/chat/connectors").json()["jev"]
        assert client.put("/api/chat/connectors/jev", json={"key": "good-" * 5}).status_code == 204
        assert client.get("/api/chat/connectors").json()["jev"]
        assert client.delete("/api/chat/connectors/jev").status_code == 204 and not client.get("/api/chat/connectors").json()["jev"]
        assert client.delete(path).status_code == 204


async def test_the_chat_gives_files_without_a_project(chat, clis, tmp_path):
    session = chat.store.create_session()
    call = json.dumps({"name": "../bao gia.docx", "text": "# Báo giá\nMười triệu"}, ensure_ascii=False)
    (tmp_path / "tool.txt").write_text(f'<tool name="file_make">{call}</tool>', encoding="utf-8")
    chat.send(session.id, "TOOL xuất Word", ["claude"], {})
    await chat.wait(session.id)
    reply = chat.store.messages(session.id)[-1]
    assert not reply.error and [f[13:] for f in reply.files] == ["bao gia.docx"]
    assert chat.attachments.path(session.id, reply.files[0]).read_bytes()[:2] == b"PK"
    assert "file_make" in clis("claude")[0]["prompt"]


async def test_a_file_needs_the_right_content(chat, clis):
    from backend.app.tools.connectors import Place, ToolError, call
    with pytest.raises(ToolError):
        await call("file_make", {"name": "a.docx", "text": "x"}, Place())
    place = Place(save=lambda name, data: name)
    for wrong in ({"name": "a.exe", "text": "x"}, {"name": "a.xlsx", "text": "x"}, {"name": "a.pdf"}):
        with pytest.raises(ToolError):
            await call("file_make", wrong, place)
    await call("file_make", {"name": "a.xlsx", "rows": [["Tên", "Giá"], ["Trà", 20000]]}, place)
    await call("file_make", {"name": "a.pptx", "slides": [{"title": "Một", "bullets": ["hai"]}]}, place)
    assert place.made == ["a.xlsx", "a.pptx"]


async def test_the_next_ai_reads_the_work_log(chat, clis, tmp_path):
    session = chat.store.create_session()
    log = json.dumps({"goal": "Mở quán", "steps": [{"text": "Tìm chỗ", "status": "done"}], "next": "Gọi chủ nhà"}, ensure_ascii=False)
    chat.send(session.id, f"ECHO Xong bước một. <work>{log}</work>", ["claude"], {})
    await chat.wait(session.id)
    messages = chat.store.messages(session.id)
    assert messages[-1].text == "Xong bước một." and chat.work.get(session.id).next == "Gọi chủ nhà"
    chat.send(session.id, "Làm tiếp", ["gpt"], {})
    await chat.wait(session.id)
    prompt = clis("codex")[-1]["prompt"]
    assert "Next action: Gọi chủ nhà" in prompt and "[done] Tìm chỗ" in prompt
    (tmp_path / "tool.txt").write_text('<tool name="calculate">{"steps": "2*21"}</tool>', encoding="utf-8")
    chat.send(session.id, "TOOL tính", ["claude"], {})
    await chat.wait(session.id)
    assert chat.work.get(session.id).results[-1].tool == "calculate" and "42" in chat.work.get(session.id).results[-1].result
    await chat.rewind(session.id, messages[0].id)
    assert chat.work.get(session.id).empty


async def test_levels_of_saving(chat, clis, tmp_path):
    session = opened(chat, project(tmp_path, git=True))
    for level, effort in (("save", "medium"), ("balanced", None), ("deep", "high")):
        for name in ("claude", "gpt"):
            chat.send(session.id, "chào", [name], {}, saving=level)
            await chat.wait(session.id)
        claude, gpt = clis("claude")[-1]["args"], clis("codex")[-1]["args"]
        assert (claude[claude.index("--effort") + 1] if "--effort" in claude else None) == effort
        assert (f'model_reasoning_effort="{effort}"' in gpt) == (effort is not None)
    plain = chat.store.create_session()
    chat.send(plain.id, "chào", ["claude"], {"claude": "haiku"})
    await chat.wait(plain.id)
    assert "--effort" not in clis("claude")[-1]["args"]


async def test_saving_sends_approved_work_without_another_run(chat, clis):
    session = chat.store.create_session()
    chat.send(session.id, "Viết bài", ["claude"], {}, squad="general")
    await chat.wait(session.id)
    assert len(clis("claude")) == 4 and chat.store.messages(session.id)[-1].text.startswith("bản 1")
    assert chat.runs.latest(session.id).status == "done"
    history = [c["prompt"] for c in clis("claude")]
    assert "# WORK LOG" in history[2] and "# WORK LOG" not in history[1]


async def test_only_tools_for_files_that_are_there_are_described(chat, clis, tmp_path):
    folder = project(tmp_path, git=True)
    session = opened(chat, folder)
    await ask(chat, session, "chào", "claude")
    assert "word_write" in clis("claude")[-1]["prompt"] and "pdf_read" not in clis("claude")[-1]["prompt"]
    (folder / "a.pdf").write_bytes(b"%PDF")
    await ask(chat, session, "chào", "claude")
    prompt = clis("claude")[-1]["prompt"]
    assert "pdf_read" in prompt and "docs_search" in prompt and "excel_chart" not in prompt


async def test_old_long_messages_are_cut_and_can_be_opened(chat, clis, tmp_path):
    session = chat.store.create_session()
    first = chat.store.add_message(session.id, "claude", "MỞ " + "y" * 3000 + " GIỮA " + "y" * 3000 + " HẾT")
    for n in range(8):
        chat.store.add_message(session.id, "user", f"tin {n}")
    (tmp_path / "tool.txt").write_text(f'<tool name="history_read">{{"id": {first.id}}}</tool>', encoding="utf-8")
    await ask(chat, session, "TOOL đoạn giữa ghi gì?", "claude")
    before, after = (c["prompt"] for c in clis("claude"))
    assert "MỞ" in before and "HẾT" in before and "GIỮA" not in before and "GIỮA" in after


async def test_writing_tools_end_the_turn_without_another_run(chat, clis, tmp_path):
    session = chat.store.create_session()
    call = '<tool name="file_make">{"name": "a.docx", "text": "x"}</tool>'
    for text, runs in ((f"Báo giá đây. {call}", 1), (f"Báo giá đây. {call}<continue/>", 2),
                       ('Đây. <tool name="file_make">{"name": "a.docx"}</tool>', 2), (f'{call}<tool name="calculate">{{"steps": "1+1"}}</tool>', 2)):
        (tmp_path / "tool.txt").write_text(text, encoding="utf-8")
        before = len(clis("claude"))
        reply = (await ask(chat, session, "TOOL", "claude"))[-1]
        assert len(clis("claude")) - before == runs, text
        assert "<" not in reply.text and (runs > 1 or reply.text == "Báo giá đây." and len(reply.files) == 1)


def test_rights_are_said_in_words_each_ai_can_follow(monkeypatch):
    from backend.app.chat import cli
    from backend.app.chat.workspace import scope_rules
    for access in ("read", "edit"):
        place = Workspace(path="/x", access=access)
        gpt, claude = scope_rules(place, provider="gpt"), scope_rules(place, provider="claude")
        assert "Your shell is only for looking" in gpt and "rights you have now" in gpt and "rights you have now" in claude
        assert "Your shell" not in claude
    monkeypatch.setattr(cli.os, "name", "nt")
    for access in ("read", "edit"):
        args = build_args("gpt", "codex", None, access)
        assert 'windows.sandbox="unelevated"' in args and args[args.index("--sandbox") + 1] == "workspace-write"
    assert cli.reads_in_copy("gpt") and not cli.reads_in_copy("claude")
    assert build_args("gpt", "codex", None, "none")[-2] == "read-only"


async def test_rights_can_change_while_a_draft_waits(chat, clis, tmp_path):
    folder = project(tmp_path, git=True)
    session = opened(chat, folder)
    await ask(chat, session, "EDIT", "claude")
    session = chat.store.get_session(session.id)
    assert session.draft
    chat.workspaces.set(session, Workspace(path=str(folder), access="run", commands=["ls"]))
    assert chat.workspaces.get(chat.store.get_session(session.id)).access == "run" and chat.store.get_session(session.id).draft
    with pytest.raises(WorkspaceError):
        chat.workspaces.set(session, None)


async def test_the_app_picks_an_ai_and_says_why(chat, clis):
    session = chat.store.create_session()
    chat.send(session.id, "QUOTA", ["claude"], {})
    await chat.wait(session.id)
    assert chat.store.limited() == {"claude"}
    chat.send(session.id, "chào bạn", ["claude"], {}, auto=True)
    await chat.wait(session.id)
    question, answer = chat.store.messages(session.id)[-2:]
    assert answer.author != "claude" and not answer.error and question.note.startswith("Tự chọn ")
    await ask(chat, session, "chào", "claude")
    assert chat.store.limited() == set()
    args = build_args("claude", "claude", "opus")
    assert args[args.index("--fallback-model") + 1] == "sonnet"


async def test_review_one_file_and_correct_it(chat, clis, tmp_path):
    folder = tmp_path / "duyet"
    folder.mkdir()
    (folder / "a.txt").write_bytes(b"mot\r\nhai\r\n")
    (folder / "hinh.png").write_bytes(b"\x89PNG\0")
    session = chat.store.create_session()
    chat.workspaces.grant(str(folder))
    chat.workspaces.set(session, Workspace(path=str(folder), access="edit"))
    session = chat.store.get_session(session.id)
    draft, _ = await chat.workspaces.open_draft(session)
    session = chat.store.get_session(session.id)
    (Path(draft.path) / "a.txt").write_bytes(b"mot\r\nHAI\r\nba\r\n")
    (Path(draft.path) / "hinh.png").write_bytes(b"\x89PNG\0khac")
    view = await chat.workspaces.view(session)
    assert view.counts["a.txt"] == (2, 1)
    file = await chat.workspaces.file(session, "a.txt")
    assert file.before == "mot\r\nhai\r\n" and file.after.endswith("ba\r\n") and file.editable
    assert not (await chat.workspaces.file(session, "hinh.png")).shown
    saved = await chat.workspaces.save_file(session, "a.txt", "mot\r\nhai\r\nba\r\n", file.hash)
    assert (await chat.workspaces.view(session)).counts["a.txt"] == (1, 0) and (folder / "a.txt").read_bytes() == b"mot\r\nhai\r\n"
    with pytest.raises(WorkspaceError, match="vừa đổi"):
        await chat.workspaces.save_file(session, "a.txt", "x", file.hash)
    assert (await chat.workspaces.file(session, "a.txt")).hash == saved.hash
    for bad in ("../a.txt", ".git/config", "/etc/passwd", ""):
        with pytest.raises((WorkspaceError, DraftError)):
            await chat.workspaces.file(session, bad)


def test_review_page_files_stay_in_their_folder():
    with TestClient(main.app) as client:
        assert client.get("/chat/review.js").status_code == 200
        assert client.get("/chat/code.js").status_code == 200
        loader = client.get("/chat/vendor/monaco/vs/loader.js")
        assert loader.status_code == 200 and "javascript" in loader.headers["content-type"]
        for bad in ("/chat/vendor/..%2f..%2f..%2fpyproject.toml", "/chat/vendor/%2e%2e/shared-chat/index.html", "/chat/vendor/monaco"):
            assert client.get(bad).status_code == 404


async def test_answers_say_how_they_came_about(chat, clis, tmp_path):
    session = opened(chat, project(tmp_path), "run", ["cat a.txt"])
    (tmp_path / "tool.txt").write_text("<run>cat a.txt</run>", encoding="utf-8")
    reply = (await ask(chat, session, "TOOL", "claude"))[-1]
    assert ["Chạy lệnh", "cat a.txt"] in reply.trail["steps"] and reply.trail["seconds"] >= 0
    assert chat.store.messages(session.id)[0].trail is None


async def test_the_app_offers_to_test_changed_code(chat, clis, tmp_path):
    folder = project(tmp_path)
    (folder / "tests").mkdir()
    (folder / "tests" / "test_a.py").write_text("def test_a(): pass\n", encoding="utf-8")
    session = opened(chat, folder, "edit")
    session = chat.store.get_session(session.id)

    def write(prompt, **k):
        (Path(k["cwd"]) / "moi.py").write_text(f"x = {len(prompt)}\n", encoding="utf-8")
        return hub_module.CLIReply(text="Đã sửa.")
    chat.runner.run = lambda provider, prompt, **k: write(prompt, **k)
    reply = (await ask(chat, session, "Sửa mã", "claude"))[-1]
    (action,) = chat.store.actions(session.id)
    assert action.args["command"].endswith("-m pytest -q") and "đề nghị chạy kiểm thử" in reply.note
    await chat.answer_action(session.id, action.id, False)
    await ask(chat, session, "Sửa tiếp mã", "claude")
    assert not chat.store.actions(session.id)  # a refusal is not asked again


def test_which_tests_belong_to_a_change(tmp_path):
    from backend.app.chat.project import tests as found

    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text('{"scripts": {"test": "vitest run"}}', encoding="utf-8")
    assert found(tmp_path, ["web/a.ts"]) == "cd web && npm test" and found(tmp_path, ["web/a.css", "ghi chú.md"]) == ""
    assert found(tmp_path, ["a.py"]) == ""
    (tmp_path / "web" / "package.json").write_text('{"scripts": {"test": "echo \\"Error: no test specified\\""}}', encoding="utf-8")
    assert found(tmp_path, ["web/a.ts"]) == ""


async def test_goes_on_until_the_work_is_done(chat, clis, tmp_path):
    session = opened(chat, project(tmp_path), "edit")
    replies = iter(['Xong phần 1.<work>{"steps": [{"text": "một", "status": "done"}, {"text": "hai"}], "next": "làm phần hai"}</work>',
                    'Xong phần 2.<work>{"steps": [{"text": "một", "status": "done"}, {"text": "hai", "status": "done"}], "next": ""}</work>'])
    chat.runner.run = lambda provider, prompt, **k: hub_module.CLIReply(text=next(replies))
    chat.send(session.id, "Xây dựng và tích hợp cả hai phần", ["claude"], {}, through=True)
    await chat.wait(session.id)
    messages = chat.store.messages(session.id)
    assert [m.kind for m in messages if m.author == "user"] == ["", "auto"] and messages[-1].text == "Xong phần 2."
    chat.runner.run = lambda provider, prompt, **k: hub_module.CLIReply(text='Chưa được.<work>{"next": "thử lại"}</work>')
    count = len(messages)
    chat.send(session.id, "làm phần ba", ["claude"], {}, through=True)
    await chat.wait(session.id)
    assert len(chat.store.messages(session.id)) == count + 4  # sent on once, and stopped as nothing had changed
    chat.send(session.id, "thôi", ["claude"], {})
    await chat.wait(session.id)
    assert len(chat.store.messages(session.id)) == count + 6


async def test_a_question_comes_with_answers_to_click(chat, clis):
    session = chat.store.create_session()
    text = 'Có hai cách.\n<ask>{"question": "Bạn chọn cách nào?", "options": ["Nhanh", "Kỹ", "Kỹ", ""]}</ask>'
    chat.runner.run = lambda provider, prompt, *a, **k: hub_module.CLIReply(text=text)
    reply = (await ask(chat, session, "làm sao đây", "claude"))[-1]
    assert reply.text == "Có hai cách.\n\nBạn chọn cách nào?" and reply.trail["options"] == ["Nhanh", "Kỹ"]
    assert hub_module.split_ask("x <ask>hỏng</ask>") == ("x", []) and "<ask>" in hub_module.split_ask("`<ask>{}</ask>`")[0]


async def test_rough_words_become_a_request(chat, clis):
    session = chat.store.create_session()
    await ask(chat, session, "Viết hàm chia tiền", "claude")
    assert "xin chào" in await chat.clarify(session.id, "claude", "thêm test")
    prompt = clis("claude")[-1]["prompt"]
    assert "Viết hàm chia tiền" in prompt and prompt.endswith("# DRAFT\nthêm test") and len(chat.store.messages(session.id)) == 2


async def test_gemini_goes_on_after_its_shell_was_refused(chat, clis):
    session = chat.store.create_session()
    reply = (await ask(chat, session, "SHELL", "gemini"))[-1]
    first, second = clis("agy")
    assert reply.text.startswith("xin chào từ agy") and not reply.error
    assert "NOTE FROM THE APP" not in first["prompt"] and "the command permission" in second["prompt"]
    assert not any("skip-permissions" in a for call in (first, second) for a in call["args"])  # never lets it run everything
    reply = (await ask(chat, session, "SHELL LUÔN", "gemini"))[-1]
    assert reply.error and "giao việc này cho Claude hay GPT" in reply.text and len(clis("agy")) == 4  # tries once more, not for ever


async def test_a_page_waits_for_the_next_change_instead_of_asking_again(chat, clis):
    session = chat.store.create_session()
    began = time.monotonic()
    await chat.changed(chat.beat, 0.2)
    assert time.monotonic() - began >= 0.19  # nothing happened: the wait runs out

    async def later():
        await asyncio.sleep(0.05)
        chat.touch()

    beat, waiters = chat.beat, []
    waiters = [asyncio.create_task(chat.changed(beat, 5)) for _ in range(3)]
    began = time.monotonic()
    await asyncio.gather(later(), *waiters)
    assert time.monotonic() - began < 2 and chat.beat == beat + 1
    await chat.changed(beat, 5)  # already behind: no wait at all
    assert time.monotonic() - began < 2

    beat = chat.beat
    chat.send(session.id, "chào", ["claude"], {})
    await chat.wait(session.id)
    assert chat.beat > beat


def test_start_page_lists_what_to_go_on_with(clis):
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=HEADERS) as client:
        made = client.post("/api/chat/sessions").json()["id"]
        shown = client.get("/api/chat/home").json()
        first = shown["recent"][0]
        assert (first["id"], first["busy"], first["draft"], first["project"]) == (made, False, False, "") and len(shown["recent"]) <= 8
        assert [u["provider"] for u in shown["usage"]] == ["claude", "gpt", "gemini"]
        assert client.get(f"/api/chat/sessions/{made}?beat=0").json()["beat"] >= 0  # nobody is answering: no wait


@pytest.mark.parametrize("provider,name", [("claude", "claude"), ("gpt", "codex"), ("gemini", "agy")])
async def test_tool_results_go_into_the_same_conversation(chat, clis, tmp_path, provider, name):
    (tmp_path / "tool.txt").write_text('<tool name="calculate">{"steps": "2*21"}</tool>', encoding="utf-8")
    session = chat.store.create_session()
    chat.attachments.save(session.id, "a.txt", b"x")
    messages = await ask(chat, session, "TOOL tính giúp", provider)
    first, second = clis(name)
    assert messages[-1].text == f"xin chào từ {name}" and not messages[-1].error
    assert "TOOL tính giúp" in first["prompt"] and "42" in second["prompt"]
    assert second["prompt"].startswith("# RESULTS") and len(second["prompt"]) < 400 < len(first["prompt"])
    flag = {"claude": "--resume", "gpt": "resume", "gemini": "--conversation"}[provider]
    assert flag in second["args"] and flag not in first["args"]


async def test_a_lost_conversation_starts_again_with_everything(chat, clis, tmp_path, monkeypatch):
    (tmp_path / "tool.txt").write_text('<tool name="calculate">{"steps": "2*21"}</tool>', encoding="utf-8")
    session = chat.store.create_session()
    chat.attachments.save(session.id, "a.txt", b"x")
    use = chat._use_tools

    async def then_lose(*args):
        for file in tmp_path.glob("talk-*"):
            file.unlink()
        return await use(*args)

    monkeypatch.setattr(chat, "_use_tools", then_lose)
    messages = await ask(chat, session, "TOOL tính giúp", "claude")
    first, lost, again = clis("claude")
    assert messages[-1].text == "xin chào từ claude" and not messages[-1].error
    assert "--resume" in lost["args"] and "--resume" not in again["args"]
    assert "TOOL tính giúp" in again["prompt"] and "42" in again["prompt"]


def test_kept_conversations_are_removed(tmp_path, monkeypatch):
    from backend.app.chat.cli import Talk
    talk = Talk("0199a213-81c0-7800-8aa1-bbab2a035a53")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    mine = [tmp_path / "claude/projects/-du-an" / f"{talk.id}.jsonl", tmp_path / f"codex/sessions/{talk.began:%Y/%m/%d}/rollout-x-{talk.id}.jsonl"]
    others = [mine[0].with_name("khac.jsonl"), mine[1].with_name("rollout-x-khac.jsonl")]
    for file in mine + others:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("{}")
    for provider in ("claude", "gpt", "gemini"):
        CLIRunner.forget(provider, talk)
        CLIRunner.forget(provider, Talk())
        CLIRunner.forget(provider, Talk("*"))
    assert not any(f.exists() for f in mine) and all(f.exists() for f in others)
