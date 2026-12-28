import asyncio
import json
import os
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.chat import hub as hub_module
from backend.app.chat.cli import CLIError, CLIRunner, build_args, encode_prompt, parse_output
from backend.app.chat.hub import ChatHub, build_prompt, split_memories
from backend.app.chat.store import ChatStore

HEADERS = {"X-AI-Office": "1"}

# Speaks each CLI's real output format; behaviour is chosen by words in the newest user message.
FAKE = '''#!{python}
import json, os, sys, time
name = os.path.basename(sys.argv[0])
raw = sys.stdin.buffer.read().decode("utf-8")
prompt = json.loads(raw)["message"]["content"] if name == "agy" else raw
with open(os.path.join({log!r}, name + ".jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({{"args": sys.argv[1:], "prompt": prompt, "cwd": os.getcwd(),
                        "keys": [k for k in os.environ if k.endswith("API_KEY")]}}) + "\\n")
ask = prompt.rsplit("# NEWEST USER MESSAGE", 1)[-1]
if "SLOW" in ask: time.sleep(30)
fail = "LOGOUT" in ask and name == "codex"
text = "SUMMARY" if prompt.startswith("Summarize") else "xin chào từ " + name
if "NHỚ" in ask and name == "claude": text += "\\n<memory>Người dùng thích Python</memory>"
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
    assert "- Người dùng thích Python" in clis("agy")[0]["prompt"]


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
    assert split_memories("Chào\n<memory> a </memory><memory></memory>") == ("Chào", ["a"])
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
        assert client.delete(path).status_code == 204 and client.get(path).status_code == 404
        assert "Chat chung" in client.get("/chat").text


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
    assert set(replies) == {1, 2, 3, 4, 5, 6} and len(replies[2]["tools"]) == 3
    assert "Dùng PostgreSQL" in replies[4]["content"][0]["text"]
    assert "Ra mắt tháng 3" in replies[5]["content"][0]["text"]
    assert replies[6]["isError"]
    assert store.list_memories()[0].source == "codex"
