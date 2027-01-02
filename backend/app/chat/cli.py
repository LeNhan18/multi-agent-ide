"""Run the official Claude Code, Codex and Antigravity CLIs with the user's own sign-in.

The CLIs are unmodified and handle their own login; this module never reads their tokens.
API-key variables are removed from the child environment so a run uses the signed-in plan and
cannot bill an API account by accident. Prompts go through stdin, never the command line.
"""
from __future__ import annotations

import contextlib
import uuid
from dataclasses import dataclass, field
from datetime import date
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

Provider = Literal["claude", "gpt", "gemini"]
Access = Literal["none", "read", "edit"]
PROVIDERS: tuple[Provider, ...] = ("claude", "gpt", "gemini")

COMMANDS: dict[Provider, str] = {"claude": "claude", "gpt": "codex", "gemini": "agy"}
LOGIN_HINT: dict[Provider, str] = {
    "claude": "Đăng nhập trong mục Kết nối, hoặc chạy `claude auth login`.",
    "gpt": "Đăng nhập trong mục Kết nối, hoặc chạy `codex login`.",
    "gemini": "Đăng nhập trong mục Kết nối, hoặc chạy `agy login`.",
}
# What each vendor says to run. None of these needs Node or administrator rights.
_POWERSHELL = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command"]
INSTALL: dict[Provider, list[str]] = {
    "claude": [*_POWERSHELL, "irm https://claude.ai/install.ps1 | iex"],
    "gpt": [*_POWERSHELL, "irm https://chatgpt.com/codex/install.ps1 | iex"],
    "gemini": [*_POWERSHELL, "irm https://antigravity.google/cli/install.ps1 | iex"],
} if os.name == "nt" else {
    "claude": ["bash", "-c", "set -o pipefail; curl -fsSL https://claude.ai/install.sh | bash"],
    "gpt": ["bash", "-c", "set -o pipefail; curl -fsSL https://chatgpt.com/codex/install.sh | sh"],
    "gemini": ["bash", "-c", "set -o pipefail; curl -fsSL https://antigravity.google/cli/install.sh | bash"],
}
LOGIN: dict[Provider, list[str]] = {"claude": ["auth", "login"], "gpt": ["login"], "gemini": ["login"]}
LOGOUT: dict[Provider, list[str]] = {"claude": ["auth", "logout"], "gpt": ["logout"], "gemini": ["logout"]}
STATUS: dict[Provider, list[str]] = {
    "claude": ["auth", "status", "--json"], "gpt": ["login", "status"], "gemini": ["login", "--status"]}
_API_ENV = {
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTIGRAVITY_API_KEY",
}
# This app's own secrets, which project commands and CLIs have no use for.
_OWN_ENV = {"AI_OFFICE_SESSION_TOKEN", "MCP_BRIDGE_TOKEN", "MCP_OFFICE_TOKEN", "NOTION_API_KEY", "OUTLOOK_ACCESS_TOKEN", "AI_OFFICE_PICKER"}
# Antigravity may name a model like "Claude Opus 4.6 (Thinking)".
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ ()-]{0,63}$")
# Claude Code has no command that lists models; these aliases always point at its latest versions.
CLAUDE_MODELS = {"fable": "Fable", "opus": "Opus", "sonnet": "Sonnet", "haiku": "Haiku"}


class CLIError(RuntimeError):
    """A CLI run that gave no usable answer; the message is shown to the user."""

    needs_login = False


class Model(BaseModel):
    id: str
    name: str


def parse_models(provider: Provider, stdout: str) -> list[Model]:
    found: dict[str, str] = {}
    if provider == "gpt":
        try:
            rows = json.loads(stdout)["models"]
            for row in sorted((r for r in rows if r.get("visibility") == "list"), key=lambda r: r.get("priority", 99)):
                found[row["slug"]] = row.get("display_name") or row["slug"]
        except (ValueError, KeyError, TypeError, AttributeError):
            return []
    else:
        for line in re.sub(r"\x1b\[[0-9;]*m", "", stdout).splitlines():
            # "id" or "id   description", possibly bulleted. Headings and messages carry no version number.
            name, *label = re.split(r"\s{2,}|\t+", line.strip().lstrip("*-•>✓ ").strip())
            if re.search(r"\d", name) and not name.lower().startswith("error"):
                found[name] = label[0] if label else name
    return [Model(id=i, name=str(n)[:80]) for i, n in found.items() if _MODEL.fullmatch(i)][:60]


