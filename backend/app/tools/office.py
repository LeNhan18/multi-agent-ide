"""Word, Excel, PowerPoint and PDF files as plain text, and edits to them, without Office installed.

Every function takes a real path the caller has already confined to an allowed folder.
"""
from __future__ import annotations

import io
import json
import os
import re
import zipfile
from collections.abc import Callable, Iterable, Iterator
from copy import copy
from datetime import date
from pathlib import Path

MAX_FILE = 20 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024
MAX_TEXT = 60_000
WORD, EXCEL, SLIDES, PDF = {".docx"}, {".xlsx", ".xlsm"}, {".pptx"}, {".pdf"}
OFFICE = WORD | EXCEL | SLIDES | PDF
_CELL = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")


class OfficeError(ValueError):
    """The message is shown to the user and to the assistant."""


def _data(path: Path, kinds: set[str]) -> bytes:
    if path.suffix.lower() not in kinds:
        raise OfficeError(f"{path.name}: công cụ này chỉ mở {', '.join(sorted(kinds))}.")
    if not path.is_file():
        raise OfficeError(f"Không có tệp {path.name}.")
    if path.stat().st_size > MAX_FILE:
        raise OfficeError(f"{path.name} lớn hơn {MAX_FILE >> 20} MB.")
    data = path.read_bytes()
    if kinds is not PDF:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
                    raise OfficeError(f"{path.name} quá lớn khi giải nén.")
        except zipfile.BadZipFile as exc:
            raise OfficeError(f"{path.name} bị hỏng, có mật khẩu, hoặc không đúng định dạng.") from exc
    return data


def _open(path: Path, kinds: set[str], load: Callable[[io.BytesIO], object]):
    data = _data(path, kinds)
    try:
        return load(io.BytesIO(data))
    except OfficeError:
        raise
    except Exception as exc:  # each library raises its own errors for a damaged file
        raise OfficeError(f"Không mở được {path.name}. Tệp có thể bị hỏng hoặc có mật khẩu.") from exc


