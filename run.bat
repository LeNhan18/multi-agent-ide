@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem One command: installs what is missing, starts AI Office and opens the sign-in page.
rem Everything after the virtual environment is ready lives in the Python launcher below.
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
set "EXIT_CODE=1"
set "VENV_PYTHON=.venv\Scripts\python.exe"
set "PYTHONUTF8=1"
set "PYTHON="

if exist "%VENV_PYTHON%" goto :check_venv

call :find_python
if defined PYTHON goto :create_venv
echo [1/4] Chua co Python. Dang tai va cai Python 3.13...
where winget >nul 2>&1
if errorlevel 1 goto :python_missing
winget install --id Python.Python.3.13 -e --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
call :find_python
if not defined PYTHON goto :python_missing

:create_venv
echo [1/4] Dang tao moi truong Python...
%PYTHON% -m venv .venv
if errorlevel 1 goto :finish

:check_venv
"%VENV_PYTHON%" -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo Thu muc .venv bi hong. Hay doi ten hoac xoa .venv roi chay lai run.bat.
    goto :finish
)
fc /b "pyproject.toml" ".venv\ai-office-deps.toml" >nul 2>&1
if not errorlevel 1 goto :launch

echo [2/4] Dang tai thu vien Python. Lan dau mat vai phut...
"%VENV_PYTHON%" -c "import subprocess, sys, tomllib; sys.exit(subprocess.call([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '-q', *tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']]))"
if errorlevel 1 (
    echo Chua cai duoc thu vien. Xem loi o tren, kiem tra mang roi chay lai run.bat.
    goto :finish
)
rem Only the memory server for other programs needs this. It may fail when the path has Vietnamese letters.
"%VENV_PYTHON%" -m pip install --disable-pip-version-check -q --no-deps -e . >nul 2>&1
copy /y "pyproject.toml" ".venv\ai-office-deps.toml" >nul
if errorlevel 1 goto :finish

:launch
"%VENV_PYTHON%" -c "from pathlib import Path; source = Path('run.bat').read_text(encoding='utf-8'); exec(compile(source.split('\n# PYTHON_LAUNCHER\n', 1)[1], 'run.bat launcher', 'exec'))"
set "EXIT_CODE=%ERRORLEVEL%"
goto :finish

:python_missing
echo Chua cai duoc Python. Hay cai Python 3.11 tro len tu https://www.python.org/downloads/ roi chay lai run.bat.

:finish
if not "%EXIT_CODE%"=="0" (
    echo AI Office da dung vi loi. Xem thong bao o tren.
    if not defined CI pause
)
popd
exit /b %EXIT_CODE%

:find_python
call :try_python py -3.13
call :try_python py -3
call :try_python python
call :try_python "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
call :try_python "%ProgramFiles%\Python313\python.exe"
exit /b 0

:try_python
if defined PYTHON exit /b 0
%* -c "import sys; sys.exit(sys.version_info < (3, 11) or sys.maxsize < 2**32)" >nul 2>&1
if not errorlevel 1 set PYTHON=%*
exit /b 0

# PYTHON_LAUNCHER
# The batch section exits before this code. Its Python command runs the launcher.
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener
import webbrowser


HOST = "127.0.0.1"
urlopen = build_opener(ProxyHandler({})).open  # these addresses are on this computer, never behind a proxy
LOCAL = Path(".ai-office")
SKIP_CLIS = LOCAL / "skip-clis"  # written when the user declines; delete it to be asked again
WINGET = ["winget", "install", "-e", "--source", "winget", "--silent",
          "--accept-package-agreements", "--accept-source-agreements", "--id"]
POWERSHELL = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command"]
# command: (name shown, path override, how its vendor says to install it)
CLIS = {
    "claude": ("Claude", "AI_OFFICE_CLAUDE_BIN", [*POWERSHELL, "irm https://claude.ai/install.ps1 | iex"]),
    "codex": ("GPT (Codex)", "AI_OFFICE_CODEX_BIN", ["npm", "install", "-g", "@openai/codex"]),
    "agy": ("Gemini (Antigravity)", "AI_OFFICE_AGY_BIN",
            [*POWERSHELL, "irm https://antigravity.google/cli/install.ps1 | iex"]),
}


def refresh_path():
    """Pick up folders that installers added to PATH after this window was opened."""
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
        found += [os.path.expandvars(p) for p in (
            r"%USERPROFILE%\.local\bin", r"%LOCALAPPDATA%\agy\bin", r"%APPDATA%\npm",
            r"%ProgramFiles%\nodejs", r"%ProgramFiles%\Git\cmd")]
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(p for p in found if p))