class CLITimeout(CLIError):
    pass


class Login(BaseModel):
    id: Provider
    installed: bool
    signed_in: bool = False
    email: str = ""
    installing: bool = False
    problem: str = ""  # why the last installation from this app failed


class CLIReply(BaseModel):
    text: str
    tokens: int = 0
    read: int = 0    # input tokens
    cached: int = 0  # of those, taken from the vendor's prompt (KV) cache


@dataclass
class Talk:
    """A conversation inside a CLI that the next call can go on with. It still knows the files it read and what it was
    told, so that call sends only what is new instead of everything again."""

    id: str = ""  # empty: nothing to go on with yet
    began: date = field(default_factory=date.today)


_TALK = re.compile(r"[0-9a-fA-F][0-9a-fA-F-]{7,63}")


def _talk_id(provider: Provider, stdout: str) -> str:
    """The name a CLI gave to the conversation it just had."""
    kind, key = ("thread.started", "thread_id") if provider == "gpt" else ("init", "conversation_id")
    found = next((str(e.get(key) or "") for e in _json_lines(stdout) if (e.get("type") or e.get("event")) == kind), "")
    return found if _TALK.fullmatch(found) else ""


def refresh_path() -> None:
    """Find programs installed after this one started: their folders are not on our PATH yet."""
    found = os.environ.get("PATH", "").split(os.pathsep)
    if os.name == "nt":
        import winreg
        for root, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                          (winreg.HKEY_CURRENT_USER, "Environment")):
            try:
                with winreg.OpenKey(root, key) as handle:
                    found += os.path.expandvars(winreg.QueryValueEx(handle, "Path")[0]).split(os.pathsep)
            except OSError:
                pass
        found += [os.path.expandvars(p) for p in (r"%USERPROFILE%\.local\bin", r"%LOCALAPPDATA%\agy\bin", r"%APPDATA%\npm")]
    else:
        found.append(os.path.expanduser("~/.local/bin"))
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(p for p in found if p))


def executable(provider: Provider) -> str | None:
    """Path from AI_OFFICE_<CLAUDE|CODEX|AGY>_BIN, or the command on PATH."""
    command = COMMANDS[provider]
    return shutil.which(os.environ.get(f"AI_OFFICE_{command.upper()}_BIN") or command)


# Claude Code starts faster and reads less: no update checks, titles or notes of its own, and project rules only once, from the app
_QUICK = {name: "1" for name in ("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "CLAUDE_CODE_DISABLE_TERMINAL_TITLE", "CLAUDE_CODE_DISABLE_AUTO_MEMORY",
                                 "CLAUDE_CODE_DISABLE_CLAUDE_MDS", "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS")}
_CHAT_PROMPT = "You are a helpful assistant in a shared group chat."
_READ_PROMPT = ("You are a careful assistant who answers questions about the files in the working directory. Search before you read, read only the "
                "parts you need, and name the files you rely on. You cannot change anything.")


def reads_in_copy(provider: Provider) -> bool:
    """True when this CLI has no read-only mode in which it can still look at files."""
    return provider == "gemini" or provider == "gpt" and os.name == "nt"


