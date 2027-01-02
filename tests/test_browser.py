"""The browser an assistant uses, against real pages in a real Chrome or Edge."""
import asyncio
import base64
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytest.importorskip("playwright.async_api")
from backend.app.tools.browser import Browser, BrowserError, NeedsYes, check_url, is_own, risky  # noqa: E402
from tests.test_shared_chat import ask, chat, clis  # noqa: E402,F401

HOME = """<!doctype html><meta charset=utf-8><title>Cửa hàng</title><h1>Trà ngon</h1>
<form role=search action=/find><input name=q placeholder="Tìm sản phẩm"></form>
<p style="display:none">CHỮ ẨN</p><p style="opacity:0">CHỮ TRONG SUỐT</p>
<a href=/contact>Liên hệ</a> <a href=/contact target=_blank>Mở thẻ mới</a>
<table><tr><th>Tên<th>Giá<tr><td>Trà sen<td>120.000</table><button onclick="document.title='Đã thêm'">Thêm vào giỏ</button>"""
CONTACT = """<!doctype html><meta charset=utf-8><title>Liên hệ</title><form method=post action=/sent>
<label>Họ tên <input name=name></label><label>Mật khẩu <input type=password name=p></label>
<label>Loại <select name=k><option>Hỏi giá<option>Khiếu nại</select></label><textarea name=m placeholder="Nội dung"></textarea>
<button>Gửi liên hệ</button></form><button onclick="if(confirm('Xóa hết?'))document.title='đã xóa'">Dọn dẹp</button>"""


class Site(BaseHTTPRequestHandler):
    sent: list[str] = []

    def _page(self, text: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self) -> None:
        self._page(CONTACT if self.path == "/contact" else f"<title>Kết quả</title><p>{self.path}</p>" if self.path.startswith("/find") else
                   "<title>Dài</title>" + "<p>dòng chữ</p>" * 2000 if self.path == "/long" else HOME)

    def do_POST(self) -> None:
        self.sent.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self._page("<title>Đã nhận</title><p>Cảm ơn bạn</p>")

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def window(tmp_path_factory):
    if sys.platform != "win32" and not any(shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "microsoft-edge")):
        pytest.skip("no Chrome or Edge")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AI_OFFICE_BROWSER_HIDDEN", "1")
        browser = Browser(tmp_path_factory.mktemp("browser") / "profile")
        yield browser
        browser.close()


def number(text: str, name: str) -> int:
    return next(int(part.split()[0]) for part in text.split("[") if f'"{name}"' in part)


def test_pages_become_short_text(window, site):
    page = window.open("a", site)
    assert "TRANG: Cửa hàng" in page and "# Trà ngon" in page and "Trà sen | 120.000" in page
    assert "CHỮ ẨN" not in page and "TRONG SUỐT" not in page
    long = window.open("a", site + "/long")
    assert 'browser_read {"from": 6000}' in long and len(long) < 6500 and "dòng chữ" in window.read("a", 6000)


def test_harmless_steps_run_together(window, site):
    page = window.open("a", site)
    assert "Đã thêm" in window.do("a", [{"click": number(page, "Thêm vào giỏ")}])
    page = window.read("a")
    found = window.do("a", [{"type": number(page, "Tìm sản phẩm"), "text": "sen"}, {"key": "Enter"}])
    assert "/find?q=sen" in found
    page = window.do("a", [{"back": 1}])
    assert "TRANG: Liên hệ" in window.do("a", [{"click": number(page, "Mở thẻ mới")}])  # follows the new tab
    assert "không còn trên trang" in window.do("a", [{"click": 999}])


