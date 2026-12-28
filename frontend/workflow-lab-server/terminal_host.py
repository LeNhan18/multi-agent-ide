"""One terminal: a shell on a pseudo-terminal, driven by JSON lines on stdin and stdout.

In:  {"d": base64 bytes typed}   {"r": [columns, rows]}
Out: {"d": base64 bytes printed}  {"x": exit code}

The shell ends when stdin closes, so nothing is left running when AI Office stops.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import threading


def send(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def output(data: bytes) -> None:
    send({"d": base64.b64encode(data).decode("ascii")})


def commands():
    for line in sys.stdin.buffer:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if "d" in message:
            yield base64.b64decode(message["d"]), None
        elif "r" in message:
            yield b"", (int(message["r"][0]), int(message["r"][1]))


def windows(cwd: str, columns: int, rows: int) -> int:
    from winpty import PtyProcess  # pywinpty, installed on Windows only

    shell = shutil.which("pwsh") or shutil.which("powershell") or os.environ.get("COMSPEC", "cmd.exe")
    args = [shell] if shell.lower().endswith("cmd.exe") else [shell, "-NoLogo"]
    process = PtyProcess.spawn(args, cwd=cwd, dimensions=(rows, columns))

    def feed() -> None:
        for data, size in commands():
            if size:
                process.setwinsize(size[1], size[0])
            else:
                process.write(data.decode("utf-8", "replace"))
        process.terminate(force=True)

    threading.Thread(target=feed, daemon=True).start()
    while True:
        try:
            output(process.read(65536).encode("utf-8", "replace"))
        except EOFError:
            break
    return process.exitstatus or 0


def posix(cwd: str, columns: int, rows: int) -> int:
    import fcntl
    import pty
    import signal
    import struct
    import termios

    shell = os.environ.get("SHELL") or "/bin/sh"
    pid, master = pty.fork()
    if pid == 0:
        os.chdir(cwd)
        os.environ["TERM"] = "xterm-256color"
        os.execvp(shell, [shell])

    def resize(size: tuple[int, int]) -> None:
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", size[1], size[0], 0, 0))

    def feed() -> None:
        for data, size in commands():
            if size:
                resize(size)
            while data:
                data = data[os.write(master, data):]
        try:
            os.killpg(pid, signal.SIGHUP)
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    resize((columns, rows))
    threading.Thread(target=feed, daemon=True).start()
    while True:
        try:
            data = os.read(master, 65536)
        except OSError:  # Linux reports the end of a terminal as an error
            break
        if not data:
            break
        output(data)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


if __name__ == "__main__":
    folder, width, height = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    send({"x": (windows if os.name == "nt" else posix)(folder, width, height)})