def build_args(provider: Provider, exe: str, model: str | None = None,
               access: Access = "none",
               files: Path | None = None, images: Sequence[Path] = (), web: bool = False,
               effort: str = "", keep: str = "", resume: str = "") -> list[str]:
    """``access`` is what the CLI may do in its working directory. Commands are never granted here.

    ``files`` is the chat's attachment folder, readable besides the working directory. ``web`` allows searching the
    web. Whole pages are opened only without a project: a page could otherwise ask to have its files sent out.
    ``keep`` is the id of a new conversation that may go on, ``resume`` that of one to go on with.
    """
    if model and not _MODEL.fullmatch(model):
        raise CLIError(f"Tên model không hợp lệ: {model}")
    if provider == "claude":
        # No --bare here: bare mode ignores the subscription login.
        args = [exe, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--strict-mcp-config",
                *(["--resume", resume] if resume else ["--session-id", keep] if keep else ["--no-session-persistence"])]
        online = ["WebSearch", *(["WebFetch"] if access == "none" else [])] if web else []
        if access == "none" and (files or online):
            args += ["--restricted", "--tools", ",".join([*(["Read"] if files else []), *online]), "--system-prompt", _CHAT_PROMPT]
        elif access == "none":
            args += ["--tools", "", "--system-prompt", _CHAT_PROMPT]
        else:
            # --restricted keeps file tools inside the working directory and ignores the project's own
            # settings, so a repository cannot start hooks or widen its permissions.
            args += ["--restricted", "--tools", ",".join(["Read,Glob,Grep", *(["Edit,Write"] if access == "edit" else []), *online])]
            if access == "edit":
                args += ["--permission-mode", "acceptEdits"]
            else:  # the vendor's own prompt is long and mostly about changing code
                args += ["--system-prompt", _READ_PROMPT]
        if effort and "haiku" not in (model or ""):
            args += ["--effort", effort]
        if online:
            args += ["--allowedTools", ",".join(online)]
        if files:
            args += ["--add-dir", str(files)]
    elif provider == "gpt":
        # Images first: the option takes several values and must not reach the final "-".
        args = [exe, "exec", *(f"--image={image}" for image in images), "--json", *([] if keep or resume else ["--ephemeral"]), "--skip-git-repo-check", "--ignore-user-config",
                *(["-c", 'web_search="live"'] if web else []),
                *(["-c", f'model_reasoning_effort="{effort}"'] if effort else []),
                *(["-c", 'model_verbosity="low"'] if effort == "low" else []),
                "-c", "project_doc_max_bytes=0",  # the app sends the project's rules itself, once
                # On Windows Codex turns writing off, and refuses every command, unless a sandbox is named. A reader there
                # works in a copy that is thrown away (see ChatHub._read), because its read-only mode cannot open files.
                *(["-c", 'windows.sandbox="unelevated"'] if os.name == "nt" else []),
                "--sandbox", "workspace-write" if access == "edit" or access == "read" and reads_in_copy(provider) else "read-only"]
    else:
        args = [exe, "--input-format", "stream-json", "--output-format", "stream-json", "--sandbox"]
        if access == "edit":
            args += ["--mode", "accept-edits"]
        if files:
            args += ["--add-dir", str(files)]
        if resume:
            args += ["--conversation", resume]
    if model:
        args += ["--model", model]
    if provider == "claude" and model == "opus":
        args += ["--fallback-model", "sonnet"]  # not every plan has it
    return [*args, *(["resume", resume] if resume else []), "-"] if provider == "gpt" else args


# Antigravity cannot ask anyone here, so it refuses a tool that needs a yes, and then the whole answer is lost.
# Letting it run everything unasked would hand it the computer, so it is told and tries once more.
_REFUSED = re.compile(r'required the "(\w+)" permission|headless mode cannot prompt|auto-denied', re.I)
_WITHOUT = """

# NOTE FROM THE APP
Your last attempt was stopped and its answer lost, because it called a tool that is refused here{tool}. Do not call the shell
(run_command) or that tool again. Read, list, search and edit with your file tools, inside the working directory only. If the work needs
a command, name it in your reply the way the rules above say. File changes you already made are still there. Now answer the message."""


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


class Activity(BaseModel):
    label: str = ""
    detail: str = ""
    text: str | None = None  # a piece of the reply being written, instead of a tool use
    fresh: bool = False      # the piece starts over