def install(command):
    """Run an installer in this window. True when it reports success."""
    program = shutil.which(command[0])
    if program is None:
        return False
    try:
        done = subprocess.run([program, *command[1:]]).returncode == 0
    except OSError:
        done = False
    refresh_path()
    return done


def node_ready():
    program = shutil.which("node")
    if program is None:
        return False
    try:
        version = subprocess.run([program, "--version"], capture_output=True, text=True).stdout
        return int(version.strip().lstrip("v").split(".")[0]) >= 22
    except (OSError, ValueError):
        return False


def declined(seconds=10):
    """Wait a moment for N. Anything else, or no key at all, means go ahead."""
    if os.name != "nt" or not sys.stdin.isatty():
        return False
    import msvcrt
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if msvcrt.kbhit():
            return msvcrt.getwch().lower() == "n"
        time.sleep(0.05)
    return False


def setup():
    refresh_path()
    if not node_ready():
        print("[3/4] Chưa có Node.js 22. Đang tải và cài. Nếu Windows hỏi quyền, chọn Yes...", flush=True)
        install([*WINGET, "OpenJS.NodeJS.LTS"])
        if not node_ready():
            raise RuntimeError("Chưa cài được Node.js. Hãy cài bản 22 trở lên từ https://nodejs.org rồi chạy lại run.bat.")
    if shutil.which("git") is None:
        print("[3/4] Chưa có Git. Đang tải và cài...", flush=True)
        install([*WINGET, "Git.Git"])
        if shutil.which("git") is None:
            print("Chưa cài được Git. AI Office vẫn chạy, nhưng AI chưa sửa được dự án Git.", flush=True)
    missing = [c for c, (_, override, _) in CLIS.items() if not os.environ.get(override) and shutil.which(c) is None]
    if not missing or SKIP_CLIS.exists():
        return
    print("[4/4] Sẽ cài từ trang chính thức: " + ", ".join(CLIS[c][0] for c in missing) + ".", flush=True)
    print("      Nhấn N trong 10 giây để bỏ qua, phím khác để cài ngay.", flush=True)
    if declined():
        SKIP_CLIS.touch()
        print(f"Đã bỏ qua. Muốn được hỏi lại, xóa tệp {SKIP_CLIS}.", flush=True)
        return
    for command in missing:
        name, _, installer = CLIS[command]
        print(f"Đang cài {name}...", flush=True)
        install(installer)
        print(f"{name}: " + ("đã cài." if shutil.which(command) else "chưa cài được, lần chạy sau sẽ thử lại."), flush=True)


def make_program():
    """Build AI Office.exe with the compiler that is part of Windows. Without it run.bat still does everything."""
    root = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET"
    compiler = next((c for f in ("Framework64", "Framework") if (c := root / f / "v4.0.30319" / "csc.exe").exists()), None)
    source, icon, program, stamp = Path("launcher/AIOffice.cs"), Path("launcher/icon.ico"), Path("AI Office.exe"), LOCAL / "program-stamp"
    if os.name != "nt" or compiler is None:
        return
    try:
        old = Path("AI Office.old.exe")
        old.unlink(missing_ok=True)
        version = hashlib.sha256(source.read_bytes() + icon.read_bytes()).hexdigest()
        if program.exists() and stamp.exists() and stamp.read_text() == version:
            return
        made = LOCAL / "AI Office.exe"
        done = subprocess.run([compiler, "/nologo", "/target:winexe", "/optimize", "/codepage:65001", f"/out:{made}", f"/win32icon:{icon}",
                               "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.Core.dll", "/r:Microsoft.CSharp.dll", str(source)],
                              capture_output=True, text=True, errors="replace")
        if done.returncode:
            print("Chưa tạo được AI Office.exe:", (done.stdout + done.stderr).strip()[-600:], flush=True)
            return
        if program.exists():
            program.replace(old)  # works while it runs; the new one is used from the next start
        made.replace(program)
        stamp.write_text(version)
        subprocess.run([str(program.resolve()), "--register"], timeout=30)
        print("Đã tạo AI Office.exe. Từ lần sau chỉ cần bấm đúp tệp đó, không cần mở run.bat.", flush=True)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Chưa tạo được AI Office.exe: {error}. run.bat vẫn dùng được như cũ.", flush=True)


def stop_with_parent():
    """AI Office.exe holds the other end of our input. When it closes that, or dies, stop as with Ctrl+C."""
    try:
        while os.read(0, 1024):
            pass
    except OSError:
        pass
    if os.name == "nt":
        os.kill(0, signal.CTRL_C_EVENT)  # everyone in this hidden console
    else:
        signal.raise_signal(signal.SIGINT)


