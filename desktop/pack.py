"""Collects what the desktop app carries: this project's files and a Python of its own with every package.

Needs uv (https://docs.astral.sh/uv/). Run it on the system the app is for:  python pack.py [x86_64|aarch64]
"""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys
import tomllib

HERE = Path(__file__).resolve().parent
ROOT, OUT = HERE.parent, HERE / "bundle"
WINDOWS = os.name == "nt"


def run(*command: object) -> None:
    subprocess.run([str(c) for c in command], check=True)


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    files = OUT / "app-files"
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "tests", "node_modules", ".next")
    shutil.copytree(ROOT / "backend", files / "backend", ignore=skip)
    for name in ("config", "templates", "frontend/public", "frontend/workflow-lab-server"):
        shutil.copytree(ROOT / name, files / name, ignore=skip)
    for name in ("LICENSE", "README.md"):
        if (ROOT / name).exists():
            shutil.copy(ROOT / name, files / name)
    shutil.copy(ROOT / "frontend/public/workflow-lab/icon-512.png", HERE / "icon.png")

    arch = sys.argv[1] if len(sys.argv) > 1 else {"arm64": "aarch64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())
    system = "windows" if WINDOWS else "macos" if sys.platform == "darwin" else "linux"
    store = HERE / "python-store"
    shutil.rmtree(store, ignore_errors=True)
    run("uv", "python", "install", "--no-bin", "--install-dir", store, f"cpython-3.13-{system}-{arch}")
    made = next(p for p in store.iterdir() if p.is_dir() and not p.is_symlink() and p.name.startswith("cpython-3.13."))
    shutil.move(made, OUT / "python")
    python = OUT / "python" / ("python.exe" if WINDOWS else "bin/python3")
    needs = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["dependencies"]
    run("uv", "pip", "install", "--python", python, "--break-system-packages", "--link-mode", "copy", *needs)

    # Leave out what only building and testing Python needs
    lib = OUT / "python" / ("Lib" if WINDOWS else "lib/python3.13")
    for name in ("test", "idlelib", "ensurepip", "turtledemo", "lib2to3"):
        shutil.rmtree(lib / name, ignore_errors=True)
    for name in ("include", "share"):
        shutil.rmtree(OUT / "python" / name, ignore_errors=True)
    # Compiled once here: the installed folder may be read-only, and the first start is faster
    subprocess.run([str(python), "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", str(lib), str(files / "backend")])
    run(python, "-I", "-c", "import fastapi, langgraph, docx, openpyxl, pptx, pypdf, reportlab, PIL, playwright, imageio_ffmpeg, lxml, uvicorn; print('packages ok')")


if __name__ == "__main__":
    main()