# Tool names of the three CLIs, in the words the user sees.
_TOOLS = (("Tìm trên web", r"web|url|browser"), ("Đọc tệp", r"read|view_file|open"), ("Tìm tệp", r"glob|list|find"), ("Tìm trong tệp", r"grep|search_dir|codebase"),
          ("Sửa tệp", r"edit|replace|patch"), ("Viết tệp", r"write|create"), ("Chạy lệnh", r"command|bash|shell|terminal"))
_ARGUMENT = re.compile(r"file|path|pattern|query|command|url", re.I)


def _tool(name: str, arguments: object) -> Activity:
    label = next((text for text, pattern in _TOOLS if re.search(pattern, name, re.I)), name)
    values = arguments.items() if isinstance(arguments, dict) else ()
    return Activity(label=label[:80], detail=next((str(v)[:300] for k, v in values if _ARGUMENT.search(k) and v), ""))


_SHELL = re.compile(r"""^\s*"?(?:[^"]*[\\/])?(?:powershell|pwsh|cmd|bash|zsh|sh)(?:\.exe)?"?\s+(?:-(?:NoProfile|NoLogo|NonInteractive|ExecutionPolicy\s+\w+)\s+)*(?:/d\s+)?(?:/s\s+)?(?:/c|-l?c|-Command)\s+""", re.I)
_LOOKS = (("Tìm tệp", re.compile(r"^(?:rg\s+--files|ls|dir|tree|find|fd|Get-ChildItem|gci)\b", re.I)),
          ("Tìm trong tệp", re.compile(r"^(?:rg|grep|findstr|Select-String|sls|git\s+grep)\b", re.I)),
          ("Đọc tệp", re.compile(r"^(?:cat|type|head|tail|nl|less|more|sed\s+-n|Get-Content|gc)\b", re.I)))
_WORD = re.compile(r"""'([^']*)'|"([^"]*)"|(\S+)""")


def shell_activity(command: str) -> Activity:
    """A shell command in the words the user knows: which file is read or what is looked for, not how PowerShell was started."""
    inner = _SHELL.sub("", command).strip()
    if len(inner) > 1 and inner[0] == inner[-1] and inner[0] in "'\"":
        inner = inner[1:-1].strip()
    inner = re.sub(r"^(?:\$\w+\s*=\s*[^;]+;\s*|\[Console\][^;]+;\s*|cd\s+\S+\s*(?:&&|;)\s*)+", "", inner, flags=re.I) or inner
    first = re.split(r"\s*(?:\||;|&&)\s*", inner, maxsplit=1)[0]
    label = next((text for text, pattern in _LOOKS if pattern.search(first)), "")
    if not label:
        return Activity(label="Chạy lệnh", detail=inner[:300])
    words = [next(filter(None, m.groups()), "") for m in _WORD.finditer(first)][1:]
    words = [w for w in words if w and not w.startswith("-") and not re.fullmatch(r"\d+(?:,\d+)?p?|\d+", w)]
    pick = words[0] if label == "Tìm trong tệp" and words else words[-1] if words else ""
    return Activity(label=label, detail=("" if pick in ("--files", ".") else pick)[:300])