def test_sending_waits_for_the_user(window, site):
    page = window.open("b", site + "/contact")
    steps = [{"type": number(page, "Họ tên"), "text": "Nhân"}, {"choose": number(page, "Loại"), "text": "Khiếu nại"},
             {"type": number(page, "Nội dung"), "text": "Giao trễ"}, {"click": number(page, "Gửi liên hệ")}]
    with pytest.raises(NeedsYes) as ask:
        window.do("b", steps)
    request = ask.value.request
    assert request["label"] == "Gửi liên hệ" and request["site"] == "127.0.0.1" and not Site.sent
    assert request["filled"] == ["Họ tên: Nhân", "Loại: Khiếu nại", "Nội dung: Giao trễ"]
    page = window.read("b")
    window.do("b", [{"type": number(page, "Nội dung"), "text": "Khác"}])
    with pytest.raises(BrowserError, match="đã khác"):  # not what the user saw
        window.confirm("b", request)
    window.do("b", [{"type": number(page, "Nội dung"), "text": "Giao trễ"}])
    assert "Đã nhận" in window.confirm("b", request) and len(Site.sent) == 1


def test_secrets_and_message_boxes(window, site):
    page = window.open("c", site + "/contact")
    assert "người dùng tự điền" in window.do("c", [{"type": number(page, "Mật khẩu"), "text": "x"}])
    said = window.do("c", [{"click": number(page, "Dọn dẹp")}])
    assert "Xóa hết?" in said and "đã bấm Hủy" in said and "TRANG: Liên hệ" in said
    with pytest.raises(NeedsYes):  # Enter in a field of a form that is not a search
        window.do("c", [{"type": number(page, "Họ tên"), "text": "x"}, {"key": "Enter"}])
    assert window.shot("c").startswith(b"\x89PNG")


async def test_the_page_is_shown_and_used_inside_the_app(window, site):
    assert await window.look("none") is None and window.site("none") == ""
    page = await asyncio.to_thread(window.open, "p", site + "/contact")
    assert window.site("p") == site + "/contact"
    await window.act("p", {"kind": "size", "width": 900, "height": 700})
    seen = await window.look("p")
    assert base64.b64decode(seen["image"]).startswith(b"\xff\xd8") and seen["title"] == "Liên hệ" and (seen["width"], seen["height"]) == (900, 700)
    still = await window.look("p", seen["n"] + 10**6)  # nothing newer: no picture is sent again
    assert still["image"] == ""

    async def spot(css):
        async def where():
            box = await (await (await window._tab("p")).query_selector(css)).bounding_box()
            return {"x": (box["x"] + box["width"] / 2) / 900, "y": (box["y"] + box["height"] / 2) / 700}
        return await asyncio.to_thread(window._run, where())
    await window.act("p", {"kind": "click", **await spot("input:not([type=password])")})
    await window.act("p", {"kind": "text", "text": "Trà ô long"})
    await window.act("p", {"kind": "key", "text": "Backspace"})
    assert "Trà ô lon" in await asyncio.to_thread(window.read, "p")
    assert "cửa sổ riêng" in await window.act("p", {"kind": "click", **await spot("select")})
    await asyncio.to_thread(window.do, "p", [{"type": number(page, "Họ tên"), "text": "Nhân"}])
    assert 0 < (await window.look("p"))["mark"]["x"] < 1  # where the assistant typed
    with pytest.raises(BrowserError, match="chính AI Office"):
        await window.act("p", {"kind": "go", "text": "http://127.0.0.1:8000/chat"})
    await window.act("p", {"kind": "close"})
    assert await window.look("p") is None and window.site("p") == ""


def test_addresses():
    assert check_url("vnexpress.net/a") == "https://vnexpress.net/a" and check_url("http://localhost:3000")
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "http://localhost:8000/api", "http://127.0.0.1:8080/", "http://[::1]:8000", "http://a:b@c.vn", "x.vn/" + "a" * 1000):
        with pytest.raises(BrowserError):
            check_url(bad)
    assert is_own("http://app.localhost:8080") and not is_own("https://example.com:8080")


def test_what_needs_a_yes():
    def about(name, **more):
        return {"name": name, "field": False, "tick": False, "link": False, "submits": False} | more
    for name in ("Đặt hàng", "Gửi", "Thanh toán ngay", "Delete account", "Post", "OK", "Accept all", ""):
        assert risky(about(name)), name
    for name in ("Tìm kiếm", "Xem thêm", "Thêm vào giỏ", "Có thể bạn quan tâm", "Next", "Bộ lọc", "Đăng nhập"):
        assert not risky(about(name)), name
    assert not risky(about("Mua bán nhà đất", link=True)) and risky(about("Unsubscribe", link=True)) and risky(about("Go", submits=True))


