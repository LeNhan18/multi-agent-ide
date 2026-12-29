"""Work inside one app on the user's computer through Freefall (https://github.com/walidboulanouar/freefall, MIT).

Freefall is a program of its own that the user installs. It sees the app, plans and clicks; this module only starts its client
for one task. What keeps the user in charge: AI Office asks before every task; the task reaches only the app named in it;
Freefall refuses each step that would send, delete, pay or log in, because nobody can confirm it here; and it sends no screen
before the user has agreed to that in Freefall's own window. Esc twice stops it.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PAGE = "https://github.com/walidboulanouar/freefall/releases/latest"
SECONDS = 600
PLANS = {"chatgpt": {"FREEFALL_PROVIDER": "chatgpt:", "FREEFALL_DECIDER": "local"}, "own": {}}  # "own": what the user set up in Freefall
_APP = re.compile(r"[\w .+-]{1,60}\Z")


class DesktopError(ValueError):
    """The message is shown to the user and to the assistant. Not ``sure``: part of the task may have been done."""

    def __init__(self, message: str, sure: bool = True) -> None:
        super().__init__(message)
        self.sure = sure


def client() -> str:
    """Freefall's command line client, or "" when it is not installed. The Mac app has none."""
    name = "freefall-windows" if sys.platform == "win32" else "freefall-linux" if sys.platform.startswith("linux") else ""
    if not name:
        return ""
    if found := shutil.which(name):
        return found
    # Installed after AI Office was started: PATH is still the old one
    place = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Freefall" / "bin" / "freefall-windows.exe"
    return str(place) if name == "freefall-windows" and place.is_file() else ""


def _environment(plan: str) -> dict[str, str]:
    return {**os.environ, **PLANS.get(plan, {}), "PYTHONUTF8": "1"}


def ask_consent(plan: str) -> None:
    """Open Freefall in a window where the user reads who receives the screen and answers. Nothing is clicked there."""
    if not (program := client()):
        raise DesktopError("Chưa cài Freefall.")
    # A run shows its app to the model as soon as the user accepts, and the whole screen when none is named. So name one:
    # Freefall opens Notepad itself when it is closed.
    command = [program, "--mode", "background", "--private", "notepad", "--seconds", "60", "--text", "say hello"]
    if sys.platform == "win32":
        # cmd /k keeps the window open, so the answer or an error can be read
        subprocess.Popen(["cmd", "/k", *command], env=_environment(plan), creationflags=subprocess.CREATE_NEW_CONSOLE)
        return
    raise DesktopError("Hãy chạy lệnh này trong terminal: " + " ".join(command[:-1]) + ' "say hello"')


def work(app: str, task: str, plan: str, *extra: str) -> str:
    """Do one task in one app that is open. ``extra`` is for tests."""
    if not (program := client()):
        raise DesktopError(f"Chưa cài Freefall. Người dùng tải ở {PAGE}")
    app, task = app.strip().removesuffix(".exe"), " ".join(task.split())
    if not _APP.match(app) or app.startswith("-"):
        raise DesktopError("Tên ứng dụng là tên tệp chạy của nó, ví dụ notepad, CalculatorApp hoặc EXCEL.")
    if not task or len(task) > 2000:
        raise DesktopError("Hãy ghi rõ việc cần làm, tối đa 2000 ký tự.")
    command = [program, "--mode", "background", "--private", app, "--seconds", str(SECONDS), "--text", task, *extra]
    try:
        done = subprocess.run(command, env=_environment(plan), stdin=subprocess.DEVNULL, capture_output=True, timeout=SECONDS + 90,
                              creationflags=0x08000000 if sys.platform == "win32" else 0)
    except subprocess.TimeoutExpired as exc:
        raise DesktopError("Freefall làm quá 10 phút chưa xong nên đã dừng.", sure=False) from exc
    except OSError as exc:
        raise DesktopError(f"Không chạy được Freefall: {exc}") from exc
    said, trouble = (part.decode("utf-8", "replace").strip() for part in (done.stdout, done.stderr))
    if done.returncode:
        raise _plain(done.returncode, trouble or said, app)
    return f"Freefall đã làm xong trong {app}.\n```\n{_short(said)}\n```"


def _short(text: str) -> str:
    # Freefall's notes about itself are not what happened
    lines = [line for line in text.replace("```", "'''").splitlines() if not re.match(r"Starting the bundled brain|brain: note:|note:|brain not verified", line)]
    text = "\n".join(lines).strip().removeprefix("error: ")
    return text if len(text) <= 3000 else "…" + text[-3000:]


def _plain(code: int, text: str, app: str) -> DesktopError:
    if "no screen sent" in text or "consent" in text and "--yes" in text:
        return DesktopError("Freefall chưa được bạn đồng ý cho xem màn hình. Vào Công cụ và kết nối, mục Freefall, bấm Mở cửa sổ đồng ý. Chưa làm gì cả.")
    if code == 3:
        return DesktopError("Freefall đang mở sẵn ở cửa sổ khác. Hãy đóng cửa sổ đó rồi thử lại.")
    if re.search(r"missing_key|no key|API_KEY", text):
        return DesktopError("Freefall chưa có model để dùng. Chọn Dùng gói ChatGPT trong Công cụ và kết nối, hoặc tự đặt khóa cho Freefall.")
    if re.search(r"no (?:visible )?window|not running|is not open|visible windows", text, re.I):
        return DesktopError(f"Không thấy cửa sổ nào của {app}. Hãy mở ứng dụng đó trước.\n{_short(text)[:600]}")
    return DesktopError(f"Freefall dừng lại:\n{_short(text)[-1200:]}\n", sure=False)
