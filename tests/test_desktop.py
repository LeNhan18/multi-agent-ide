"""Work inside an app through Freefall: which command is run, and what the user reads when it fails."""
import os
import subprocess
import sys

import pytest

from backend.app.tools import desktop
from tests.test_shared_chat import ask, chat, clis  # noqa: F401  (fixtures)


@pytest.fixture
def freefall(monkeypatch, tmp_path):
    """Stands in for Freefall's client: records its command and answers as told."""
    seen, answer = [], {"code": 0, "out": "opened\ntyped 5 chars", "err": ""}
    real = subprocess.run

    def run(command, **k):
        if command[0] != "freefall":
            return real(command, **k)
        seen.append((command, k["env"]))
        return subprocess.CompletedProcess(command, answer["code"], answer["out"].encode(), answer["err"].encode())
    monkeypatch.setattr(desktop, "client", lambda: "freefall")
    monkeypatch.setattr(desktop.subprocess, "run", run)
    return seen, answer


def test_one_app_and_never_a_yes_in_the_users_name(freefall):
    seen, _ = freefall
    assert "đã làm xong trong notepad" in desktop.work("notepad.exe", "Type\nhello", "chatgpt")
    command, env = seen[0]
    assert command[1:5] == ["--mode", "background", "--private", "notepad"] and command[command.index("--text") + 1] == "Type hello"
    assert "--yes" not in command and env["FREEFALL_PROVIDER"] == "chatgpt:"
    desktop.work("EXCEL", "x", "own")
    assert seen[1][1].get("FREEFALL_PROVIDER") == os.environ.get("FREEFALL_PROVIDER")
    for app in ("--yes", "a;b", "", "../x"):
        with pytest.raises(desktop.DesktopError):
            desktop.work(app, "x", "own")


def test_the_consent_window_shares_one_app_and_leaves_the_answer_to_the_user(monkeypatch):
    opened = []
    monkeypatch.setattr(desktop, "client", lambda: "freefall")
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    monkeypatch.setattr(desktop.subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda command, **k: opened.append(command))
    desktop.ask_consent("chatgpt")
    assert opened[0][opened[0].index("--private") + 1] == "notepad" and "--yes" not in opened[0]  # without it the whole screen goes out


@pytest.mark.parametrize(("code", "err", "says", "sure"), [
    (1, "error: no screen sent: this run needs an answer (no terminal). Run it in a terminal, or add --yes", "Mở cửa sổ đồng ý", True),
    (3, "error: another Freefall", "đang mở sẵn", True), (1, "error: missing_key: OPENROUTER_API_KEY", "chưa có model", True),
    (2, "no window of notepad; visible windows: ...", "mở ứng dụng đó trước", True), (1, "error: timed out before the task ended", "dừng lại", False)])
def test_trouble_is_said_plainly(freefall, code, err, says, sure):
    freefall[1].update(code=code, err=err)
    with pytest.raises(desktop.DesktopError, match=says) as trouble:
        desktop.work("notepad", "x", "own")
    assert trouble.value.sure is sure


async def test_the_chat_asks_before_every_task(chat, clis, tmp_path, freefall, monkeypatch):  # noqa: F811
    from backend.app.tools import connectors

    monkeypatch.setattr(connectors, "default_db_path", lambda: chat.store.path)
    (tmp_path / "tool.txt").write_text('<tool name="computer_use">{"app": "notepad", "task": "type hello"}</tool>', encoding="utf-8")
    session = chat.store.create_session()
    await ask(chat, session, "TOOL", "claude")
    assert "computer_use" not in clis("claude")[0]["prompt"] and not chat.store.actions(session.id)
    chat.keys.set("freefall", "chatgpt")
    await ask(chat, session, "TOOL", "claude")
    (action,) = chat.store.actions(session.id)
    assert "computer_use" in clis("claude")[-1]["prompt"] and not freefall[0]
    await chat.answer_action(session.id, action.id, True)
    assert len(freefall[0]) == 1 and "đã làm xong" in chat.store.messages(session.id)[-1].text
    await ask(chat, session, "TOOL", "claude")
    freefall[1].update(code=1, err="error: the brain stopped the task")
    await chat.answer_action(session.id, chat.store.actions(session.id)[0].id, True)
    assert "Không chắc đã làm tới đâu" in chat.store.messages(session.id)[-1].text and not chat.store.actions(session.id)  # not run twice


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folders")
def test_finds_an_install_that_path_does_not_know(monkeypatch, tmp_path):
    program = tmp_path / "Freefall" / "bin" / "freefall-windows.exe"
    program.parent.mkdir(parents=True)
    program.touch()
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.setenv("PATH", "")
    assert desktop.client() == str(program)