def test_nothing_without_the_window(tmp_path):
    with pytest.raises(BrowserError, match="browser_open"):
        Browser(Path(tmp_path)).read("x")


async def test_the_chat_asks_before_a_page_is_sent(chat, clis, tmp_path, window, site, monkeypatch):  # noqa: F811
    from backend.app.tools import browser

    monkeypatch.setattr(browser, "shared", lambda profile: window)
    Site.sent.clear()
    (tmp_path / "tool.txt").write_text(f'Đã điền xong.\n<tool name="browser_open">{{"url": "{site}/contact"}}</tool>\n<tool name="browser_do">'
                                       '{"steps": [{"type": 1, "text": "Nhân"}, {"click": 5}]}</tool>', encoding="utf-8")
    session = chat.store.create_session()
    await ask(chat, session, "TOOL", "claude")  # not turned on for this message
    assert "browser_open" not in clis("claude")[0]["prompt"] and not chat.store.actions(session.id)
    chat.send(session.id, "TOOL", ["claude"], {}, browser=True)
    await chat.wait(session.id)
    prompt = clis("claude")[-1]["prompt"]
    assert "THE BROWSER IS ON" in prompt and "browser_confirm" not in prompt
    (action,) = chat.store.actions(session.id)
    assert "chờ" not in chat.store.messages(session.id)[-1].text and "cho phép bấm “Gửi liên hệ”" in chat.store.messages(session.id)[-1].text
    assert action.args["request"]["filled"] == ["Họ tên: Nhân", "Loại: Hỏi giá"] and not Site.sent
    await chat.answer_action(session.id, action.id, True)
    assert len(Site.sent) == 1 and "Đã nhận" in chat.store.messages(session.id)[-1].text
    chat.send(session.id, "TOOL", ["claude"], {}, browser=True)
    await chat.wait(session.id)
    await chat.answer_action(session.id, chat.store.actions(session.id)[0].id, False)
    assert len(Site.sent) == 1 and "Chưa bấm gì" in chat.store.messages(session.id)[-1].text


async def test_older_pages_leave_the_prompt(chat, clis, tmp_path, window, site, monkeypatch):  # noqa: F811
    from backend.app.chat import hub
    from backend.app.chat.cli import CLIReply
    from backend.app.tools import browser

    monkeypatch.setattr(browser, "shared", lambda profile: window)
    seen, session = [], chat.store.create_session()
    replies = iter([f'<tool name="browser_open">{{"url": "{site}/long"}}</tool>', f'Trang dài.\n<tool name="browser_open">{{"url": "{site}"}}</tool>', "Xong."])

    async def once(prompt, talk=None):
        seen.append(prompt)
        return CLIReply(text=next(replies))
    reply = await chat._rounds(session, "claude", once, "ĐẦU", hub.Place(browser=session.id), lambda *a, **k: None)
    assert reply.text == "Xong." and len(seen[1]) > 6000 > len(seen[2]) and "older page" in seen[2] and "Trang dài." in seen[2] and "Trà sen" in seen[2]


async def test_a_long_page_is_read_to_its_end(chat, clis, tmp_path, window, site, monkeypatch):  # noqa: F811
    from backend.app.chat import hub
    from backend.app.chat.cli import CLIReply
    from backend.app.tools import browser

    monkeypatch.setattr(browser, "shared", lambda profile: window)
    seen, session = [], chat.store.create_session()
    replies = iter([f'<tool name="browser_open">{{"url": "{site}/long"}}</tool>', '<tool name="browser_read">{"from": 6000}</tool>', "Xong."])

    async def once(prompt, talk=None):
        seen.append(prompt)
        return CLIReply(text=next(replies))
    await chat._rounds(session, "claude", once, "ĐẦU", hub.Place(browser=session.id), lambda *a, **k: None)
    assert "older page" not in seen[2] and seen[2].count("dòng chữ") > 1990  # both parts, so it need not start again

    async def top():
        await asyncio.sleep(1)
        return await (await window._tab(session.id)).evaluate("scrollY")
    assert await asyncio.to_thread(window._run, top()) > 0  # the user sees the page move along
