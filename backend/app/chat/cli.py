"""Run the official Claude Code, Codex and Antigravity CLIs with the user's own sign-in.

The CLIs are unmodified and handle their own login; this module never reads their tokens.
API-key variables are removed from the child environment so a run uses the signed-in plan and
cannot bill an API account by accident. Prompts go through stdin, never the command line.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

Provider = Literal["claude", "gpt", "gemini"]
PROVIDERS: tuple[Provider, ...] = ("claude", "gpt", "gemini")

COMMANDS: dict[Provider, str] = {"claude": "claude", "gpt": "codex", "gemini": "agy"}
LOGIN_HINT: dict[Provider, str] = {
    "claude": "Đăng nhập trong mục Kết nối, hoặc chạy `claude auth login`.",
    "gpt": "Đăng nhập trong mục Kết nối, hoặc chạy `codex login`.",
    "gemini": "Đăng nhập trong mục Kết nối, hoặc chạy `agy login`.",
}
LOGIN: dict[Provider, list[str]] = {"claude": ["auth", "login"], "gpt": ["login"], "gemini": ["login"]}
LOGOUT: dict[Provider, list[str]] = {"claude": ["auth", "logout"], "gpt": ["logout"], "gemini": ["logout"]}
STATUS: dict[Provider, list[str]] = {
    "claude": ["auth", "status", "--json"], "gpt": ["login", "status"], "gemini": ["login", "--status"]}
_API_ENV = {
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTIGRAVITY_API_KEY",
}
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class CLIError(RuntimeError):
    """A CLI run that gave no usable answer; the message is shown to the user."""

    needs_login = False


class Login(BaseModel):
    id: Provider
    installed: bool
    signed_in: bool = False
    email: str = ""


class CLIReply(BaseModel):
    text: str


def executable(provider: Provider) -> str | None:
    """Path from AI_OFFICE_<CLAUDE|CODEX|AGY>_BIN, or the command on PATH."""
    command = COMMANDS[provider]
    return shutil.which(os.environ.get(f"AI_OFFICE_{command.upper()}_BIN") or command)


def build_args(provider: Provider, exe: str, model: str | None = None) -> list[str]:
    if model and not _MODEL.fullmatch(model):
        raise CLIError(f"Tên model không hợp lệ: {model}")
    if provider == "claude":
        # No --bare here: bare mode ignores the subscription login.
        args = [exe, "-p", "--output-format", "json", "--tools", "", "--strict-mcp-config",
                "--no-session-persistence", "--system-prompt", "You are a helpful assistant in a shared group chat."]
    elif provider == "gpt":
        args = [exe, "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config",
                "--sandbox", "read-only"]
    else:
        args = [exe, "--input-format", "stream-json", "--output-format", "stream-json", "--sandbox"]
    if model:
        args += ["--model", model]
    return [*args, "-"] if provider == "gpt" else args


def encode_prompt(provider: Provider, prompt: str) -> bytes:
    if provider == "gemini":
        return (json.dumps({"event": "user", "message": {"content": prompt}}) + "\n").encode()
    return prompt.encode("utf-8")


def _json_lines(stdout: str) -> list[dict]:
    events = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def parse_output(provider: Provider, stdout: str) -> str:
    """Final answer text, or CLIError with the CLI's own message."""
    events = _json_lines(stdout)
    text, error = "", ""
    if provider == "claude":
        result = next((e for e in reversed(events) if e.get("type") == "result"), {})
        text = str(result.get("result") or "")
        if result.get("is_error"):
            text, error = "", text or "Claude Code báo lỗi."
    elif provider == "gpt":
        for event in events:
            item = event.get("item") or {}
            if event.get("type") == "item.completed" and item.get("type") == "agent_message":
                text = str(item.get("text") or "")
            elif event.get("type") == "turn.failed":
                text, error = "", str((event.get("error") or {}).get("message") or "Codex báo lỗi.")
            elif event.get("type") == "error":
                error = str(event.get("message") or "")
    else:
        result = next((e.get("result") or {} for e in reversed(events) if e.get("event") == "result"), {})
        text = str(result.get("response") or "")
        if result.get("status") != "SUCCESS":
            failure = result.get("error")
            text, error = "", str(failure or "Antigravity CLI không trả về kết quả.")
    if not text.strip():
        raise CLIError(error)
    return text.strip()


