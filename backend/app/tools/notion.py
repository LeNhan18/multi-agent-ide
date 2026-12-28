"""Notion pages as Markdown, through an integration token the user pasted."""
from __future__ import annotations

import json
import re
import uuid

import httpx

BASE = "https://api.notion.com/v1"
VERSION = "2025-09-03"
MAX_BYTES = 2_000_000
MAX_BLOCKS = 600


class NotionError(ValueError):
    """The message is shown to the user. ``sure`` is False when a write may still have gone through."""

    def __init__(self, message: str, sure: bool = True) -> None:
        super().__init__(message)
        self.sure = sure


_WHY = {400: "Yêu cầu không hợp lệ.", 401: "Khóa Notion không đúng hoặc đã bị thu hồi.", 403: "Khóa Notion không có quyền làm việc này.",
        404: "Không thấy trang này. Trong Notion, mở trang, bấm ••• rồi chọn Connections và thêm kết nối của bạn.",
        409: "Trang đang được sửa ở nơi khác. Hãy thử lại.", 429: "Notion đang giới hạn số lần gọi. Hãy thử lại sau ít phút."}


async def request(token: str, method: str, path: str, body: dict | None = None) -> dict:
    headers = {"Authorization": "Bearer " + token, "Notion-Version": VERSION}
    sent = method == "PATCH" or path == "/pages"
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            async with client.stream(method, BASE + path, headers=headers, json=body) as response:
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise NotionError("Kết quả quá lớn. Hãy thu hẹp yêu cầu.", sure=not sent)
                status = response.status_code
    except httpx.ConnectError as exc:
        raise NotionError("Không kết nối được tới Notion. Kiểm tra mạng.") from exc
    except httpx.HTTPError as exc:
        raise NotionError("Mất kết nối tới Notion giữa chừng.", sure=not sent) from exc
    if status >= 300:
        raise NotionError(_WHY.get(status, f"Notion báo lỗi {status}."), sure=status < 500 or not sent)
    # A token must never reach an assistant, even when the service sends it back.
    return json.loads(bytes(data).decode("utf-8").replace(token, "[đã ẩn]"))


def page_id(value: str) -> str:
    """An id, or the id at the end of a page's address."""
    found = re.findall(r"[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value.split("?")[0].lower())
    if not found:
        raise NotionError("Cần địa chỉ hoặc ID của trang Notion.")
    return str(uuid.UUID(found[-1]))


def _plain(rich: object) -> str:
    return "".join(str(r.get("plain_text") or "") for r in rich if isinstance(r, dict)) if isinstance(rich, list) else ""


def _title(item: dict) -> str:
    if item.get("object") == "data_source":
        return _plain(item.get("title")) or "(chưa đặt tên)"
    prop = next((p for p in (item.get("properties") or {}).values() if p.get("type") == "title"), {})
    return _plain(prop.get("title")) or "(chưa đặt tên)"


def _property(prop: dict) -> str:
    kind = prop.get("type", "")
    value = prop.get(kind)
    if kind in ("title", "rich_text"):
        return _plain(value)
    if kind == "formula" and isinstance(value, dict):
        return str(value.get(value.get("type", "")) or "")
    if kind == "date":
        return " → ".join(filter(None, (value.get("start"), value.get("end")))) if value else ""
    if isinstance(value, dict):
        return str(value.get("name") or "")
    if isinstance(value, list):
        return ", ".join(str(v.get("name") or v.get("id") or "") for v in value if isinstance(v, dict))
    return "" if value is None else str(value)


_MARK = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "bulleted_list_item": "- ", "numbered_list_item": "1. ", "quote": "> "}


