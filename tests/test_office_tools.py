import json
import os
import zipfile
from pathlib import Path

import pytest

from backend.app.tools import connectors, notion, office
from backend.app.tools.connectors import TOOLS, Keys, Place, ToolError, split_tools
from backend.app.tools.office import OfficeError


def test_word_round_trip_keeps_formatting(tmp_path):
    from docx import Document

    file = tmp_path / "a.docx"
    office.word_write(file, "# Báo cáo\n\n## Doanh thu\n\nTăng **mạnh** quý này.\n\n- một\n1. hai\n\n| Tên | Giá |\n| --- | --- |\n| Trà | 20 |")
    text = office.word_text(file)
    assert text.startswith("# Báo cáo") and "## Doanh thu" in text and "- một" in text and "1. hai" in text and "| Trà | 20 |" in text
    # The match runs over a bold run; the text around keeps its own look
    office.word_edit(file, "Tăng mạnh quý", "Giảm nhẹ quý")
    office.word_edit(file, "Trà", "Cà phê Trà")
    paragraph = next(p for p in Document(file).paragraphs if "Giảm" in p.text)
    assert paragraph.text == "Giảm nhẹ quý này." and "Cà phê Trà" in office.word_text(file)
    with pytest.raises(OfficeError):
        office.word_edit(file, "không có", "x")


def test_excel_keeps_the_rest_of_the_book(tmp_path):
    from openpyxl import load_workbook
    from openpyxl.styles import PatternFill

    file = tmp_path / "a.xlsx"
    office.excel_write(file, "Bán", rows=[["Tên", "Giá", "Ngày"], ["Trà", 20000, "2026-12-28"]])
    book = load_workbook(file)
    book["Bán"]["A2"].fill = PatternFill("solid", fgColor="FFFF00")
    book.create_sheet("Khác")["A1"] = "giữ"
    book.save(file)
    office.excel_write(file, "Bán", cells={"B3": "=SUM(B2:B2)"}, rows=[["Sữa", 1.5]])
    ws = load_workbook(file)["Bán"]
    assert ws["A2"].fill.fgColor.rgb.endswith("FFFF00") and ws["A4"].value == "Sữa" and ws["C2"].value.year == 2026
    text = office.excel_text(file)
    assert "B=20000" in text and "B==SUM(B2:B2)" in text and "A=giữ" in text
    assert "20000" not in office.excel_text(file, "Bán", "A1:A4")
    for bad in ({"sheet": "Bán", "cells": {"XX": 1}}, {"cells": {"A1": {"a": 1}}}, {}):
        with pytest.raises(OfficeError):
            office.excel_write(file, **bad)
    before = file.read_bytes()
    with zipfile.ZipFile(file, "a") as archive:
        archive.writestr("xl/charts/chart1.xml", "<x/>")
    with pytest.raises(OfficeError, match="biểu đồ"):
        office.excel_write(file, "Bán", cells={"A1": "x"})
    assert before != file.read_bytes()  # only the chart was added


def test_slides(tmp_path):
    file = tmp_path / "a.pptx"
    office.slides_write(file, [{"title": "Kế hoạch"}, {"title": "Việc", "bullets": ["một", "  nhỏ"], "notes": "nói chậm"}])
    office.slides_edit(file, "một", "hai")
    text = office.slides_text(file)
    assert "Kế hoạch" in text and "hai\nnhỏ" in text and "Ghi chú: nói chậm" in text
    with pytest.raises(OfficeError):
        office.slides_write(file, ["x"])


def test_damaged_files_are_reported(tmp_path):
    for name in ("a.docx", "a.xlsx", "a.pptx", "a.pdf"):
        (tmp_path / name).write_bytes(b"not a real file")
        assert office.text_of(tmp_path / name) is None
    with pytest.raises(OfficeError):
        office.word_text(tmp_path / "a.docx")


async def test_tools_stay_in_their_folder(tmp_path):
    root, more = tmp_path / "du-an", tmp_path / "tep"
    for folder in (root / ".git", more):
        folder.mkdir(parents=True)
    office.word_write(tmp_path / "ngoai.docx", "bí mật")
    office.word_write(root / ".git" / "x.docx", "bí mật")
    office.word_write(more / "gui.docx", "đính kèm")
    place = Place(root, more, write=True)
    for path in ("../ngoai.docx", str(tmp_path / "ngoai.docx"), ".git/x.docx", "", "khong.docx"):
        with pytest.raises(ToolError):
            await connectors.call("word_read", {"path": path}, place)
    for path in ("../moi.docx", str(more / "gui.docx"), ".git/y.docx", "moi.txt"):
        with pytest.raises(ToolError):
            await connectors.call("word_write", {"path": path, "text": "x"}, place)
    with pytest.raises(ToolError):
        await connectors.call("word_write", {"path": "moi.docx", "text": "x"}, Place(root, more))
    assert "đính kèm" in await connectors.call("word_read", {"path": str(more / "gui.docx")}, place)
    await connectors.call("word_write", {"path": "con/moi.docx", "text": "x"}, place)
    assert "con/moi.docx" in await connectors.call("office_list", {}, place)
    if os.name != "nt":
        (root / "lien-ket").symlink_to(tmp_path)
        with pytest.raises(ToolError):
            await connectors.call("word_read", {"path": "lien-ket/ngoai.docx"}, place)


