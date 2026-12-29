"""The Python half of run.bat, with installers replaced by fakes."""
import json
import os
from pathlib import Path

import pytest

SOURCE = (Path(__file__).parents[1] / "run.bat").read_text(encoding="utf-8")


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    code = SOURCE.split("\n# PYTHON_LAUNCHER\n", 1)[1]
    assert code.rstrip().endswith("sys.exit(main())")
    space = {"__name__": "launcher"}
    exec(compile(code.rstrip().removesuffix("sys.exit(main())"), "run.bat launcher", "exec"), space)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    for _, override, _ in space["CLIS"].values():
        monkeypatch.delenv(override, raising=False)
    space["LOCAL"].mkdir()
    space["calls"], space["refuse"] = [], set()

    def run(command):
        """Installing something puts its command on PATH."""
        space["calls"].append(command[-1])
        made = {"OpenJS.NodeJS.LTS": "node", "Git.Git": "git", "@openai/codex": "codex"}.get(
            command[-1], "claude" if "claude.ai" in command[-1] else "agy")
        if made in space["refuse"]:
            return False
        put(tmp_path, made)
        return True

    space["install"] = run
    return space


def put(folder, name, output="v22.1.0"):
    if os.name == "nt":
        pytest.skip("fake programs are POSIX scripts")
    (folder / name).write_text(f"#!/bin/sh\necho {output}\n")
    (folder / name).chmod(0o755)


def test_installs_everything_once(launcher, capsys):
    launcher["setup"]()
    assert [c.split(" ")[-3] if "irm" in c else c for c in launcher["calls"]] == [
        "OpenJS.NodeJS.LTS", "Git.Git", "https://claude.ai/install.ps1", "@openai/codex",
        "https://antigravity.google/cli/install.ps1"]
    assert "Gemini (Antigravity): đã cài." in capsys.readouterr().out
    launcher["calls"].clear()
    launcher["setup"]()
    assert launcher["calls"] == []


def test_declining_is_remembered(launcher, tmp_path):
    put(tmp_path, "node")
    put(tmp_path, "git")
    launcher["declined"] = lambda: True
    launcher["setup"]()
    launcher["declined"] = lambda: False
    launcher["setup"]()
    assert launcher["calls"] == [] and launcher["SKIP_CLIS"].exists()


def test_old_node_stops_with_help_but_git_and_clis_do_not(launcher, tmp_path, capsys):
    put(tmp_path, "node", "v18.0.0")
    launcher["refuse"].add("node")
    with pytest.raises(RuntimeError, match="nodejs.org"):
        launcher["setup"]()
    put(tmp_path, "node")
    launcher["refuse"] = {"git", "claude"}
    launcher["setup"]()
    out = capsys.readouterr().out
    assert "chưa sửa được dự án Git" in out and "Claude: chưa cài được" in out and "GPT (Codex): đã cài." in out


def test_sign_in_page_opens_only_when_nobody_is_signed_in(launcher, monkeypatch, capsys):
    from io import BytesIO
    accounts = [{"id": "claude", "installed": True, "signed_in": False}, {"id": "gpt", "installed": False, "signed_in": False}]
    launcher["urlopen"] = lambda request, timeout: BytesIO(json.dumps(accounts).encode())
    assert launcher["show_sign_ins"]("http://x") is False
    assert "Claude: chưa đăng nhập" in capsys.readouterr().out
    accounts[0]["signed_in"] = True
    assert launcher["show_sign_ins"]("http://x") is True


def test_batch_half_is_plain_ascii():
    # cmd.exe reads this half in the console's code page
    SOURCE.split("# PYTHON_LAUNCHER", 1)[0].encode("ascii")


@pytest.mark.parametrize("browser, wanted, window", [
    (r"C:/Program Files/Google/Chrome/Application/chrome.exe", None, True),
    (r"C:/Program Files/CocCoc/Browser/Application/browser.exe", None, True),
    (r"C:/Program Files/Mozilla Firefox/firefox.exe", None, False),
    (r"C:/Program Files/Google/Chrome/Application/chrome.exe", "tab", False),
    (None, None, False)])