def _save(path: Path, save: Callable[[io.BytesIO], object]) -> None:
    """Whole file or nothing: a failed save leaves the old one as it was."""
    out = io.BytesIO()
    save(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    try:
        temp.write_bytes(out.getvalue())
        os.replace(temp, path)
    except PermissionError as exc:
        raise OfficeError(f"{path.name} đang mở ở chương trình khác. Hãy đóng lại rồi thử lại.") from exc
    finally:
        temp.unlink(missing_ok=True)


# ------------------------------------------------------------------- Word
def _word(path: Path):
    from docx import Document

    return _open(path, WORD, Document)


def word_text(path: Path) -> str:
    from docx.table import Table

    document, lines = _word(path), []
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            rows = [[" ".join(c.text.split()) for c in row.cells] for row in block.rows]
            lines += ["| " + " | ".join(r) + " |" for r in rows]
            if len(rows) > 1:
                lines.insert(len(lines) - len(rows) + 1, "|" + " --- |" * len(rows[0]))
            lines.append("")
            continue
        style = (block.style.name if block.style else "") or ""
        level = re.fullmatch(r"Heading (\d)", style)
        mark = "# " if style == "Title" else "#" * int(level[1]) + " " if level else \
            "- " if style.startswith("List Bullet") else "1. " if style.startswith("List Number") else ""
        lines.append(mark + block.text)
    return "\n".join(lines).strip()


def _inline(paragraph, text: str) -> None:
    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", lambda m: m[1] if m[1] == m[2] else f"{m[1]} ({m[2]})", text)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    for part in re.split(r"(\*\*[^*\n]+\*\*|\*[^*\n]+\*)", text):
        bold, italic = part.startswith("**") and len(part) > 4, not part.startswith("**") and part.startswith("*") and len(part) > 2
        run = paragraph.add_run(part[2:-2] if bold else part[1:-1] if italic else part)
        run.bold, run.italic = bold or None, italic or None


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _picture(document, file: Path | None, name: str, caption: str) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches

    if file is None or file.suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif", ".bmp") or file.stat().st_size > MAX_FILE:
        raise OfficeError(f"Không chèn được hình {name}. Cần tệp PNG hoặc JPG có trong dự án.")
    try:
        shape = document.add_picture(str(file))
    except Exception as exc:
        raise OfficeError(f"Hình {name} bị hỏng.") from exc
    if shape.width > Inches(6):
        shape.height, shape.width = int(shape.height * Inches(6) / shape.width), Inches(6)
    document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    if caption:
        document.add_paragraph(caption, style="Caption").alignment = WD_ALIGN_PARAGRAPH.CENTER


def _new_count(document, style: str, start: int) -> int:
    """A numbering of its own that looks like the style's."""
    numbering = document.part.numbering_part.element
    used = document.styles[style].element.pPr.numPr.numId.val
    made = numbering.add_num(numbering.num_having_numId(used).abstractNumId.val)
    made.add_lvlOverride(ilvl=0).add_startOverride(start)
    return made.numId


def word_write(path: Path, text: str, picture: Callable[[str], Path] | None = None) -> str:
    """A new document from Markdown: headings, lists, tables, bold, italic and pictures from the project."""
    from docx import Document
    from docx.enum.text import WD_BREAK
    from docx.shared import Inches, Pt, RGBColor

    from backend.app.tools.paper import blocks, chart_rows, draw_chart, read_chart

    document = Document()
    document.styles["Normal"].font.name, document.styles["Normal"].font.size = "Calibri", Pt(11)
    for style in ("Title", "Heading 1", "Heading 2", "Heading 3", "Heading 4"):
        document.styles[style].font.color.rgb = RGBColor.from_string(INK)

    counts: dict[int, int] = {}

    def grid(rows: list[list[str]]) -> None:
        table = document.add_table(rows=0, cols=len(rows[0]))
        table.style = "Table Grid"
        for n, row in enumerate(rows):
            for cell, value in zip(table.add_row().cells, row):
                _inline(cell.paragraphs[0], f"**{value}**" if n == 0 and value and "*" not in value else value)
        document.add_paragraph()

    for block in blocks(text):
        kind = block[0]
        if kind == "title":
            document.add_heading(re.sub(r"[*`]", "", block[2]), 0 if block[1] == 1 and not document.paragraphs else block[1])
        elif kind == "item":
            style = ("List Number" if block[1] else "List Bullet") + (f" {block[2] + 1}" if 0 < block[2] < 3 else "")
            item = document.add_paragraph(style=style)
            _inline(item, block[3])
            if block[1]:  # a list that starts at 1 again is a new list, not more of the last one
                if block[1] == 1 or block[2] not in counts:
                    counts[block[2]] = _new_count(document, style, block[1])
                item._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = counts[block[2]]
        elif kind == "table":
            grid(block[1])
        elif kind == "code" and block[1] == "chart" and (chart := read_chart(block[2])):
            try:
                document.add_picture(io.BytesIO(draw_chart(chart)), width=Inches(6))
            except OfficeError:  # no usable font on this computer
                grid(chart_rows(chart))
        elif kind == "code":
            paragraph = document.add_paragraph()
            for n, line in enumerate(block[2].splitlines()):
                run = paragraph.add_run(line)
                run.font.name, run.font.size = "Consolas", Pt(9.5)
                if n < block[2].count("\n"):
                    run.add_break(WD_BREAK.LINE)
        elif kind == "text":
            for line in block[1].splitlines():
                if m := re.fullmatch(r"\s*!\[([^\]]*)\]\(<?([^)>]+)>?\)\s*", line):
                    _picture(document, picture(m[2]) if picture else None, m[2], m[1])
                else:
                    _inline(document.add_paragraph(), line)
    _save(path, document.save)
    return f"Đã viết {path.name}."


def _replace(paragraph, find: str, new: str) -> int:
    """Replace inside a paragraph, keeping the look of the run where each match starts."""
    count, start = 0, 0
    while True:
        runs = list(paragraph.runs)
        at = "".join(r.text for r in runs).find(find, start)
        if at < 0:
            return count
        end, pos, first = at + len(find), 0, True
        for run in runs:
            text, begin = run.text, pos
            pos += len(text)
            if pos <= at or begin >= end:
                continue
            a, b = max(at - begin, 0), min(end - begin, len(text))
            run.text = text[:a] + (new if first else "") + text[b:]
            first = False
        count, start = count + 1, at + len(new)


def _tables(tables) -> Iterator:
    for table in tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs
                yield from _tables(cell.tables)


def _once(paragraphs: Iterable) -> Iterator:
    seen = set()  # a merged cell is listed once for every column it covers
    for p in paragraphs:
        if p._p not in seen:
            seen.add(p._p)
            yield p


def word_edit(path: Path, find: str, replace: str) -> str:
    document = _word(path)
    parts = [document, *(p for s in document.sections for p in (s.header, s.footer))]
    count = sum(_replace(p, find, replace) for part in parts for p in _once([*part.paragraphs, *_tables(part.tables)]))
    if not count:
        raise OfficeError(f"Không thấy đoạn cần thay trong {path.name}. Hãy đọc lại tệp và chép đúng từng chữ, trong một đoạn văn.")
    _save(path, document.save)
    return f"Đã thay {count} chỗ trong {path.name}."


# ------------------------------------------------------------------- Excel
def _book(path: Path, **options):
    from openpyxl import load_workbook

    return _open(path, EXCEL, lambda data: load_workbook(data, **options))


def _sheet(book, name: str | None):
    if name and name not in book.sheetnames:
        raise OfficeError(f"Không có trang tính “{name}”. Các trang tính: {', '.join(book.sheetnames)}.")
    return book[name] if name else book.active


def _show(value: object) -> str:
    return "" if value is None else re.sub(r"\s+", " ", str(value)) if isinstance(value, str) else \
        value.isoformat(sep=" ") if hasattr(value, "hour") and hasattr(value, "year") else str(value)


def excel_text(path: Path, sheet: str | None = None, area: str | None = None) -> str:
    """Each row as ``row number: A=value | B=value``. A formula shows its last computed value after an arrow."""
    formulas, values = _book(path), _book(path, data_only=True)
    out, size = [], 0
    for ws in [_sheet(formulas, sheet)] if sheet or area else formulas.worksheets:
        out.append(f"## {ws.title} ({ws.dimensions})")
        computed = values[ws.title]
        try:
            rows = ws[area.replace("$", "").upper()] if area else ws.iter_rows()
        except (ValueError, KeyError) as exc:
            raise OfficeError(f"Vùng ô không hợp lệ: {area}. Ví dụ đúng: A1:D20.") from exc
        rows = ((rows,),) if hasattr(rows, "coordinate") else rows
        for row in rows:
            cells = []
            for cell in row if isinstance(row, tuple) else (row,):
                if cell.value is None:
                    continue
                formula = isinstance(cell.value, str) and cell.value.startswith("=")
                known = computed[cell.coordinate].value if formula else None
                cells.append(f"{cell.column_letter}={_show(cell.value)}" + (f" → {_show(known)}" if formula and known is not None else ""))
            if cells:
                out.append(f"{cell.row}: " + " | ".join(cells))
                size += len(out[-1])
                if size > MAX_TEXT:
                    return "\n".join([*out, "(còn nữa; hãy đọc từng vùng bằng range)"])
    return "\n".join(out)


def _format(cell) -> None:
    """Thousands separators, so 48000000 can be read. A year stays a year."""
    if cell.number_format == "General" and isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool) and abs(cell.value) >= 10_000:
        cell.number_format = "#,##0" if float(cell.value).is_integer() else "#,##0.00"


