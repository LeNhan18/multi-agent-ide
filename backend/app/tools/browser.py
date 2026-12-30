"""A real browser window that an assistant can use while the user watches, inside AI Office or in the window itself.

It drives the installed Edge or Chrome with a profile of its own, so the user's everyday browser stays out of reach.
Pages are given to the assistant as text with numbered elements, which costs far less than pictures. What sends, buys,
deletes or agrees waits for the user's yes, and passwords and card numbers are typed by the user only.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Dialog, ElementHandle, Page

T = TypeVar("T")
PAGE_CHARS = 6_000   # of a page in one result
MORE_CHARS = 18_000  # when the assistant reads on: it wants the whole page, and every extra round costs more than the text
MAX_STEPS = 12
MAX_TABS = 8
AWAY = -32_000  # where the window waits while its picture is shown inside AI Office
SIZE = (1280, 900)
KEYS = {"Enter", "Escape", "Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown"}


class BrowserError(ValueError):
    """The message is shown to the user and to the assistant."""


class Picture:
    """What one tab looks like now. The browser sends a new picture only when something on the page changed."""

    def __init__(self, page: Page) -> None:
        self.page, self.session, self.n, self.data = page, None, 0, b""
        self.width, self.height = SIZE
        self.new, self.asked = asyncio.Event(), time.monotonic()

    def put(self, data: bytes) -> None:
        if data != self.data:
            self.data, self.n = data, time.time_ns() // 1_000_000  # never repeats, also not in the next picture of this chat
            self.new.set()


class NeedsYes(Exception):
    """A step that only the user may allow. ``args`` is what to do once they have."""

    def __init__(self, request: dict) -> None:
        super().__init__(request["label"])
        self.request = request


# The page as text. Every element that can be used gets a number; window.__ao keeps them for the next step.
_READ = r"""() => {
  const list = window.__ao = [], out = [], seen = new Set();
  const USE = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[contenteditable=""],[contenteditable=true],[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=radio],[role=option],[role=switch],[role=combobox],[role=textbox],[role=searchbox],[onclick]';
  const SKIP = /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SVG|HEAD)$/i, clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const shown = e => e.checkVisibility ? e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) : e.offsetParent !== null;
  const add = t => { if (t) out.push(t) }, line = () => { if (out.length && out.at(-1) !== '\n') out.push('\n') };
  const walk = node => {
    if (node.nodeType === 3) return add(clean(node.data));
    if (node.nodeType !== 1 || SKIP.test(node.tagName) || seen.has(node)) return;
    if (!shown(node) && getComputedStyle(node).display !== 'contents') return;
    if (node.tagName === 'IFRAME') { line(); add('(khung nhúng ' + clean(node.title || node.src).slice(0, 80) + ')'); return line() }
    if (node.matches(USE) && !(node.matches('[onclick]:not(a,button)') && node.querySelector(USE))) {
      list.push(node); const f = window.__aoAbout(node);
      return add('[' + list.length + ' ' + f.kind + (f.name ? ' "' + f.name.slice(0, 120) + '"' : '') + (f.state ? ' ' + f.state : '') + ']');
    }
    const cell = /^T[DH]$/.test(node.tagName), block = !cell && !/^inline/.test(getComputedStyle(node).display), h = /^H[1-6]$/.test(node.tagName);
    if (block) line(); if (h) add('#'.repeat(+node.tagName[1]));
    if (node.tagName === 'IMG' && node.alt) add('(hình: ' + clean(node.alt).slice(0, 80) + ')');
    for (const child of (node.shadowRoot || node).childNodes) walk(child);
    if (cell && node.nextElementSibling) add('|'); else if (block) line();
  };
  for (const box of document.querySelectorAll('dialog[open],[role=dialog],[role=alertdialog]')) if (shown(box) && !seen.has(box)) { line(); add('HỘP THOẠI ĐANG MỞ:'); walk(box); seen.add(box); line() }
  if (document.body) walk(document.body);
  return out.join(' ').replace(/ ?\n ?/g, '\n').trim();
}"""

# What an element is, in one place, so the numbers, the question to the user and the check afterwards agree.
_ABOUT = r"""() => { window.__aoAbout = e => {
  const clean = t => (t || '').replace(/\s+/g, ' ').trim(), tag = e.tagName.toLowerCase(), type = (e.getAttribute('type') || '').toLowerCase(), role = e.getAttribute('role') || '';
  const by = (e.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => i && document.getElementById(i)?.innerText).join(' ');
  const press = tag === 'input' && /^(submit|button|image|reset)$/.test(type), tick = /^(checkbox|radio)$/.test(type) || /^(checkbox|radio|switch)$/.test(role);
  const field = !press && !tick && (/^(input|textarea|select)$/.test(tag) || e.isContentEditable || /^(textbox|searchbox)$/.test(role));
  const label = clean(e.getAttribute('aria-label')) || clean(by) || clean([...(e.labels || [])].map(l => { const copy = l.cloneNode(true); copy.querySelectorAll('select,textarea,input,button').forEach(x => x.remove()); return copy.textContent }).join(' '));
  const own = field ? e.getAttribute('placeholder') || e.getAttribute('title') || e.getAttribute('name') : press ? e.value || e.alt || (type === 'submit' ? 'Submit' : '') : e.innerText || e.getAttribute('title') || e.querySelector('img[alt]')?.alt || e.querySelector('svg title')?.textContent;
  const href = tag === 'a' ? e.getAttribute('href') || '' : '', link = tag === 'a' && !!href && !/^(#|javascript:)/i.test(href.trim());
  const about = [type, e.name, e.id, e.getAttribute('autocomplete'), label, e.getAttribute('placeholder')].join(' ').toLowerCase();
  const secret = field && (type === 'password' || /\bcc-|one-time-code|current-password|new-password|card.?num|cvv|cvc|\botp\b|số thẻ|mã thẻ|mật khẩu|mã xác (thực|minh)|passcode|\bpin\b/.test(about));
  const value = secret ? (e.value ? '(đã điền)' : '') : tag === 'select' ? clean(e.selectedOptions[0]?.text) : field ? clean(e.value ?? e.innerText) : '';
  const form = e.form || e.closest('form');
  const kind = tag === 'select' ? 'chọn' : field ? (secret ? 'ô bí mật' : 'ô') : tick ? 'đánh dấu' : link ? 'link' : 'nút';
  const options = tag === 'select' ? ' trong: ' + [...e.options].slice(0, 25).map(o => clean(o.text)).join(' / ') : '';
  return {kind, name: label || clean(own), secret, field, link, tick, file: type === 'file',
    state: [e.disabled || e.getAttribute('aria-disabled') === 'true' ? 'bị khóa' : '', tick && (e.checked || e.getAttribute('aria-checked') === 'true') ? 'đã chọn' : '', field && value ? '= "' + value.slice(0, 80) + '"' + options : options].filter(Boolean).join(' '),
    submits: !field && !link && !tick && !!form && (form.getAttribute('method') || '').toLowerCase() === 'post' && (press ? type !== 'reset' && type !== 'button' : tag === 'button' && type !== 'button' && type !== 'reset'),
    search: field && (type === 'search' || /^(searchbox|combobox)$/.test(role) || !!e.closest('[role=search]') || /\b(q|query|search|keyword)\b|tìm|tra cứu/.test(about) || (form?.getAttribute('method') || '').toLowerCase() === 'get')};
} }"""

# Filled-in fields around the button, so the user sees what they are about to send
_FILLED = r"""e => { const box = e.form || e.closest('form,[role=dialog],dialog') || document;
  return [...box.querySelectorAll('input:not([type=hidden]),textarea,select,[contenteditable=true],[contenteditable=""]')].map(window.__aoFull).filter(Boolean).slice(0, 20) }"""
_FULL = r"""() => { window.__aoFull = e => { const a = window.__aoAbout(e); if (a.tick) return a.state.includes('đã chọn') ? '☑ ' + a.name : '';
  const v = a.secret ? (e.value ? '(bạn đã điền)' : '') : e.tagName === 'SELECT' ? e.selectedOptions[0]?.text : e.value ?? e.innerText; return a.field && v && v.trim() ? (a.name || 'Ô không tên').slice(0, 80) + ': ' + v.trim().slice(0, 1500) : '' } }"""

_RISKY = re.compile(
    r"\b(?:gửi|đăng (?:bài|tin|ký)|mua|thanh toán|đặt|trả tiền|chuyển (?:tiền|khoản)|xóa|xoá|hủy|huỷ|xác nhận|đồng ý|chấp nhận|cho phép|cấp quyền|lưu|cập nhật|"
    r"công khai|xuất bản|chia sẻ|theo dõi|kết bạn|ủng hộ|nộp|hoàn tất|hoàn thành|bình luận|trả lời|tiếp tục|send|submit|post|publish|tweet|buy|purchase|pay|"
    r"order|check ?out|book|reserve|delete|remove|cancel|confirm|agree|accept|allow|authori[sz]e|grant|save|update|share|follow|subscribe|unsubscribe|"
    r"sign up|register|donate|transfer|apply|comment|reply|invite|install|proceed|continue)\b|^(?:đăng|có|ok|yes|like|thích)$", re.I)
_RISKY_LINK = re.compile(r"\b(?:xóa|xoá|hủy|huỷ|xác nhận|thanh toán|delete|remove|unsubscribe|confirm|deactivate|pay now)\b", re.I)


def risky(about: dict) -> bool:
    """Whether pressing this could send, buy, delete or agree to something. In doubt, the user is asked."""
    if about["field"] or about["tick"]:
        return False
    if about["link"]:
        return bool(_RISKY_LINK.search(about["name"]))
    return about["submits"] or not about["name"] or bool(_RISKY.search(about["name"]))


def _own_ports() -> set[int]:
    return {int(p) for p in (os.getenv("AI_OFFICE_BACKEND_PORT") or "8000", os.getenv("WORKFLOW_LAB_PORT") or "8080", "8000", "8080") if p.isdigit()}


def is_own(url: str) -> bool:
    """AI Office itself: there an assistant could approve its own work."""
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").rstrip("."), parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return True
    return port in _own_ports() and (host in ("localhost", "0.0.0.0", "::1", "::", "[::1]") or host.endswith(".localhost") or host.startswith(("127.", "::ffff:")))


def check_url(url: str) -> str:
    url = url.strip()
    if not re.match(r"[a-z][a-z0-9+.-]*://", url, re.I):
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        host = None
    if not host or parts.scheme.lower() not in ("http", "https") or parts.username or parts.password:
        raise BrowserError("Chỉ mở được địa chỉ http hoặc https bình thường.")
    if is_own(url):
        raise BrowserError("Không được mở chính AI Office trong trình duyệt này.")
    if len(url) > 1000:
        raise BrowserError("Địa chỉ quá dài. Hãy mở trang gốc rồi bấm tới chỗ cần xem.")
    return url


class Browser:
    """One window for the whole app, one tab per chat, on a thread with an event loop of its own."""

    def __init__(self, profile: Path) -> None:
        self.profile = profile
        self._loop: asyncio.AbstractEventLoop | None = None
        self._guard = threading.Lock()
        self._driver: Any = None
        self._context: BrowserContext | None = None
        self._tabs: dict[str, Page] = {}
        self._said: list[str] = []  # what the page's own message boxes said
        self._yes = False  # the user allowed the step that is running
        self._turn: asyncio.Lock | None = None
        self._pictures: dict[str, Picture] = {}
        self._marks: dict[str, dict] = {}  # where the assistant pressed last
        self._shown = False  # the window is on the screen, not only its picture
        self._size: tuple[int, int] | None = None  # shape of the panel that shows the page
        self._shapes: dict[Page, Any] = {}  # tabs that were given that shape; it lasts as long as the session kept here

    # ------------------------------------------------------------- for other threads
    def open(self, chat: str, url: str) -> str:
        return self._run(self._open(chat, check_url(url)))

    def read(self, chat: str, start: int = 0) -> str:
        return self._run(self._see(chat, max(start, 0)))

    def do(self, chat: str, steps: list) -> str:
        return self._run(self._do(chat, steps))

    def confirm(self, chat: str, request: dict) -> str:
        return self._run(self._confirm(chat, request))

    def shot(self, chat: str) -> bytes:
        return self._run(self._shot(chat))

    # ------------------------------------------------------------- for the picture inside AI Office
    def site(self, chat: str) -> str:
        """Address of the chat's tab, or "" without one."""
        page = self._tabs.get(chat)
        return "" if page is None or page.is_closed() or page.url == "about:blank" else page.url

    async def look(self, chat: str, after: int = 0) -> dict | None:
        """The tab as a picture newer than ``after``, or without one when nothing changed for a few seconds. None: no tab.

        It does not wait for a step that is running, so the user sees that step happen."""
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(self._look(chat, after), self._loop)) if self._loop and self.site(chat) else None

    async def act(self, chat: str, what: dict) -> str:
        """Something the user did themselves in the picture. Returns what they should know, if anything."""
        if not self._loop:
            raise BrowserError("Trang này đã đóng.")
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(self._one(self._act(chat, what)), self._loop))

    def close(self) -> None:
        if self._loop:
            self._run(self._close())

    def _run(self, work: Coroutine[Any, Any, T]) -> T:
        with self._guard:
            if self._loop is None:
                # Not the server's loop: starting the browser needs one that can start programs, which uvicorn's may not on Windows
                self._loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
                threading.Thread(target=self._loop.run_forever, name="browser", daemon=True).start()
        task = asyncio.run_coroutine_threadsafe(self._one(work), self._loop)
        try:
            return task.result(150)
        except TimeoutError as exc:
            task.cancel()
            raise BrowserError("Trình duyệt không trả lời. Hãy đóng cửa sổ đó rồi thử lại.") from exc

    async def _one(self, work: Coroutine[Any, Any, T]) -> T:
        self._turn = self._turn or asyncio.Lock()
        async with self._turn:
            try:
                return await work
            except (BrowserError, NeedsYes):
                raise
            except Exception as exc:
                if type(exc).__module__.startswith("playwright"):
                    raise BrowserError(_plain(exc)) from exc
                raise

    # ------------------------------------------------------------- the window
    async def _start(self) -> BrowserContext:
        if self._context:
            return self._context
        try:
            from playwright.async_api import Error, async_playwright
        except ImportError as exc:
            raise BrowserError("Chưa cài phần điều khiển trình duyệt. Hãy đóng AI Office rồi chạy lại run.bat.") from exc
        self._driver = self._driver or await async_playwright().start()
        self.profile.mkdir(parents=True, exist_ok=True, mode=0o700)
        path, hidden = os.getenv("AI_OFFICE_BROWSER"), os.getenv("AI_OFFICE_BROWSER_HIDDEN") == "1"
        ways: list[dict] = [{"executable_path": path}] if path else [{"channel": c} for c in (("msedge", "chrome") if sys.platform == "win32" else ("chrome", "msedge"))] + [{}]
        why = ""
        for way in ways:
            try:
                context = await self._driver.chromium.launch_persistent_context(
                    str(self.profile), headless=hidden, accept_downloads=False, timeout=45_000,
                    **({"viewport": {"width": SIZE[0], "height": SIZE[1]}} if hidden else
                       {"no_viewport": True, "args": [f"--window-position={AWAY},{AWAY}", f"--window-size={SIZE[0]},{SIZE[1]}"]}), **way)
                break
            except Error as exc:
                why = why or str(exc)
        else:
            if re.search(r"ProcessSingleton|already in use|existing browser session", why):
                raise BrowserError("Cửa sổ trình duyệt của AI Office còn mở từ lần trước. Hãy đóng nó rồi thử lại.")
            raise BrowserError("Không mở được trình duyệt. Máy cần có Microsoft Edge hoặc Google Chrome.")
        self._context, self._shown = context, False
        context.set_default_timeout(8_000)
        context.on("close", lambda *_: self._gone())
        await context.route(lambda url: is_own(url), lambda route: route.abort())
        return context

    def _gone(self) -> None:
        self._context = None
        self._tabs.clear()
        self._pictures.clear()
        self._marks.clear()
        self._shapes.clear()

    async def _close(self) -> None:
        if self._context:
            await self._context.close()
        if self._driver:
            await self._driver.stop()
            self._driver = None

    def _adopt(self, chat: str, page: Page) -> None:
        """Follow this tab, and any tab it opens."""
        self._tabs.pop(chat, None)
        self._tabs[chat] = page
        page.on("dialog", self._answer)
        page.on("popup", lambda new: self._adopt(chat, new))

    async def _answer(self, dialog: Dialog) -> None:
        if dialog.type == "beforeunload":
            await dialog.accept()
            return
        self._said.append(f"Trang hiện hộp thoại: “{dialog.message[:300]}”" + ("" if dialog.type == "alert" else ", đã đồng ý." if self._yes else ", đã bấm Hủy vì chưa có phép."))
        await (dialog.accept() if self._yes or dialog.type == "alert" else dialog.dismiss())

    async def _tab(self, chat: str) -> Page:
        page = self._tabs.get(chat)
        if page is None or page.is_closed():
            raise BrowserError("Chưa mở trang nào. Dùng browser_open trước.")
        return page

    # ------------------------------------------------------------- what an assistant can do
    async def _open(self, chat: str, url: str) -> str:
        context = await self._start()
        page = self._tabs.get(chat)
        if page is None or page.is_closed():
            blank = next((p for p in context.pages if p.url == "about:blank" and p not in self._tabs.values()), None)
            page = blank or await context.new_page()
            self._adopt(chat, page)
            for old in list(self._tabs)[:-MAX_TABS]:
                await self._tabs.pop(old).close()
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        return await self._see(chat)

    async def _settle(self, page: Page) -> None:
        """Wait until the text stops changing, but never long: some pages never rest."""
        from playwright.async_api import Error

        size = -1
        for _ in range(12):
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=15_000)
                now = await page.evaluate("document.body ? document.body.innerText.length : 0")
            except Error:  # it is moving to another page
                now = -2
            if now == size and now > 0:
                return
            size = now
            await asyncio.sleep(0.25)

    async def _see(self, chat: str, start: int = 0) -> str:
        page = await self._tab(chat)
        if not start:
            await self._settle(page)
            page = await self._tab(chat)  # a click may have opened another tab
        if is_own(page.url):
            await page.goto("about:blank")
            raise BrowserError("Không được mở chính AI Office trong trình duyệt này.")
        await page.evaluate(_ABOUT)
        text = await page.evaluate(_READ)
        said, self._said = self._said, []
        end = start + (MORE_CHARS if start else PAGE_CHARS)
        if start and text:  # the user watches: show about the part that is being read
            await page.evaluate("part => window.scrollTo({top: part * document.documentElement.scrollHeight, behavior: 'smooth'})", min(start / len(text), 1))
        more = f"\n[... còn {len(text) - end} ký tự: browser_read {{\"from\": {end}}} ...]" if end < len(text) else ""
        return "\n".join([*said, f"TRANG: {(await page.title())[:150]} | {page.url[:300]}", text[start:end] or "(trang trống hoặc chưa tải xong)"]) + more

    async def _element(self, page: Page, number: object) -> tuple[ElementHandle, dict]:
        if not isinstance(number, int) or isinstance(number, bool):
            raise BrowserError("Hãy dùng số trong ngoặc vuông của trang vừa đọc.")
        handle = (await page.evaluate_handle("n => (window.__ao || [])[n - 1] || null", number)).as_element()
        if handle is None or not await handle.evaluate("e => e.isConnected"):
            raise BrowserError(f"Số {number} không còn trên trang. Dùng browser_read để đọc lại.")
        return handle, await handle.evaluate("e => window.__aoAbout(e)")

    async def _do(self, chat: str, steps: list) -> str:
        if not steps or len(steps) > MAX_STEPS:
            raise BrowserError(f"Mỗi lần làm từ 1 tới {MAX_STEPS} bước.")
        page = await self._tab(chat)
        done: list[str] = []
        for step in steps:
            if self._tabs.get(chat) is not page:
                done.append("Trang mở sang thẻ mới nên các bước còn lại chưa làm.")
                break
            address = page.url
            try:
                done.append(await self._step(chat, page, step))
            except NeedsYes as ask:
                ask.request["done"] = done
                raise
            except BrowserError as exc:
                done.append(f"DỪNG: {exc}")
                break
            except Exception as exc:
                if not type(exc).__module__.startswith("playwright"):
                    raise
                done.append(f"DỪNG: {_plain(exc)}")
                break
            await asyncio.sleep(0.15)
            if page.url.split("#")[0] != address.split("#")[0] and step is not steps[-1]:
                done.append("Trang đã chuyển nên các bước còn lại chưa làm.")
                break
        return "\n".join(done) + "\n" + await self._see(chat)

    async def _step(self, chat: str, page: Page, step: object) -> str:
        if not isinstance(step, dict):
            raise BrowserError('Mỗi bước là một đối tượng, ví dụ {"click": 3}.')
        if "click" in step:
            handle, about = await self._element(page, step["click"])
            if about["file"]:
                raise BrowserError("Chọn tệp để tải lên là việc của người dùng.")
            if risky(about):
                raise await self._ask(page, handle, about, {"click": step["click"]})
            await self._mark(chat, page, handle)
            await handle.click()
            return f"Đã bấm “{about['name'][:80]}”."
        if "type" in step or "choose" in step:
            handle, about = await self._element(page, step.get("type", step.get("choose")))
            text = str(step.get("text", ""))
            if about["secret"]:
                raise BrowserError("Mật khẩu, mã xác thực và số thẻ do người dùng tự điền, ngay trong khung trang bên cạnh chat. Hãy nhờ họ điền rồi nhắn lại.")
            if "choose" in step:
                await handle.select_option(label=text)
                return f"Đã chọn “{text[:80]}”."
            if not about["field"]:
                raise BrowserError("Chỗ này không phải ô để điền.")
            await self._mark(chat, page, handle)
            await handle.fill(text)
            return f"Đã điền “{about['name'][:80]}”."
        if "key" in step:
            key = step["key"]
            if key not in KEYS:
                raise BrowserError(f"Chỉ bấm được các phím {', '.join(sorted(KEYS))}.")
            if key == "Enter":
                handle = (await page.evaluate_handle("() => { let e = document.activeElement; while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement; return e }")).as_element()
                about = await handle.evaluate("e => window.__aoAbout(e)") if handle else None
                if handle is None or about is None or (not about["search"] if about["field"] else risky(about)):
                    raise await self._ask(page, handle, about or {"name": ""}, {"key": "Enter"})
            await page.keyboard.press(key)
            return f"Đã bấm phím {key}."
        if "scroll" in step:
            await page.evaluate("d => window.scrollBy(0, d * innerHeight * 0.9)", -1 if step["scroll"] == "up" else 1)
            return "Đã cuộn."
        if "back" in step:
            await page.go_back(wait_until="domcontentloaded")
            return "Đã quay lại trang trước."
        if "wait" in step:
            await asyncio.sleep(min(max(float(step["wait"]) if isinstance(step["wait"], (int, float)) else 1, 0), 10))
            return "Đã chờ."
        raise BrowserError("Các bước dùng được: click, type, choose, key, scroll, back, wait.")

    async def _ask(self, page: Page, handle: ElementHandle | None, about: dict, step: dict) -> NeedsYes:
        await page.evaluate(_FULL)
        filled = await handle.evaluate(_FILLED) if handle else []
        return NeedsYes({"site": urlsplit(page.url).hostname or "", "page": (await page.title())[:150], "url": page.url, "label": about["name"][:120],
                         "press": "phím Enter" if "key" in step else "nút", "step": step, "filled": filled})

    async def _confirm(self, chat: str, request: dict) -> str:
        page = await self._tab(chat)
        step, changed = request["step"], BrowserError("Trang đã khác lúc xin phép nên mình chưa bấm gì. Hãy bấm Không rồi nhờ AI làm lại.")
        if page.url != request["url"]:
            raise changed
        if "click" in step:
            handle, about = await self._element(page, step["click"])
        else:
            handle = (await page.evaluate_handle("() => { let e = document.activeElement; while (e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement; return e }")).as_element()
            about = await handle.evaluate("e => window.__aoAbout(e)") if handle else {"name": ""}
        # The user said yes to exactly this button with exactly these values
        if about["name"][:120] != request["label"] or (handle and await handle.evaluate(_FILLED) != request["filled"]):
            raise changed
        self._yes = True
        try:
            await (handle.click() if "click" in step and handle else page.keyboard.press("Enter"))
            await self._settle(page)
        finally:
            self._yes = False
        now, said, self._said = self._tabs.get(chat, page), self._said, []
        return "\n".join([f"Đã bấm {request['press']} “{request['label'] or 'không tên'}” trên {request['site']}. Trang hiện giờ: {(await now.title())[:150] or now.url[:200]}.", *said])

    # ------------------------------------------------------------- the picture
    async def _look(self, chat: str, after: int) -> dict | None:
        page = self._tabs.get(chat)
        if page is None or page.is_closed():
            return None
        picture = self._pictures.get(chat)
        if picture is None or picture.page is not page:
            if picture:
                await self._stop(picture)
            picture = self._pictures[chat] = Picture(page)
            if self._size:
                with contextlib.suppress(Exception):
                    await self._fit(page, *self._size)
            await self._film(picture)
        picture.asked = time.monotonic()
        if picture.n <= after:
            picture.new.clear()
            try:
                await asyncio.wait_for(picture.new.wait(), 3 if picture.n else 1)
            except TimeoutError:  # nothing moved, or this tab is behind another one and is not drawn: look once
                with contextlib.suppress(Exception):
                    picture.put(await page.screenshot(type="jpeg", quality=60, scale="css", timeout=4_000))
        with contextlib.suppress(Exception):
            picture.width, picture.height = await asyncio.wait_for(page.evaluate("[innerWidth, innerHeight]"), 1)
        title = ""
        with contextlib.suppress(Exception):
            title = await asyncio.wait_for(page.title(), 1)
        return {"n": picture.n, "url": page.url[:2000], "title": title[:150], "width": picture.width, "height": picture.height, "shown": self._shown,
                "mark": self._marks.get(chat), "image": base64.b64encode(picture.data).decode() if picture.n > after else ""}

    async def _film(self, picture: Picture) -> None:
        async def frame(event: dict) -> None:
            picture.put(base64.b64decode(event["data"]))
            if time.monotonic() - picture.asked > 15:  # nobody is watching
                await self._stop(picture)
                return
            await asyncio.sleep(0.12)  # at most eight a second
            with contextlib.suppress(Exception):
                await picture.session.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

        with contextlib.suppress(Exception):  # without it, single pictures are taken
            picture.session = await picture.page.context.new_cdp_session(picture.page)
            picture.session.on("Page.screencastFrame", lambda event: asyncio.ensure_future(frame(event)))
            await picture.session.send("Page.startScreencast", {"format": "jpeg", "quality": 60, "maxWidth": 1600, "maxHeight": 1600})

    async def _stop(self, picture: Picture) -> None:
        for chat in [c for c, p in self._pictures.items() if p is picture]:
            del self._pictures[chat]
        if picture.session:
            with contextlib.suppress(Exception):
                await picture.session.detach()

    async def _mark(self, chat: str, page: Page, handle: ElementHandle) -> None:
        """Remember where the assistant presses or types, to point at it in the picture."""
        with contextlib.suppress(Exception):
            await handle.scroll_into_view_if_needed(timeout=2_000)
            box, size = await handle.bounding_box(), await page.evaluate("[innerWidth, innerHeight]")
            if box:
                self._marks[chat] = {"id": time.time_ns() // 1_000_000, "x": (box["x"] + min(box["width"] / 2, 200)) / size[0], "y": (box["y"] + box["height"] / 2) / size[1]}

    async def _act(self, chat: str, what: dict) -> str:
        page = await self._tab(chat)
        kind = what["kind"]
        if kind == "close":
            await page.close()
            self._tabs.pop(chat, None)
        elif kind == "window":
            await self._place(page, not self._shown)
        elif kind == "size":
            await self._fit(page, what["width"], what["height"])
        elif kind == "go":
            await page.goto(check_url(what["text"]), wait_until="domcontentloaded", timeout=30_000)
        elif kind == "back":
            await page.go_back(wait_until="domcontentloaded")
        elif kind == "reload":
            await page.reload(wait_until="domcontentloaded")
        elif kind == "text":
            await page.keyboard.insert_text(what["text"])
        elif kind == "key":
            await page.keyboard.press(what["text"])
        else:
            width, height = await page.evaluate("[innerWidth, innerHeight]")
            x, y = what["x"] * width, what["y"] * height
            if kind == "scroll":
                await page.mouse.move(x, y)
                await page.mouse.wheel(0, what["y2"])
            elif await page.evaluate("([x, y]) => { const e = document.elementFromPoint(x, y); return !!e && (e.tagName === 'SELECT' || e.matches('input[type=file]')) }", [x, y]):
                return "Danh sách chọn và nút chọn tệp chỉ mở được trong cửa sổ riêng. Bấm Mở cửa sổ riêng."
            else:
                await page.mouse.click(x, y)
        said, self._said = self._said, []
        return "\n".join(said)

    async def _fit(self, page: Page, width: int, height: int) -> None:
        """Give the page the shape of the panel that shows it. The window on the screen is the user's to size."""
        if self._shown:
            return
        self._size = (width, height)
        if page.viewport_size:
            await page.set_viewport_size({"width": width, "height": height})
            return
        # Not the window itself: Windows keeps that smaller than the screen, which left half of a tall panel empty
        if page not in self._shapes:
            self._shapes = {p: s for p, s in self._shapes.items() if not p.is_closed()}
            self._shapes[page] = await page.context.new_cdp_session(page)
        await self._shapes[page].send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 0, "mobile": False})

    async def _bounds(self, page: Page, bounds: dict) -> None:
        session = await page.context.new_cdp_session(page)
        try:
            window = (await session.send("Browser.getWindowForTarget"))["windowId"]
            await session.send("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "normal"}})
            await session.send("Browser.setWindowBounds", {"windowId": window, "bounds": bounds})
        finally:
            await session.detach()

    async def _place(self, page: Page, shown: bool) -> None:
        """Bring the real window to the screen, or put it away again."""
        if shown:  # there the page fills the window
            for shape in self._shapes.values():
                with contextlib.suppress(Exception):
                    await shape.send("Emulation.clearDeviceMetricsOverride")
        await self._bounds(page, {"left": 80 if shown else AWAY, "top": 40 if shown else AWAY, "width": SIZE[0], "height": SIZE[1]})
        if shown:
            await page.bring_to_front()
        self._shown = shown

    async def _shot(self, chat: str) -> bytes:
        page = await self._tab(chat)
        await self._settle(page)
        return await page.screenshot(type="png")


def _plain(exc: Exception) -> str:
    text = str(exc)
    for pattern, say in ((r"ERR_NAME_NOT_RESOLVED|ERR_ADDRESS", "Không tìm thấy trang này. Hãy kiểm tra lại địa chỉ."),
                         (r"ERR_INTERNET|ERR_CONNECTION|ERR_NETWORK|ERR_TIMED_OUT", "Không kết nối được tới trang này."),
                         (r"ERR_CERT|ERR_SSL", "Chứng chỉ bảo mật của trang không hợp lệ nên không mở."),
                         (r"has been closed|Target closed|Browser closed", "Cửa sổ trình duyệt đã bị đóng. Dùng browser_open để mở lại."),
                         (r"Execution context was destroyed|navigation", "Trang vừa chuyển. Dùng browser_read để đọc lại."),
                         (r"intercepts pointer events|not visible|outside of the viewport", "Không bấm được vì bị phần khác che. Hãy đóng hộp thoại hoặc cuộn trang trước."),
                         (r"did not find some options", "Không có lựa chọn này trong danh sách."),
                         (r"Timeout", "Trang phản hồi quá chậm hoặc phần này chưa dùng được.")):
        if re.search(pattern, text):
            return say
    return "Trình duyệt báo lỗi: " + text.split("\n")[0][:200]


_shared: dict[Path, Browser] = {}


def shared(profile: Path) -> Browser:
    return _shared.setdefault(profile, Browser(profile))