def show_sign_ins(backend_url):
    """Print who is signed in. True when at least one assistant is ready."""
    try:
        request = Request(backend_url + "/api/chat/logins", headers={"X-AI-Office": "1"})
        with urlopen(request, timeout=60) as response:
            accounts = json.load(response)
    except (OSError, ValueError):
        return True  # the page itself shows what is wrong
    names = {"claude": "Claude", "gpt": "GPT", "gemini": "Gemini"}
    for account in accounts:
        state = "đã đăng nhập" if account["signed_in"] else "chưa đăng nhập" if account["installed"] else "chưa cài"
        print(f"  {names[account['id']]}: {state}", flush=True)
    return any(account["signed_in"] for account in accounts)


# Browsers built on Chromium can show one address in a window of its own.
APP_WINDOW = {"chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe", "browser.exe"}  # the last is Cốc Cốc


def default_browser():
    """Path of the user's default browser on Windows, or None."""
    if os.name != "nt":
        return None
    import winreg
    try:
        choice = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, choice) as key:
            name = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, name + r"\shell\open\command") as key:
            command = os.path.expandvars(winreg.QueryValueEx(key, "")[0]).strip()
    except OSError:
        return None
    return command[1:].split('"', 1)[0] if command.startswith('"') else command.split(" ", 1)[0]


def installed_app(url):
    """Shortcut of AI Office when the user installed it from the browser, which lets it drop the title bar."""
    menu = os.getenv("APPDATA")
    if os.name != "nt" or not menu or ":8080/" not in url:  # the installed app always opens the usual port
        return None
    try:
        for link in (Path(menu) / "Microsoft" / "Windows" / "Start Menu" / "Programs").rglob("AI Office*.lnk"):
            if "--app-id".encode("utf-16-le") in link.read_bytes():  # made by a browser, not by hand
                return link
    except OSError:
        pass
    return None


def first_time(name):
    """True once on this computer."""
    try:
        LOCAL.mkdir(exist_ok=True)
        with (LOCAL / name).open("x"):
            return True
    except OSError:
        return False


def open_window(url):
    """Open AI Office in its own window, without tabs or an address bar.

    It must be the user's default browser: the page keeps its tasks and settings in that browser.
    """
    if os.getenv("AI_OFFICE_WINDOW") != "tab" and (link := installed_app(url)):
        try:
            os.startfile(link)
            return
        except OSError:
            pass
    browser = default_browser()
    if browser and Path(browser).name.lower() in APP_WINDOW and os.getenv("AI_OFFICE_WINDOW") != "tab":
        if ":8080/" in url and "#" not in url and first_time("install-offered"):
            # Edge and Chrome paint this window's title bar in a colour of their own. Only an installed app gets the page's
            # colour, and only a normal tab can install, so the first time the page opens there and offers it.
            webbrowser.open(url + "?install=1")
            return
        try:
            subprocess.Popen([browser, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            pass
    try:
        webbrowser.open(url)
    except webbrowser.Error:
        print("Hãy mở địa chỉ trên trong trình duyệt.", flush=True)


def available_port(port):
    with socket.socket() as listener:
        try:
            listener.bind((HOST, port))
        except OSError as error:
            raise RuntimeError(f"Cổng {port} đang được dùng. Hãy đóng cửa sổ run.bat cũ hoặc đổi cổng.") from error


def already_running(backend_url, frontend_url):
    """True when both ports are answered by an AI Office that was started before."""
    try:
        with urlopen(backend_url + "/health", timeout=2) as response:
            if json.load(response) != {"status": "ok"}:
                return False
        with urlopen(frontend_url, timeout=2) as response:
            return b"AI Office" in response.read()
    except (OSError, ValueError):
        return False


def wait_for_server(process, url, name):
    deadline = time.monotonic() + 120  # the first start is slow while Windows scans the new files
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} tắt trước khi khởi động xong.")
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.25)
    raise RuntimeError(f"{name} không khởi động được trong 2 phút.")