def read_activity(provider: Provider, line: str) -> list[Activity]:
    """Tool uses announced by one line of a CLI's event stream."""
    event = next(iter(_json_lines(line)), {})
    try:
        if provider == "claude":
            if event.get("type") == "stream_event" and not event.get("parent_tool_use_id"):
                part = event["event"]
                if part.get("type") == "message_start":
                    return [Activity(text="", fresh=True)]
                delta = part.get("delta") or {}
                return [Activity(text=str(delta["text"]))] if delta.get("type") == "text_delta" else []
            content = event["message"]["content"] if event.get("type") == "assistant" else []
            return [_tool(c["name"], c.get("input")) for c in content if c.get("type") == "tool_use"]
        if provider == "gpt":
            item = event.get("item") or {}
            kind = item.get("type")
            if event.get("type") == "item.started" and kind == "command_execution":
                return [shell_activity(str(item.get("command", "")))]
            if event.get("type") == "item.completed" and kind == "file_change":
                return [Activity(label="Sửa tệp", detail=str(c.get("path", ""))[:300]) for c in item.get("changes", [])]
            if event.get("type") == "item.completed" and kind == "agent_message":
                return [Activity(text=str(item.get("text") or ""), fresh=True)]
            if event.get("type") == "item.completed" and kind == "web_search":
                return [Activity(label="Tìm trên web", detail=str(item.get("query", ""))[:300])]
            return []
        step = event.get("step_update") or {}
        if step.get("step_type") == "tool" and step.get("state") == "DONE":
            info = step.get("tool_info") or {}
            return [_tool(step.get("tool_name") or info.get("name") or "Công cụ", info.get("parameters"))]
    except (KeyError, TypeError, AttributeError):
        pass  # an unknown event shape only costs a line in the activity view
    return []


_LIMIT = re.compile(r"(usage|rate|session|weekly|daily|hourly|request|token)[ -]?limit|limit (reached|exceeded)|hit your .{0,40}limit|out of .{0,20}usage|"
                    r"quota|too many requests|resource.?exhausted|overloaded|\b(429|529)\b", re.I)


def is_limit(message: str) -> bool:
    """The vendor refuses for now: the plan's allowance is used up, or its servers are full."""
    return bool(_LIMIT.search(message))


def read_tokens(stdout: str) -> int:
    """Input and output tokens the CLI reports for the whole run, cache included. 0 when it does not say."""
    return _usage(stdout)[0]


def _usage(stdout: str) -> tuple[int, int, int]:
    """(all tokens, input, input read from the prompt cache)."""
    event = next((e for e in reversed(_json_lines(stdout))
                  if e.get("type") in ("result", "turn.completed") or e.get("event") == "result"), {})
    body = event["result"] if isinstance(event.get("result"), dict) else event
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    fields = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    total = sum(int(usage.get(f) or 0) for f in fields)
    # Claude counts cached input beside input_tokens; the others count it as a part of them.
    beside = int(usage.get("cache_read_input_tokens") or 0)
    inside = int(usage.get("cached_input_tokens") or 0)
    return total, total - int(usage.get("output_tokens") or 0), beside or inside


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


def _stream(process: subprocess.Popen, data: bytes, timeout: float, on_line: Callable[[str], object]) -> tuple[bytes, bytes]:
    """Like ``communicate``, but hands over each line of output as it arrives."""
    out, err = [], []

    def feed() -> None:
        try:
            process.stdin.write(data)
            process.stdin.close()
        except OSError:
            pass  # the CLI stopped reading; its own output says why

    def read_out() -> None:
        for line in process.stdout:
            out.append(line)
            on_line(line.decode("utf-8", "replace"))

    threads = [threading.Thread(target=t, daemon=True)
               for t in (feed, read_out, lambda: err.append(process.stderr.read()))]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout
    for thread in threads:
        thread.join(max(0, deadline - time.monotonic()))
        if thread.is_alive():
            raise subprocess.TimeoutExpired(process.args, timeout)
    process.wait(max(0.1, deadline - time.monotonic()))
    return b"".join(out), b"".join(err)


def _kill_on_exit() -> Callable[[subprocess.Popen], None]:
    """Windows only: tie processes to this one, so an AI does not go on working after the backend is closed.

    The job closes with the backend, however it ends, and Windows then ends every process in it.
    """
    if os.name != "nt":
        return lambda process: None
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job, limits = kernel.CreateJobObjectW(None, None), Extended()
    limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        return lambda process: None
    return lambda process: kernel.AssignProcessToJobObject(job, int(process._handle))