async def _blocks(token: str, block: str, depth: int, left: list[int]) -> list[str]:
    lines, cursor = [], ""
    while left[0] > 0:
        found = await request(token, "GET", f"/blocks/{block}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
        for item in found.get("results", []):
            left[0] -= 1
            kind = item.get("type", "")
            body = item.get(kind) or {}
            text = " | ".join(_plain(c) for c in body["cells"]) if kind == "table_row" else body.get("title") or _plain(body.get("rich_text"))
            mark = ("- [x] " if body.get("checked") else "- [ ] ") if kind == "to_do" else _MARK.get(kind, "")
            if kind == "code":
                text = f"```{body.get('language', '')}\n{text}\n```"
            elif kind in ("child_page", "child_database"):
                mark = f"[{'trang con' if kind == 'child_page' else 'bảng'} {item.get('id')}] "
            if text or kind == "paragraph":
                lines.append("  " * depth + mark + str(text))
            if item.get("has_children") and kind not in ("child_page", "child_database") and depth < 4:
                lines += await _blocks(token, item["id"], depth + (kind != "table"), left)
        cursor = found.get("next_cursor") or ""
        if not found.get("has_more") or not cursor:
            return lines
    return [*lines, "(còn nữa)"] if depth == 0 else lines


def _rich(text: str) -> list[dict]:
    out = []
    for part in re.split(r"(\*\*[^*\n]+\*\*|`[^`\n]+`)", text):
        bold, code = part.startswith("**") and len(part) > 4, part.startswith("`") and len(part) > 2
        part = part[2:-2] if bold else part[1:-1] if code else part
        for at in range(0, len(part), 2000):
            out.append({"type": "text", "text": {"content": part[at:at + 2000]}, "annotations": {"bold": bold, "code": code}})
    return out[:100]


def to_blocks(text: str) -> list[dict]:
    blocks, lines, at = [], text.splitlines(), 0

    def add(kind: str, content: str, **more: object) -> None:
        blocks.append({"object": "block", "type": kind, kind: {"rich_text": _rich(content), **more}})

    while at < len(lines):
        line, at = lines[at], at + 1
        if line.startswith("```"):
            code = []
            while at < len(lines) and not lines[at].startswith("```"):
                code.append(lines[at])
                at += 1
            at += 1
            body = "\n".join(code)
            blocks.append({"object": "block", "type": "code", "code": {"language": "plain text", "rich_text": [
                {"type": "text", "text": {"content": body[n:n + 2000]}} for n in range(0, len(body), 2000)][:100]}})
        elif m := re.match(r"(#{1,6})\s+(.*)", line):
            add(f"heading_{min(len(m[1]), 3)}", m[2])
        elif m := re.match(r"\s*[-*]\s+\[([ xX])\]\s+(.*)", line):
            add("to_do", m[2], checked=m[1] != " ")
        elif m := re.match(r"\s*[-*•]\s+(.*)", line):
            add("bulleted_list_item", m[1])
        elif m := re.match(r"\s*\d+[.)]\s+(.*)", line):
            add("numbered_list_item", m[1])
        elif m := re.match(r">\s?(.*)", line):
            add("quote", m[1])
        elif line.strip():
            add("paragraph", line)
    if not blocks:
        raise NotionError("Nội dung đang trống.")
    if len(blocks) > 100:
        raise NotionError("Mỗi lần chỉ ghi được tối đa 100 đoạn. Hãy chia nhỏ nội dung.")
    return blocks


async def check(token: str) -> str:
    """The integration's name, or NotionError when the token does not work."""
    return str((await request(token, "GET", "/users/me")).get("name") or "Notion")


async def search(token: str, query: str) -> str:
    found = await request(token, "POST", "/search", {"query": query, "page_size": 20})
    rows = [f"- {_title(i)} ({'bảng' if i.get('object') == 'data_source' else 'trang'}, id {i.get('id')}, sửa {str(i.get('last_edited_time'))[:10]})"
            for i in found.get("results", [])]
    return "\n".join(rows) or "Không thấy gì. Kết nối chỉ thấy những trang đã được chia sẻ với nó."


async def read(token: str, page: str) -> str:
    page = page_id(page)
    head = await request(token, "GET", f"/pages/{page}")
    props = [f"{name}: {value}" for name, p in (head.get("properties") or {}).items() if p.get("type") != "title" and (value := _property(p))]
    return "\n".join([f"# {_title(head)}", *props, "", *await _blocks(token, page, 0, [MAX_BLOCKS])])


async def rows(token: str, table: str) -> str:
    found = await request(token, "POST", f"/data_sources/{page_id(table)}/query", {"page_size": 100})
    out = []
    for row in found.get("results", []):
        out.append(f"- id {row.get('id')}: " + " | ".join(f"{n}={v}" for n, p in (row.get("properties") or {}).items() if (v := _property(p))))
    return "\n".join([*out, *(["(chỉ hiện 100 hàng đầu)"] if found.get("has_more") else [])]) or "Bảng chưa có hàng nào."


async def append(token: str, page: str, text: str) -> str:
    await request(token, "PATCH", f"/blocks/{page_id(page)}/children", {"children": to_blocks(text)})
    return "Đã thêm nội dung vào cuối trang Notion."


async def create(token: str, parent: str, title: str, text: str) -> str:
    made = await request(token, "POST", "/pages", {
        "parent": {"type": "page_id", "page_id": page_id(parent)},
        "properties": {"title": {"title": [{"type": "text", "text": {"content": title[:2000]}}]}}, "children": to_blocks(text)})
    return f"Đã tạo trang “{title}” trong Notion: {made.get('url', '')}"