def test_opens_a_window_of_its_own_in_the_default_browser(launcher, monkeypatch, browser, wanted, window):
    started, opened = [], []
    monkeypatch.setattr(launcher["subprocess"], "Popen", lambda command, **_: started.append(command))
    monkeypatch.setattr(launcher["webbrowser"], "open", opened.append)
    monkeypatch.delenv("AI_OFFICE_WINDOW", raising=False)
    if wanted:
        monkeypatch.setenv("AI_OFFICE_WINDOW", wanted)
    launcher["default_browser"] = lambda: browser
    launcher["open_window"]("http://x/")
    assert (started, opened) == (([[browser, "--app=http://x/"]], []) if window else ([], ["http://x/"]))


def test_prefers_the_installed_app(launcher, monkeypatch, tmp_path):
    menu = tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Ứng dụng Chrome"
    menu.mkdir(parents=True)
    (menu / "AI Office cua toi.lnk").write_bytes("C:/x/run.bat".encode("utf-16-le"))  # made by hand: starting it would loop
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(launcher["os"], "name", "nt")
    launcher["Path"] = type(tmp_path)
    assert launcher["installed_app"]("http://127.0.0.1:8080/workflow-lab/") is None
    (menu / "AI Office.lnk").write_bytes("msedge_proxy.exe --app-id=abc".encode("utf-16-le"))
    assert launcher["installed_app"]("http://127.0.0.1:8080/workflow-lab/").name == "AI Office.lnk"
    assert launcher["installed_app"]("http://127.0.0.1:9000/workflow-lab/") is None


def test_offers_to_install_once(launcher, monkeypatch, tmp_path):
    started, opened = [], []
    monkeypatch.setattr(launcher["subprocess"], "Popen", lambda command, **_: started.append(command))
    monkeypatch.setattr(launcher["webbrowser"], "open", opened.append)
    monkeypatch.delenv("AI_OFFICE_WINDOW", raising=False)
    launcher["LOCAL"] = tmp_path / ".ai-office"
    launcher["default_browser"] = lambda: "C:/x/msedge.exe"
    url = "http://127.0.0.1:8080/workflow-lab/"
    launcher["open_window"](url + "#accounts")  # signing in comes first
    launcher["open_window"](url)
    launcher["open_window"](url)
    assert opened == [url + "?install=1"] and [c[1] for c in started] == [f"--app={url}#accounts", f"--app={url}"]


def test_hidden_start_never_asks_and_wants_the_setup_window_without_node(launcher, monkeypatch):
    monkeypatch.setenv("AI_OFFICE_HIDDEN", "1")
    monkeypatch.setitem(launcher, "already_running", lambda *a: False)
    monkeypatch.setitem(launcher, "available_port", lambda port: None)
    monkeypatch.setitem(launcher, "refresh_path", lambda: None)
    monkeypatch.setitem(launcher, "node_ready", lambda: False)
    assert launcher["main"]() == 3 and launcher["calls"] == []


def test_opening_again_only_opens_the_window(launcher, monkeypatch):
    opened = []
    monkeypatch.setitem(launcher, "open_window", opened.append)
    monkeypatch.setitem(launcher, "already_running", lambda *a: True)
    monkeypatch.setenv("AI_OFFICE_OPEN_ONLY", "1")
    monkeypatch.setenv("AI_OFFICE_PAGE", "#accounts")
    monkeypatch.delenv("AI_OFFICE_NO_BROWSER", raising=False)
    assert launcher["main"]() == 0 and opened == ["http://127.0.0.1:8080/workflow-lab/#accounts"]
    monkeypatch.setitem(launcher, "already_running", lambda *a: False)
    assert launcher["main"]() == 1  # it does not start a second one


def test_closing_the_input_stops_like_ctrl_c(launcher, monkeypatch):
    import signal
    sent = []
    monkeypatch.setattr(launcher["os"], "read", lambda *a: b"")
    monkeypatch.setattr(launcher["os"], "kill", lambda *a: sent.append(a))
    monkeypatch.setattr(signal, "raise_signal", sent.append)
    launcher["stop_with_parent"]()
    assert len(sent) == 1