def _value(value: object) -> object:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise OfficeError("Mỗi ô chỉ nhận chữ, số, đúng/sai hoặc công thức.")


_CHARTS = "ai-office-charts"  # custom property holding what our own charts were made from


def _own_charts(names: list[str], archive: zipfile.ZipFile) -> list[dict] | None:
    """What to redraw when every chart in the workbook is one this module made and nobody has changed since."""
    charts = [n for n in names if re.fullmatch(r"xl/charts/chart\d+\.xml", n)]
    if len(charts) != sum(n.startswith("xl/charts/") for n in names) or "docProps/custom.xml" not in names:
        return None
    # Excel rewrites the charts it saves and adds its own extensions
    if any(b"AlternateContent" in archive.read(n) or b"c16r" in archive.read(n) for n in charts):
        return None
    from xml.etree import ElementTree

    for item in ElementTree.fromstring(archive.read("docProps/custom.xml")):
        if item.get("name") == _CHARTS:
            specs = json.loads("".join(item.itertext()))
            return specs if len(specs) == len(charts) else None
    return None


def _draw_charts(book, specs: list[dict]) -> None:
    from openpyxl.chart import AreaChart, BarChart, LineChart, PieChart, Reference, ScatterChart, Series
    from openpyxl.packaging.custom import StringProperty

    for spec in specs:
        source, target = _sheet(book, spec["sheet"]), _sheet(book, spec.get("to") or spec["sheet"])
        try:
            left, top, right, bottom = _bounds(spec["range"])
        except ValueError as exc:
            raise OfficeError(f"Vùng dữ liệu của biểu đồ không hợp lệ: {spec['range']}. Ví dụ đúng: A1:C13, gồm cả hàng tiêu đề và cột nhãn.") from exc
        if right <= left or bottom <= top:
            raise OfficeError("Vùng dữ liệu của biểu đồ cần ít nhất hai cột và hai hàng: cột đầu là nhãn, hàng đầu là tên.")
        kind = spec["type"]
        chart = {"bar": BarChart, "column": BarChart, "line": LineChart, "area": AreaChart, "pie": PieChart, "scatter": ScatterChart}[kind]()
        if kind in ("bar", "column"):
            chart.type = "bar" if kind == "bar" else "col"
        labels = Reference(source, left, top + 1, left, bottom)
        if kind == "scatter":
            chart.style = 13
            for column in range(left + 1, right + 1):
                series = Series(Reference(source, column, top, column, bottom), labels, title_from_data=True)
                series.marker.symbol, series.graphicalProperties.line.noFill = "circle", True
                chart.series.append(series)
        else:
            chart.add_data(Reference(source, left + 1, top, left + 1 if kind == "pie" else right, bottom), titles_from_data=True)
            chart.set_categories(labels)
        if kind != "pie":
            chart.x_axis.delete = chart.y_axis.delete = False  # otherwise newer Excel versions hide them
            chart.y_axis.majorGridlines = chart.y_axis.majorGridlines
            if right - left == 1:
                chart.legend = None
        chart.title, chart.width, chart.height = spec.get("title") or None, 17, 9
        target.add_chart(chart, spec["at"])
    if _CHARTS in book.custom_doc_props.names:
        del book.custom_doc_props[_CHARTS]
    if specs:
        book.custom_doc_props.append(StringProperty(name=_CHARTS, value=json.dumps(specs, ensure_ascii=False)))


