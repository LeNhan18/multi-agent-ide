"""The backend as the desktop app starts it: python -I backend/desktop.py <port>.

It ends when the app closes our input, or dies, so nothing is left running behind the user's back.
"""
import os
from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # -I leaves out everything but Python's own folders


def _stop_with_app(server) -> None:
    # Programs started later would inherit our input and may wait on it, so it moves out of their reach
    ours = os.dup(0)
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)

    def wait() -> None:
        try:
            while os.read(ours, 1024):
                pass
        except OSError:
            pass
        server.should_exit = True
        last = threading.Timer(8, os._exit, (0,))  # something hangs: leave anyway
        last.daemon = True
        last.start()

    threading.Thread(target=wait, daemon=True).start()


def main() -> None:
    import uvicorn

    server = uvicorn.Server(uvicorn.Config("backend.app.main:app", host="127.0.0.1", port=int(sys.argv[1]),
                                           timeout_graceful_shutdown=2))
    _stop_with_app(server)
    server.run()


if __name__ == "__main__":
    main()