def local_environment(backend_port):
    env = os.environ.copy()
    env.pop("PYTHONUTF8", None)  # only for this window's messages
    env["AI_OFFICE_PYTHON"] = sys.executable  # runs the terminals of the editor page
    if "MCP_SERVERS_JSON" not in env:
        if not env.get("MCP_WORD_WORKSPACE"):
            workspace = LOCAL / "word"
            workspace.mkdir(parents=True, exist_ok=True)
            env["MCP_WORD_WORKSPACE"] = str(workspace.resolve())
        token = env.get("MCP_BRIDGE_TOKEN") or secrets.token_urlsafe(32)
        env["MCP_BRIDGE_TOKEN"] = token
        env["MCP_OFFICE_TOKEN"] = token
        env.setdefault("MCP_ALLOW_LOOPBACK", "true")
        files = {name: {f"{name}_read": "read", "office_list": "read"} for name in ("word", "excel", "powerpoint", "pdf")}
        for name in ("word", "excel", "powerpoint"):
            files[name][f"{name}_write"] = "write"
        files["word"]["word_edit"] = files["powerpoint"]["powerpoint_edit"] = files["excel"]["excel_chart"] = "write"
        files["data"] = {"office_list": "read", "docs_search": "read", "table_describe": "read", "table_query": "read", "calculate": "read"}
        names = {"word": "Word", "excel": "Excel", "powerpoint": "PowerPoint", "pdf": "PDF", "data": "Phân tích số liệu", "notion": "Notion"}
        grants = {**files, "notion": {"notion_search": "read", "notion_read": "read", "notion_rows": "read",
                                      "notion_append": "write", "notion_create": "write"}}
        env["MCP_SERVERS_JSON"] = json.dumps([{
            "id": name,
            "name": names[name] + " (local)",
            "url": f"http://{HOST}:{backend_port}/mcp/{name}",
            "tokenEnv": "MCP_OFFICE_TOKEN",
            "grants": {"general:0": tools},
        } for name, tools in grants.items()])
    return env


def main():
    processes = []
    try:
        backend_port = int(os.getenv("AI_OFFICE_BACKEND_PORT", "8000"))
        frontend_port = int(os.getenv("WORKFLOW_LAB_PORT", "8080"))
        if backend_port == frontend_port or not all(1 <= port <= 65535 for port in (backend_port, frontend_port)):
            raise ValueError("Hãy chọn hai cổng khác nhau từ 1 đến 65535.")
        backend_url = f"http://{HOST}:{backend_port}"
        frontend_url = f"http://{HOST}:{frontend_port}/workflow-lab/"
        if already_running(backend_url, frontend_url):
            print("AI Office đang chạy sẵn. Mở lại cửa sổ của nó.", flush=True)
            if os.getenv("AI_OFFICE_NO_BROWSER") != "1":
                open_window(frontend_url + os.getenv("AI_OFFICE_PAGE", ""))
            return 0
        if os.getenv("AI_OFFICE_OPEN_ONLY") == "1":
            return 1
        available_port(backend_port)
        available_port(frontend_port)
        LOCAL.mkdir(exist_ok=True)
        hidden = os.getenv("AI_OFFICE_HIDDEN") == "1"  # started by AI Office.exe, without a window to ask anything in
        if hidden:
            refresh_path()
            if not node_ready():
                return 3  # AI Office.exe then opens the setup in a window
        elif os.getenv("AI_OFFICE_NO_SETUP") != "1":
            setup()
        make_program()
        if os.getenv("AI_OFFICE_SETUP_ONLY") == "1":
            return 0
        quiet = {"stdin": subprocess.DEVNULL} if hidden else {}
        env = local_environment(backend_port)
        with (LOCAL / "backend.log").open("w", encoding="utf-8") as log:
            backend = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "backend.app.main:app",
                 "--host", HOST, "--port", str(backend_port)],
                env=env, stdout=log, stderr=subprocess.STDOUT, **quiet,
            )
        processes.append(backend)
        wait_for_server(backend, backend_url + "/health", "Backend")
        frontend = subprocess.Popen(
            [shutil.which("node") or "node", "frontend/workflow-lab-server/local.mjs"], env=env, **quiet,
        )
        processes.append(frontend)
        if hidden:
            threading.Thread(target=stop_with_parent, daemon=True).start()
        wait_for_server(frontend, frontend_url, "Frontend")
        print("Tài khoản AI:", flush=True)
        if not show_sign_ins(backend_url):
            frontend_url += "#accounts"
            print("Trang Kết nối sẽ mở. Bấm Đăng nhập ở AI bạn muốn dùng.", flush=True)
        print(f"AI Office đã sẵn sàng: {frontend_url}", flush=True)
        if not hidden:
            print("Giữ cửa sổ này trong lúc dùng. Nhấn Ctrl+C để tắt.", flush=True)
        if os.getenv("AI_OFFICE_NO_BROWSER") != "1":
            open_window(frontend_url)
        while True:
            if backend.poll() is not None:
                raise RuntimeError("Backend đã dừng.")
            if frontend.poll() is not None:
                return frontend.returncode
            time.sleep(0.5)
    except KeyboardInterrupt:
        for process in processes:  # Ctrl+C reached them too; let the backend stop its AI programs first
            try:
                process.wait(timeout=8)
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                break
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"AI Office: {error}", file=sys.stderr)
        log = LOCAL / "backend.log"
        if log.exists():
            print("Cuối nhật ký .ai-office/backend.log:", file=sys.stderr)
            print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]), file=sys.stderr)
        return 1
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


sys.exit(main())