class CLIRunner:
    """Starts CLI processes in an empty folder, away from the user's projects."""

    def __init__(self, workdir: str | Path, timeout_s: float = 300) -> None:
        self.workdir = Path(workdir)
        self.timeout_s = timeout_s
        self._lock = threading.Lock()
        self._running: dict[str, set[subprocess.Popen]] = {}
        self._cancelled: set[str] = set()
        self._logins: dict[Provider, subprocess.Popen] = {}

    # ---------------------------------------------------------------- sign-in
    def _command(self, provider: Provider, args: list[str]) -> tuple[list[str], dict]:
        exe = executable(provider)
        if not exe:
            raise CLIError(f"Chưa tìm thấy lệnh `{COMMANDS[provider]}`. Hãy cài CLI rồi mở lại ứng dụng.")
        self.workdir.mkdir(parents=True, exist_ok=True)
        # Without API keys, so the answer is about the plan sign-in.
        env = {k: v for k, v in os.environ.items() if k.upper() not in _API_ENV}
        return [exe, *args], {"cwd": self.workdir, "env": env}

    def _short(self, provider: Provider, args: list[str]) -> subprocess.CompletedProcess:
        command, options = self._command(provider, args)
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=20, **options)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CLIError(f"`{COMMANDS[provider]}` không phản hồi.") from exc

    def login_status(self, provider: Provider) -> Login:
        """Ask the CLI itself; its credential files are never opened."""
        if not executable(provider):
            return Login(id=provider, installed=False)
        try:
            result = self._short(provider, STATUS[provider])
        except CLIError:
            return Login(id=provider, installed=True)
        email = ""
        if provider == "claude":
            try:
                email = str(json.loads(result.stdout).get("email") or "")[:200]
            except (ValueError, AttributeError):
                email = ""
        return Login(id=provider, installed=True, signed_in=result.returncode == 0, email=email)

    def start_login(self, provider: Provider) -> None:
        """Open the vendor's own sign-in. It finishes in the browser and the CLI keeps the credentials."""
        command, options = self._command(provider, LOGIN[provider])
        if os.name == "nt":
            # A visible console: the CLI may ask for a code when the browser cannot return to it.
            options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
        else:
            options |= {"start_new_session": True, "stdin": subprocess.DEVNULL,
                        "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        with self._lock:
            if previous := self._logins.pop(provider, None):
                self._kill(previous)  # an abandoned attempt still holds its callback port
            try:
                self._logins[provider] = subprocess.Popen(command, **options)
            except OSError as exc:
                raise CLIError(f"Không chạy được `{COMMANDS[provider]}`: {exc}") from exc

    def logout(self, provider: Provider) -> None:
        if self._short(provider, LOGOUT[provider]).returncode:
            raise CLIError("CLI chưa đăng xuất được. Hãy thử lại.")

    def close(self) -> None:
        with self._lock:
            for process in self._logins.values():
                self._kill(process)
            self._logins.clear()

    def begin(self, group: str) -> None:
        """Forget an earlier cancel of this group."""
        with self._lock:
            self._cancelled.discard(group)
            if not self._running.get(group):
                self._running.pop(group, None)

    def run(self, provider: Provider, prompt: str, model: str | None = None, group: str = "") -> CLIReply:
        """Blocking; call it from a worker thread. Threads also avoid the Windows event-loop limits on subprocesses."""
        exe = executable(provider)
        if not exe:
            raise CLIError(f"Chưa tìm thấy lệnh `{COMMANDS[provider]}`. Hãy cài CLI rồi mở lại ứng dụng.")
        args = build_args(provider, exe, model)
        self.workdir.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k.upper() not in _API_ENV}
        options: dict = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                         else {"start_new_session": True})
        with self._lock:
            if group in self._cancelled:
                raise CLIError("Đã dừng.")
            try:
                process = subprocess.Popen(args, cwd=self.workdir, env=env, stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
            except OSError as exc:
                raise CLIError(f"Không chạy được `{COMMANDS[provider]}`: {exc}") from exc
            self._running.setdefault(group, set()).add(process)
        try:
            out, err = process.communicate(encode_prompt(provider, prompt), timeout=self.timeout_s)
        except subprocess.TimeoutExpired as exc:
            self._kill(process)
            process.communicate()
            raise CLIError(f"Quá {self.timeout_s:.0f} giây chưa có câu trả lời.") from exc
        finally:
            with self._lock:
                self._running.get(group, set()).discard(process)
                stopped = group in self._cancelled
        if stopped:
            raise CLIError("Đã dừng.")
        try:
            return CLIReply(text=parse_output(provider, out.decode("utf-8", "replace")))
        except CLIError as exc:
            detail = str(exc) or err.decode("utf-8", "replace").strip()[-600:] or f"CLI thoát với mã {process.returncode}."
            if re.search(r"log(ged)? ?in|sign(ed)? ?in|authenticat|unauthori[sz]ed|\b401\b", detail, re.I):
                failure = CLIError(f"{detail}\n{LOGIN_HINT[provider]}")
                failure.needs_login = True
                raise failure from exc
            raise CLIError(detail) from exc

    def cancel(self, group: str) -> None:
        with self._lock:
            self._cancelled.add(group)
            running = list(self._running.get(group, ()))
        for process in running:
            self._kill(process)

    @staticmethod
    def _kill(process: subprocess.Popen) -> None:
        """Kill the whole tree: npm installs on Windows start the CLI through a .cmd wrapper."""
        if process.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                return
