import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.chat import hub as hub_module
from backend.app.chat.cli import CLIError, CLIRunner, build_args, encode_prompt, parse_output
from backend.app.chat.hub import ChatHub, build_prompt, split_memories
from backend.app.chat.mcp_server import call_tool
from backend.app.chat.store import MAX_PINNED, ChatStore, PinLimitError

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
raw = sys.stdin.buffer.read().decode("utf-8")
prompt = json.loads(raw)["message"]["content"] if name == "agy" else raw
with open(os.path.join({log!r}, name + ".jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({{"args": sys.argv[1:], "prompt": prompt, "cwd": os.getcwd(),
                        "keys": [k for k in os.environ if k.endswith("API_KEY")]}}) + "\\n")
ask = prompt.rsplit("# NEWEST USER MESSAGE", 1)[-1].rsplit("# INPUT", 1)[-1]
if "SLOW" in ask: time.sleep(30)
fail = "LOGOUT" in ask and name == "codex"
if prompt.startswith("Decide what"):
    print(json.dumps({{"type": "result", "result": 'Đây: {{"task": "viết quảng cáo", "skills": [2, 99]}}'}})); sys.exit()
text = "SUMMARY" if prompt.startswith("Summarize") else "xin chào từ " + name
if "ECHO" in ask: text = ask.split("ECHO ", 1)[1].strip()
if "NHỚ" in ask and name == "claude": text += "\\n<memory>Người dùng thích Python</memory>"
if "matching this schema" in prompt: text = '```json\\n{{"title": "từ ' + name + '"}}\\n```'
if name == "claude":
    print(json.dumps({{"type": "result", "is_error": False, "result": text}}))
elif name == "codex":
    print(json.dumps({{"type": "thread.started"}}))
    if fail: print("Error: Not logged in.", file=sys.stderr); sys.exit(1)
    print(json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": text}}}}))
else:
    print(json.dumps({{"event": "init"}}))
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


async def test_long_history_is_summarized_once(chat, clis, monkeypatch):
    monkeypatch.setattr(hub_module, "HISTORY_CHARS", 2000)
    session = chat.store.create_session()
    for n in range(20):
        chat.store.add_message(session.id, "user", f"tin {n} " + "x" * 200)
    await ask(chat, session, "Hỏi tiếp", "claude")
    summary, answer = clis("claude")
    assert "tin 0 " in summary["prompt"]
    assert "# SUMMARY OF EARLIER MESSAGES\nSUMMARY" in answer["prompt"]
    assert "tin 0 " not in answer["prompt"] and "tin 19 " in answer["prompt"]
    await ask(chat, session, "Nữa", "claude")
    assert len(clis("claude")) == 3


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
        store.add_memory(f"Ghi chú số {n}", "user")
    prompt = _prompt(store, "Viết email cho khách")
    assert "pinned] Luôn trả lời ngắn gọn" in prompt and "Sao Mai" in prompt and "Ghi chú số 59" in prompt
    assert "Ghi chú số 5\n" not in prompt and "(50 more entries" in prompt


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
    assert "Tên dự án là Sao Mai" in prompt and 50_000 < len(prompt) < 70_000
    question = next(m for m in messages if m.text == "Điều khoản phạt?")
    assert "1 tin dài" in question.note and question.note not in prompt
    assert all(not m.note for m in messages if m.id != question.id)


async def test_summary_is_announced(chat, clis, monkeypatch):
    monkeypatch.setattr(hub_module, "HISTORY_CHARS", 2000)
    session = chat.store.create_session()
    for n in range(20):
        chat.store.add_message(session.id, "user", f"tin {n} " + "x" * 200)
    messages = await ask(chat, session, "Hỏi tiếp", "claude")
    assert "tóm tắt" in messages[-2].note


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