def _bounds(area: str) -> tuple[int, int, int, int]:
    from openpyxl.utils.cell import range_boundaries

    found = range_boundaries(area.replace("$", "").upper())
    if None in found:
        raise ValueError(area)
    return found


def excel_chart(path: Path, sheet: str, area: str, kind: str, title: str = "", at: str | None = None) -> str:
    """Add a real Excel chart. The first column holds the labels, the first row the names of the series."""
    kinds = ("column", "bar", "line", "area", "pie", "scatter")
    if kind not in kinds:
        raise OfficeError(f"Loại biểu đồ phải là một trong: {', '.join(kinds)}.")
    if at and not _CELL.fullmatch(at.upper()):
        raise OfficeError(f"Địa chỉ ô không hợp lệ: {at}.")
    from openpyxl.utils import get_column_letter

    book, specs = _editable(path)
    ws = _sheet(book, sheet)
    here = sum(s["sheet"] == ws.title for s in specs)
    specs.append({"sheet": ws.title, "range": area, "type": kind, "title": title[:200],
                  "at": (at or f"{get_column_letter(ws.max_column + 2)}{2 + here * 20}").upper()})
    _draw_charts(book, specs)
    _save(path, book.save)
    return f"Đã thêm biểu đồ vào ô {specs[-1]['at']} của trang “{ws.title}” trong {path.name}."


