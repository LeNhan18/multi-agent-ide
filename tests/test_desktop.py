"""What the desktop app adds: installing an AI from the page, the folder dialog of the app, and ending with it."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from backend.app.chat import cli, workspace

ROOT = Path(__file__).parents[1]


def finished(runner, provider="gpt"):
    until = time.monotonic() + 20
    while (state := runner.login_status(provider)).installing and time.monotonic() < until:
        time.sleep(0.05)
    return state


@pytest.fixture
def nothing_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "executable", lambda provider: None)
    monkeypatch.setattr(cli, "refresh_path", lambda: None)
    return cli.CLIRunner(tmp_path / "work")


def test_failed_installation_says_why(nothing_installed, monkeypatch):
    monkeypatch.setitem(cli.INSTALL, "gpt", [sys.executable, "-c", "print('\\x1b[31mno network\\x1b[0m'); raise SystemExit(3)"])
    assert nothing_installed.login_status("gpt").problem == ""
    nothing_installed.start_install("gpt")
    state = finished(nothing_installed)
    assert not state.installed and state.problem == "no network"
    assert nothing_installed.login_status("claude").problem == ""


def test_installation_runs_once_at_a_time(nothing_installed, monkeypatch, tmp_path):
    seen = tmp_path / "seen"
    monkeypatch.setitem(cli.INSTALL, "gpt", [sys.executable, "-c", f"import time; open({str(seen)!r}, 'a').write('x'); time.sleep(0.6)"])
    nothing_installed.start_install("gpt")
    nothing_installed.start_install("gpt")
    assert nothing_installed.login_status("gpt").installing
    finished(nothing_installed)
    assert seen.read_text() == "x"


def test_folder_dialog_of_the_app(monkeypatch):
    class App(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(200 if self.headers["X-Key"] == "k" else 403)
            self.end_headers()
            self.wfile.write("/home/nhân/dự án".encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("AI_OFFICE_PICKER", f"{server.server_port} k")
    assert workspace.pick_folder() == "/home/nhân/dự án"
    server.shutdown()
    assert "AI_OFFICE_PICKER" in cli._OWN_ENV  # the AIs get no way to open dialogs


def test_backend_ends_with_the_app(tmp_path):
    fake = tmp_path / "uvicorn.py"
    fake.write_text("import time\nclass Config:\n    def __init__(self, *a, **k): pass\nclass Server:\n    should_exit = False\n    def __init__(self, c): pass\n"
                    "    def run(self):\n        print('up', flush=True)\n        while not self.should_exit: time.sleep(.02)\n")
    code = f"import sys, runpy; sys.path.insert(0, {str(tmp_path)!r}); sys.argv = ['desktop.py', '1']; runpy.run_path({str(ROOT / 'backend/desktop.py')!r}, run_name='__main__')"
    child = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert child.stdout.readline().strip() == b"up"
    assert child.poll() is None
    child.stdin.close()
    assert child.wait(10) == 0


def test_office_tools_exist():
    tools = json.loads((ROOT / "config/office-tools.json").read_text("utf-8"))
    source = "".join(p.read_text("utf-8") for p in (ROOT / "backend/app").rglob("*.py"))
    for entry in tools.values():
        assert all(name in source or name.split("_")[0] in source for name in entry["tools"])
