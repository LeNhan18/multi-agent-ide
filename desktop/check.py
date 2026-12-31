"""Starts the packed desktop app, uses it like a person would, and makes sure that it leaves nothing behind.

    <bundle python> check.py <program> [folder for screenshots]
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

from playwright.sync_api import sync_playwright

program, shots = sys.argv[1], Path(sys.argv[2] if len(sys.argv) > 2 else "shots")
port = 9333
fetch = build_opener(ProxyHandler({})).open
extra = ["--no-sandbox"] if sys.platform.startswith("linux") else []


def answers(url: str) -> bytes | None:
    try:
        return fetch(url, timeout=2).read()
    except OSError:
        return None


def main() -> None:
    shots.mkdir(exist_ok=True)
    began = time.monotonic()
    app = subprocess.Popen([program, f"--remote-debugging-port={port}", *extra])
    while time.monotonic() - began < 150:
        if app.poll() is not None:
            sys.exit(f"the app ended with {app.returncode}")
        found = answers(f"http://127.0.0.1:{port}/json")
        if found and any("/workflow-lab/" in t["url"] for t in json.loads(found)):
            break
        time.sleep(0.3)
    else:
        sys.exit("no window")
    print(f"look window after {time.monotonic() - began:.1f} s")
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        page = next(q for c in browser.contexts for q in c.pages if "/workflow-lab/" in q.url)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.wait_for_function("document.querySelector('.ide-nav')?.offsetWidth > 0", timeout=30_000)
        page.wait_for_timeout(3000)
        print("look", page.evaluate("({c: document.documentElement.className, size: [innerWidth, innerHeight], right: windowInset(), left: windowLeft(), install: document.getElementById('install').hidden})"))
        page.screenshot(path=shots / "1-tong-quan.png")
        page.click("[data-ide=chat]")
        page.wait_for_timeout(3500)
        chat = next(f for f in page.frames if "/chat" in f.url)
        chat.wait_for_selector("#text", timeout=15_000)
        print("look chat in the window", chat.url, chat.evaluate("[innerWidth, innerHeight, document.querySelectorAll('#picks input').length]"))
        page.screenshot(path=shots / "2-chat.png")
        page.click("[data-ide=editor]")
        page.wait_for_timeout(2500)
        page.screenshot(path=shots / "3-soan-thao.png")
        if os.environ.get("CHECK_INSTALL"):
            for name in ("claude", "gpt", "gemini"):
                page.evaluate("n => fetch('/api/local/cli/' + n + '/install', {method: 'POST'})", name)
            until, state = time.monotonic() + 400, []
            while time.monotonic() < until:
                page.wait_for_timeout(4000)
                state = page.evaluate("fetch('/api/local/cli/accounts').then(r => r.json())")["accounts"]
                if state and not any(s["installing"] for s in state):
                    break
            print("look installed", [(s["id"], s["installed"], s["problem"][-300:]) for s in state])
        print("look errors", errors)
        node = subprocess.run(["node", str(Path(__file__).parents[1] / "frontend/workflow-lab-server/tests/smoke.js")])
        assert node.returncode == 0 and not errors
        ports = page.evaluate("[location.port, new URL(document.getElementById('chat-frame').src).port]")
    subprocess.run([program, "--quit", *extra], timeout=60)
    app.wait(30)
    time.sleep(1)
    assert not any(answers(f"http://127.0.0.1:{p}/") for p in ports), "a server is still running"
    print("look quit with", app.returncode, "and nothing left")


main()