class CLIRunner:
    """Starts CLI processes in an empty folder, away from the user's projects."""

    def __init__(self, workdir: str | Path, timeout_s: float = 300) -> None:
        self.workdir = Path(workdir)
        self.timeout_s = timeout_s
        self._lock = threading.Lock()
        self._running: dict[str, set[subprocess.Popen]] = {}
        self._cancelled: set[str] = set()
        self._logins: dict[Provider, subprocess.Popen] = {}
        self._installs: dict[Provider, str | None] = {}  # None while it runs, then what went wrong
        self._tie = _kill_on_exit()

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
            return Login(id=provider, installed=False, installing=self._installs.get(provider, "") is None, problem=self._installs.get(provider) or "")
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

    def models(self, provider: Provider) -> list[Model]:
        """Models the installed CLI offers; empty when it is missing, signed out or cannot tell."""
        if not executable(provider):
            return []
        if provider == "claude":
            return [Model(id=i, name=n) for i, n in CLAUDE_MODELS.items()]
        try:
            result = self._short(provider, ["debug", "models"] if provider == "gpt" else ["models"])
        except CLIError:
            return []
        return parse_models(provider, result.stdout.decode("utf-8", "replace")) if result.returncode == 0 else []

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

    def start_install(self, provider: Provider) -> None:
        """Run the vendor's own installer in the background; login_status tells how it goes."""
        with self._lock:
            if self._installs.get(provider, "") is None:
                return
            self._installs[provider] = None
        threading.Thread(target=self._install, args=(provider,), daemon=True).start()

    def _install(self, provider: Provider) -> None:
        problem = ""
        try:
            self.workdir.mkdir(parents=True, exist_ok=True)
            env = {k: v for k, v in os.environ.items() if k.upper() not in _OWN_ENV}
            if os.name == "nt":  # Codex's installer calls "tar" and fails with the one of Git (openai/codex#46738)
                env["PATH"] = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32") + os.pathsep + os.environ.get("PATH", "")
            done = subprocess.run(INSTALL[provider], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900,
                                  cwd=self.workdir, **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}))
            refresh_path()
            if not executable(provider):
                said = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", done.stdout.decode("utf-8", "replace")).strip()
                problem = said[-400:] or f"Bộ cài dừng với mã {done.returncode}."
        except subprocess.TimeoutExpired:
            problem = "Quá 15 phút chưa xong. Hãy kiểm tra mạng rồi thử lại."
        except OSError as exc:
            problem = str(exc)
        self._installs[provider] = problem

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

    def run(self, provider: Provider, prompt: str, model: str | None = None, group: str = "",
            cwd: str | Path | None = None, access: Access = "none", files: Path | None = None,
            images: Sequence[Path] = (), watch: Callable[[Activity], None] | None = None, web: bool = False, effort: str = "",
            talk: Talk | None = None) -> CLIReply:
        """Blocking; call it from a worker thread. Threads also avoid the Windows event-loop limits on subprocesses."""
        exe = executable(provider)
        if not exe:
            raise CLIError(f"Chưa tìm thấy lệnh `{COMMANDS[provider]}`. Hãy cài CLI rồi mở lại ứng dụng.")
        resume, keep = (talk.id, "") if talk and talk.id else ("", str(uuid.uuid4()) if talk else "")
        args = build_args(provider, exe, model, access, files, () if resume else images, web, effort, keep, resume)
        self.workdir.mkdir(parents=True, exist_ok=True)
        # Work on files takes several steps, so it gets longer than a plain answer.
        timeout = self.timeout_s if access == "none" and not files else self.timeout_s * 4
        try:
            code, out, err = self._communicate(args, group, timeout, cwd or self.workdir, encode_prompt(provider, prompt),
                                               on_line=watch and (lambda line: [watch(a) for a in read_activity(provider, line)]))
        except CLIError:
            self.forget(provider, Talk(keep))
            raise
        try:
            stdout = out.decode("utf-8", "replace")
            tokens, read, cached = _usage(stdout)
            reply = CLIReply(text=parse_output(provider, stdout), tokens=tokens, read=read, cached=cached)
            if talk and not resume:
                talk.id = keep if provider == "claude" else _talk_id(provider, stdout)
            return reply
        except CLIError as exc:
            self.forget(provider, Talk(keep))
            detail = str(exc) or err.decode("utf-8", "replace").strip()[-600:] or f"CLI thoát với mã {code}."
            if effort and re.search(r"unknown option|unexpected argument|effort|verbosity", detail, re.I):
                # An older CLI, or a model without this setting: the answer matters more than the saving
                return self.run(provider, prompt, model, group, cwd, access, files, images, watch, web, talk=talk)
            if provider == "gemini" and (refused := _REFUSED.search(detail)):
                tool = refused[1] or ""
                if _WITHOUT[:22] not in prompt:
                    return self.run(provider, prompt + _WITHOUT.format(tool=f" (it needs the {tool} permission)" if tool else ""), model, group, cwd, access, files, images, watch, web, effort, talk)
                raise CLIError("Gemini cứ đòi chạy lệnh trên máy nên bị chặn, dù app đã nhắc và cho làm lại. Hãy nhắn cụ thể tệp cần xem, "
                               "hoặc giao việc này cho Claude hay GPT.") from exc
            if re.search(r"log(ged)? ?in|sign(ed)? ?in|authenticat|unauthori[sz]ed|\b401\b", detail, re.I):
                failure = CLIError(f"{detail}\n{LOGIN_HINT[provider]}")
                failure.needs_login = True
                raise failure from exc
            failure = CLIError(detail)
            failure.limit = is_limit(detail)
            raise failure from exc

    @staticmethod
    def forget(provider: Provider, talk: Talk) -> None:
        """Remove the copy of a conversation that a CLI kept so that it could go on. The chat here is the only record."""
        if not _TALK.fullmatch(talk.id):
            return
        home, kept = Path.home(), []
        if provider == "claude":
            kept = list((Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "projects").glob(f"*/{talk.id}.jsonl"))
        elif provider == "gpt":
            days = {talk.began, date.today()}
            kept = [f for d in days for f in (Path(os.environ.get("CODEX_HOME") or home / ".codex") / "sessions" / f"{d:%Y/%m/%d}").glob(f"rollout-*{talk.id}.jsonl")]
        for file in kept:
            with contextlib.suppress(OSError):
                file.unlink()

    def command(self, line: str, cwd: str | Path, group: str = "") -> tuple[int, str]:
        """Run one command line the user wrote in the workspace settings: (exit code, end of its output)."""
        try:
            code, out, _ = self._communicate(line, group, self.timeout_s, cwd, b"", shell=True)
        except CLITimeout as exc:
            return -1, str(exc)
        return code, out.decode("utf-8", "replace").strip()[-8000:]

    def _communicate(self, args: list[str] | str, group: str, timeout: float, cwd: str | Path, data: bytes,
                     shell: bool = False, on_line: Callable[[str], object] | None = None) -> tuple[int, bytes, bytes]:
        env = _QUICK | {k: v for k, v in os.environ.items() if k.upper() not in _API_ENV | _OWN_ENV}
        options: dict = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                         else {"start_new_session": True})
        with self._lock:
            if group in self._cancelled:
                raise CLIError("Đã dừng.")
            try:
                process = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT if shell else subprocess.PIPE, shell=shell, **options)
            except OSError as exc:
                raise CLIError(f"Không chạy được `{args if shell else args[0]}`: {exc}") from exc
            self._tie(process)
            self._running.setdefault(group, set()).add(process)
        try:
            out, err = (_stream(process, data, timeout, on_line) if on_line
                        else process.communicate(data, timeout=timeout))
        except subprocess.TimeoutExpired as exc:
            self._kill(process)
            if on_line:
                process.wait()
            else:
                process.communicate()
            raise CLITimeout(f"Quá {timeout:.0f} giây chưa xong nên đã dừng.") from exc
        finally:
            with self._lock:
                self._running.get(group, set()).discard(process)
                stopped = group in self._cancelled
        if stopped:
            raise CLIError("Đã dừng.")
        return process.returncode, out, err or b""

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