def _editable(path: Path):
    """The workbook and the charts to draw again on saving, or OfficeError when saving would lose something."""
    with zipfile.ZipFile(io.BytesIO(_data(path, EXCEL))) as archive:
        names = archive.namelist()
        own = _own_charts(names, archive)
        lost = {what for name in names for part, what in (
            ("xl/charts/", "biểu đồ"), ("xl/media/", "hình ảnh"), ("xl/pivotTables/", "bảng tổng hợp (pivot)"), ("xl/slicers/", "slicer"),
            ("xl/ctrlProps/", "nút bấm"), ("xl/externalLinks/", "liên kết sang tệp khác")) if name.startswith(part)}
    if own is not None:
        lost.discard("biểu đồ")
    if lost:
        raise OfficeError(f"{path.name} có {', '.join(sorted(lost))}. Sửa bằng công cụ này sẽ làm mất chúng, nên không sửa. "
                          "Hãy ghi kết quả ra một tệp mới.")
    book = _book(path, keep_vba=path.suffix.lower() == ".xlsm")
    for ws in book.worksheets:
        ws._charts = []  # drawn again from the notes, or openpyxl would keep a copy of each
    return book, own or []


def excel_write(path: Path, sheet: str | None = None, cells: dict | None = None, rows: list | None = None) -> str:
    """Set single cells, or add rows under the last used one. Creates the file or the sheet when missing."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    if not cells and not rows:
        raise OfficeError("Cần cells hoặc rows.")
    if path.suffix.lower() == ".xlsm" and not path.exists():
        raise OfficeError("Tệp mới hãy dùng đuôi .xlsx.")
    new = not path.exists()
    charts: list[dict] = []
    if new:
        if path.suffix.lower() not in EXCEL:
            raise OfficeError("Tên tệp Excel phải có đuôi .xlsx.")
        book = Workbook()
        ws = book.active
        ws.title = (sheet or "Sheet1")[:31]
    else:
        book, charts = _editable(path)
        ws = book.create_sheet(sheet[:31]) if sheet and sheet not in book.sheetnames else _sheet(book, sheet)
    if not hasattr(ws, "append"):
        raise OfficeError("Trang đang chọn là trang biểu đồ. Hãy ghi rõ tên trang tính.")
    count = 0
    try:
        for where, value in (cells or {}).items():
            where = str(where).replace("$", "").upper()
            if not _CELL.fullmatch(where):
                raise OfficeError(f"Địa chỉ ô không hợp lệ: {where}.")
            ws[where] = _value(value)
            _format(ws[where])
            count += 1
        empty = ws.max_row == 1 and all(c.value is None for c in ws[1])
        at = 1 if empty else ws.max_row + 1
        for n, row in enumerate(rows or []):
            if not isinstance(row, list):
                raise OfficeError("rows phải là danh sách các hàng, mỗi hàng là một danh sách.")
            for column, value in enumerate(row, 1):
                cell = ws.cell(at + n, column, _value(value))
                if n == 0 and empty and isinstance(value, str):
                    cell.font = Font(bold=True)
                elif not empty and at > 2:  # look like the row above
                    above = ws.cell(at - 1, column)
                    cell.number_format, cell.alignment, cell.border = above.number_format, copy(above.alignment), copy(above.border)
                _format(cell)
                count += 1
    except (AttributeError, ValueError) as exc:
        if isinstance(exc, OfficeError):
            raise
        raise OfficeError("Không ghi được: có ô nằm trong vùng đã gộp hoặc giá trị không hợp lệ.") from exc
    if new:
        for column, cells_ in enumerate(ws.iter_cols(), 1):
            ws.column_dimensions[get_column_letter(column)].width = min(60, max(9, *(len(_show(c.value)) + 2 for c in cells_)))
    _draw_charts(book, charts)
    _save(path, book.save)
    return f"Đã ghi {count} ô vào trang “{ws.title}” của {path.name}."


# ------------------------------------------------------------------- PowerPoint
def _deck(path: Path):
    from pptx import Presentation

    return _open(path, SLIDES, Presentation)


def _shapes(shapes) -> Iterator:
    for shape in shapes:
        if hasattr(shape, "shapes"):
            yield from _shapes(shape.shapes)
        else:
            yield shape


def _chart_text(chart) -> list[str]:
    try:
        plot = chart.plots[0]
        return [f"(biểu đồ) {s.name}: " + ", ".join(f"{c}={v}" for c, v in zip(plot.categories, s.values)) for s in plot.series]
    except (IndexError, ValueError, AttributeError):
        return ["(biểu đồ)"]


def slides_text(path: Path) -> str:
    out = []
    for n, slide in enumerate(_deck(path).slides, 1):
        out.append(f"## Trang {n}")
        for shape in _shapes(slide.shapes):
            if shape.has_text_frame and shape.text_frame.text.strip():
                out.append(shape.text_frame.text.strip())
            elif getattr(shape, "has_chart", False) and shape.has_chart:
                out += _chart_text(shape.chart)
            elif getattr(shape, "has_table", False) and shape.has_table:
                out += ["| " + " | ".join(c.text for c in row.cells) + " |" for row in shape.table.rows]
        if slide.has_notes_slide and (notes := slide.notes_slide.notes_text_frame) and notes.text.strip():
            out.append("Ghi chú: " + notes.text.strip())
    return "\n".join(out)


INK, COLORS = "14533E", ("14533E", "D0682F", "3458C4", "946C00", "8A4F9E", "5B6862")


def _slide_table(slide, rows: object, left, top, width, n: int) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    _INK, _PALE, _WHITE, _TEXT = (RGBColor.from_string(c) for c in (INK, "EEF4F1", "FFFFFF", "17211D"))
    if not isinstance(rows, list) or not rows or not all(isinstance(r, list) and r for r in rows) or len(rows) > 15 or len(rows[0]) > 8:
        raise OfficeError(f"Trang {n + 1}: table là danh sách hàng, tối đa 15 hàng và 8 cột.")
    table = slide.shapes.add_table(len(rows), len(rows[0]), left, top, width, Inches(.4 * len(rows))).table
    for r, row in enumerate(rows):
        for c in range(len(rows[0])):
            cell = table.cell(r, c)
            value = row[c] if c < len(row) else None
            cell.text = f"{value:,}".replace(",", ".") if isinstance(value, int) and not isinstance(value, bool) and abs(value) >= 10_000 else _show(value)
            paragraph = cell.text_frame.paragraphs[0]
            paragraph.font.size = Pt(16 if len(rows) < 9 else 12)
            if isinstance(value, (int, float)):
                paragraph.alignment = PP_ALIGN.RIGHT
            cell.fill.solid()
            cell.fill.fore_color.rgb = _INK if r == 0 else _PALE if r % 2 == 0 else _WHITE
            paragraph.font.color.rgb = _WHITE if r == 0 else _TEXT


def _slide_chart(slide, spec: object, left, top, width, n: int) -> None:
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE as Kind
    from pptx.enum.chart import XL_LEGEND_POSITION
    from pptx.util import Inches, Pt

    kinds = {"column": Kind.COLUMN_CLUSTERED, "bar": Kind.BAR_CLUSTERED, "line": Kind.LINE_MARKERS, "area": Kind.AREA, "pie": Kind.PIE}
    series = spec.get("series") if isinstance(spec, dict) else None
    if (not isinstance(series, dict) or not series or spec.get("type") not in kinds or not isinstance(spec.get("labels"), list)
            or not all(isinstance(v, list) and len(v) == len(spec["labels"]) and all(x is None or isinstance(x, (int, float)) for x in v) for v in series.values())):
        raise OfficeError(f'Trang {n + 1}: chart phải có dạng {{"type": "column|bar|line|area|pie", "labels": ["Q1", "Q2"], '
                          '"series": {"Doanh thu": [10, 12]}}, số giá trị bằng số nhãn.')
    data = CategoryChartData()
    data.categories = [str(x) for x in spec["labels"]]
    for name, values in series.items():
        data.add_series(str(name), values)
    chart = slide.shapes.add_chart(kinds[spec["type"]], left, top, width, Inches(5), data).chart
    chart.font.size = Pt(14)
    chart.has_legend = spec["type"] == "pie" or len(series) > 1
    if chart.has_legend:
        chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    chart.has_title = False
    for k, one in enumerate(chart.plots[0].series if spec["type"] != "pie" else ()):
        look = one.format.line if spec["type"] == "line" else one.format.fill
        if spec["type"] == "line":
            look.color.rgb, look.width = RGBColor.from_string(COLORS[k % len(COLORS)]), Pt(3)
        else:
            look.solid()
            look.fore_color.rgb = RGBColor.from_string(COLORS[k % len(COLORS)])
    if spec["type"] != "pie":
        chart.value_axis.major_gridlines.format.line.color.rgb = RGBColor.from_string("DFE5E2")
        chart.value_axis.format.line.fill.background()
        chart.value_axis.tick_labels.number_format, chart.value_axis.tick_labels.number_format_is_linked = "#,##0.##", False
    if spec["type"] == "pie":
        chart.plots[0].has_data_labels = True
        chart.plots[0].data_labels.show_percentage, chart.plots[0].data_labels.show_value = True, False


def slides_write(path: Path, slides: list) -> str:
    """A new deck. Each slide is ``{"title", "bullets", "table" or "chart", "notes"}``; the first with little text is the cover."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    if path.suffix.lower() not in SLIDES:
        raise OfficeError("Tên tệp PowerPoint phải có đuôi .pptx.")
    if not slides or len(slides) > 100 or not all(isinstance(s, dict) for s in slides):
        raise OfficeError("slides phải là danh sách từ 1 đến 100 trang, mỗi trang có title và bullets.")
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    for n, spec in enumerate(slides):
        bullets = spec.get("bullets") or []
        bullets = [bullets] if isinstance(bullets, str) else bullets
        if not isinstance(bullets, list):
            raise OfficeError(f"Trang {n + 1}: bullets phải là một danh sách.")
        cover = n == 0 and len(bullets) < 2 and not spec.get("table") and not spec.get("chart")
        slide = deck.slides.add_slide(deck.slide_layouts[0 if cover else 1])
        # The built-in layouts are drawn for a 4:3 page
        title, body = slide.shapes.title, slide.placeholders[1]
        for shape, top, height in ((title, 2.2 if cover else .5, 1.6 if cover else 1.1), (body, 4 if cover else 1.8, 1.4 if cover else 5)):
            shape.left, shape.top, shape.width, shape.height = Inches(.9), Inches(top), Inches(11.5), Inches(height)
        title.text = str(spec.get("title") or "")
        heading = title.text_frame.paragraphs[0]
        heading.alignment, heading.font.bold, heading.font.size = PP_ALIGN.LEFT, True, Pt(40 if cover else 30)
        heading.font.color.rgb = RGBColor.from_string(INK)
        title.text_frame.word_wrap = True
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(.28), deck.slide_height)
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor.from_string(INK)
        bar.line.fill.background()
        body.text_frame.word_wrap = True
        for k, line in enumerate(bullets):
            paragraph = body.text_frame.paragraphs[0] if k == 0 else body.text_frame.add_paragraph()
            text = str(line)
            paragraph.alignment, paragraph.font.size = PP_ALIGN.LEFT, Pt(20 if spec.get("chart") or spec.get("table") or len(bullets) > 6 else 24)
            paragraph.text, paragraph.level = text.strip().lstrip("-• ").strip(), min((len(text) - len(text.lstrip())) // 2, 4)
        if spec.get("table") or spec.get("chart"):
            shape_top = Inches(1.8)
            if bullets:  # text on the left, the figure on the right
                body.width = Inches(4.6)
            elif not cover:
                body._element.getparent().remove(body._element)
            left, width = (Inches(5.8), Inches(6.6)) if bullets else (Inches(.9), Inches(11.5))
            if spec.get("table"):
                _slide_table(slide, spec["table"], left, shape_top, width, n)
            else:
                _slide_chart(slide, spec["chart"], left, shape_top, width, n)
        if spec.get("notes"):
            slide.notes_slide.notes_text_frame.text = str(spec["notes"])
    _save(path, deck.save)
    return f"Đã tạo {path.name} với {len(slides)} trang."


def slides_edit(path: Path, find: str, replace: str) -> str:
    deck, count = _deck(path), 0
    for slide in deck.slides:
        frames = [s.text_frame for s in _shapes(slide.shapes) if s.has_text_frame]
        frames += [c.text_frame for s in _shapes(slide.shapes) if getattr(s, "has_table", False) and s.has_table for row in s.table.rows for c in row.cells]
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            frames.append(slide.notes_slide.notes_text_frame)
        count += sum(_replace(p, find, replace) for f in frames for p in f.paragraphs)
    if not count:
        raise OfficeError(f"Không thấy đoạn cần thay trong {path.name}. Hãy đọc lại tệp và chép đúng từng chữ, trong một dòng.")
    _save(path, deck.save)
    return f"Đã thay {count} chỗ trong {path.name}."


# ------------------------------------------------------------------- PDF
def pdf_text(path: Path, first: int = 1) -> str:
    from pypdf import PdfReader

    out, size = [], 0
    pages = _open(path, PDF, lambda data: list(PdfReader(data).pages))
    for n, page in enumerate(pages[max(first, 1) - 1:], max(first, 1)):
        try:
            text = page.extract_text().strip()
        except Exception:  # one odd page should not hide the others
            text = "(không đọc được trang này)"
        out.append(f"## Trang {n}/{len(pages)}\n{text}")
        size += len(text)
        if size > MAX_TEXT and n < len(pages):
            return "\n\n".join([*out, f"(còn nữa; đọc tiếp từ trang {n + 1})"])
    if not size:
        raise OfficeError(f"{path.name} không có chữ để đọc, có thể là bản quét ảnh.")
    return "\n\n".join(out)


def text_of(path: Path) -> str | None:
    """Text of any supported file, or None when it is another kind or cannot be read."""
    suffix = path.suffix.lower()
    read = word_text if suffix in WORD else excel_text if suffix in EXCEL else slides_text if suffix in SLIDES else pdf_text if suffix in PDF else None
    try:
        return read(path) if read else None
    except (OfficeError, OSError):
        return None
