"""Is there a newer AI Office, and getting it. Only this project's own GitHub page is asked, at most every few hours."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
PAGE = "https://github.com/LeNhan18/multi-agent-ide/releases/latest"
LATEST = "https://api.github.com/repos/LeNhan18/multi-agent-ide/releases/latest"
AGAIN = 6 * 3600


class Update(BaseModel):
    newer: bool = False
    changes: int = 0  # of a copy from git: how many commits it is behind
    version: str = ""  # of the desktop app
    page: str = ""  # where the desktop app is fetched by hand
    blocked: str = ""  # why it cannot be done from here


class UpdateError(Exception):
    pass


def _git(root: Path, *args: str, timeout: float = 30) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          stdin=subprocess.DEVNULL, env=env, **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
    if done.returncode:
        raise UpdateError((done.stderr or done.stdout).strip()[-300:])
    return done.stdout.strip()


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int("".join(c for c in part if c.isdigit()) or 0) for part in version.lstrip("v").split("-")[0].split("."))


def look(root: Path = ROOT) -> Update:
    if mine := os.environ.get("AI_OFFICE_VERSION"):
        request = urllib.request.Request(LATEST, headers={"Accept": "application/vnd.github+json", "User-Agent": "AI-Office"})
        with urllib.request.urlopen(request, timeout=10) as answer:
            tag = str(json.load(answer).get("tag_name", ""))
        return Update(newer=_numbers(tag) > _numbers(mine), version=tag.lstrip("v"), page=PAGE)
    if not (root / ".git").exists():
        return Update()
    if _git(root, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        return Update()  # someone is working on it
    _git(root, "fetch", "--quiet", "origin", "main")
    behind = int(_git(root, "rev-list", "--count", "HEAD..FETCH_HEAD"))
    ahead = int(_git(root, "rev-list", "--count", "FETCH_HEAD..HEAD")) if behind else 0
    blocked = "Thư mục AI Office có phần bạn tự sửa nên không tự cập nhật được." if behind and (ahead or _git(root, "status", "--porcelain", "--untracked-files=no")) else ""
    return Update(newer=behind > 0, changes=behind, blocked=blocked)


def take(root: Path = ROOT) -> None:
    """Move a copy from git forward. It never merges and never touches changed files."""
    state = look(root)
    if state.page or state.blocked or not state.newer:
        raise UpdateError(state.blocked or "Không có gì để cập nhật.")
    _git(root, "merge", "--ff-only", "--quiet", "FETCH_HEAD", timeout=120)


_known: tuple[float, Update] | None = None


async def state() -> Update:
    """The last answer, looked up again when it is old. No network or no git is not worth a word."""
    global _known
    if _known is None or time.monotonic() - _known[0] > AGAIN:
        try:
            found = await asyncio.to_thread(look)
        except (OSError, ValueError, UpdateError, subprocess.SubprocessError):
            found = Update()
        _known = (time.monotonic(), found)
    return _known[1]


async def install() -> None:
    global _known
    try:
        await asyncio.to_thread(take)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError(f"Chưa cập nhật được: {exc}") from exc
    _known = (time.monotonic(), Update())