def test_tags_and_arguments():
    text, asked = split_tools('Xem.\n`<tool name="a">{}</tool>`\n<tool name="excel_read">{"path": "a.xlsx"}</tool><tool name="word_read">hỏng</tool>')
    assert text.startswith("Xem.") and "`<tool" in text and asked == [("excel_read", {"path": "a.xlsx"}), ("word_read", "hỏng")]
    assert split_tools('Đợi nhé.\n```xml\n<tool name="office_list"></tool>\n```') == ("Đợi nhé.", [("office_list", {})])
    for bad in ("hỏng", {}, {"path": 1}, {"path": "a", "x": 1}):
        with pytest.raises(ToolError):
            TOOLS["excel_read"].check(bad)
    assert TOOLS["word_edit"].check({"path": "a", "find": "b", "replace": ""})["replace"] == ""


def test_keys_are_kept_apart_from_the_database(tmp_path, monkeypatch):
    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    keys = Keys(tmp_path / "keys")
    assert keys.get("notion") == ""
    keys.set("notion", "ntn_bi-mat")
    assert Keys(tmp_path / "keys").get("notion") == "ntn_bi-mat"
    file = tmp_path / "keys" / "notion.key"
    assert b"ntn_bi-mat" not in file.read_bytes() if os.name == "nt" else file.stat().st_mode & 0o077 == 0
    keys.set("notion", "")
    assert keys.get("notion") == "" and not file.exists()


async def test_notion_pages_read_as_text(monkeypatch):
    seen = []

    async def request(token, method, path, body=None):
        seen.append((method, path, body))
        if path.startswith("/pages/"):
            return {"properties": {"Tên": {"type": "title", "title": [{"plain_text": "Kế hoạch"}]}, "Hạn": {"type": "date", "date": {"start": "2026-12-31", "end": None}}}}
        return {"results": [{"id": "b1", "type": "to_do", "to_do": {"rich_text": [{"plain_text": "mua trà"}], "checked": True}},
                            {"id": "b2", "type": "divider", "divider": {}}], "has_more": False}
    monkeypatch.setattr(notion, "request", request)
    page = "https://www.notion.so/ten/Ke-hoach-0123456789abcdef0123456789abcdef?pvs=4"
    text = await notion.read("k", page)
    assert text.startswith("# Kế hoạch\nHạn: 2026-12-31") and "- [x] mua trà" in text
    assert seen[0][1] == "/pages/01234567-89ab-cdef-0123-456789abcdef"
    blocks = notion.to_blocks("# A\n- [ ] việc\n1. hai\n```py\nx = 1\n```\n" + "dài" * 1500)
    assert [b["type"] for b in blocks] == ["heading_1", "to_do", "numbered_list_item", "code", "paragraph"]
    assert all(len(r["text"]["content"]) <= 2000 for r in blocks[-1]["paragraph"]["rich_text"]) and json.dumps(blocks)
    with pytest.raises(notion.NotionError):
        notion.to_blocks("\n")


# ------------------------------------------------------------------- files made in the chat
REPLY = """# Báo giá

Kính gửi **Sao Mai**, xem [trang này](https://example.com/?a=1&b=2) & mã `B<1>`.

1. Một
2. Hai

Tiếp theo:

1. Lại từ đầu

| Mục | Tiền |
| --- | --- |
| Gói | 10.000.000 đ |
| thiếu ô |

```chart
{"type": "line", "title": "Lãi", "labels": ["Q1", "Q2", "Q3"], "series": {"2026": [5, null, -2]}}
```

```chart
{hỏng}
```
""" + "```\n" + "dòng mã rất dài " * 40 + "\n" + "x\n" * 120 + "```\n"


def test_a_reply_becomes_word_and_pdf(tmp_path):
    from docx import Document
    from pypdf import PdfReader

    from backend.app.tools.connectors import file_bytes

    (tmp_path / "a.docx").write_bytes(file_bytes(".docx", REPLY))
    document = Document(str(tmp_path / "a.docx"))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "trang này (https://example.com/?a=1&b=2) & mã B<1>" in text and "{hỏng}" in text
    assert len(document.inline_shapes) == 1 and document.tables[0].cell(1, 1).text == "10.000.000 đ"
    numbers = [p._p.pPr.numPr.numId.val for p in document.paragraphs if p.style.name == "List Number"]
    assert numbers[0] == numbers[1] != numbers[2]  # the second list starts at 1 again
    (tmp_path / "a.pdf").write_bytes(file_bytes(".pdf", REPLY, title="Báo giá"))
    pages = PdfReader(str(tmp_path / "a.pdf"))
    assert "Kính gửi Sao Mai" in pages.pages[0].extract_text().replace("\n", " ") and len(pages.pages) > 1
    assert file_bytes(".pdf", "")[:4] == b"%PDF"


@pytest.mark.parametrize("values", [[0, 0], [5], [-3, -9], [1e12, 2.5], [None, 4]])
@pytest.mark.parametrize("kind", ["column", "bar", "line"])
def test_every_chart_can_be_drawn(kind, values):
    from backend.app.tools.paper import draw_chart, read_chart

    chart = read_chart(json.dumps({"type": kind, "labels": ["nhãn rất dài " * 5] * len(values), "series": {"a": values, "b": values}}))
    assert draw_chart(chart)[:4] == b"\x89PNG"
