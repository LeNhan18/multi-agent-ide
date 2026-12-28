"""Word, Excel, PowerPoint and PDF files as plain text, and edits to them, without Office installed.

Every function takes a real path the caller has already confined to an allowed folder.
"""
from __future__ import annotations

import io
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
    for part in re.split(r"(\*\*[^*\n]+\*\*|\*[^*\n]+\*)", text):
        bold, italic = part.startswith("**") and len(part) > 4, not part.startswith("**") and part.startswith("*") and len(part) > 2
        run = paragraph.add_run(part[2:-2] if bold else part[1:-1] if italic else part)
        run.bold, run.italic = bold or None, italic or None


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def word_write(path: Path, text: str) -> str:
    """A new document from Markdown: headings, lists, tables, bold and italic."""
    from docx import Document

    document, lines, at = Document(), text.splitlines(), 0
    while at < len(lines):
        line, at = lines[at], at + 1
        if line.lstrip().startswith("|") and at < len(lines) and re.fullmatch(r"\s*\|?[\s:|-]*-[\s:|-]*", lines[at]):
            rows, at = [_cells(line)], at + 1
            while at < len(lines) and lines[at].lstrip().startswith("|"):
                rows.append(_cells(lines[at]))
                at += 1
            table = document.add_table(rows=0, cols=len(rows[0]))
            table.style = "Table Grid"
            for n, row in enumerate(rows):
                for cell, value in zip(table.add_row().cells, row):
                    _inline(cell.paragraphs[0], f"**{value}**" if n == 0 and value and "*" not in value else value)
            document.add_paragraph()
        elif m := re.match(r"(#{1,6})\s+(.*)", line):
            document.add_heading(m[2], 0 if len(m[1]) == 1 and not document.paragraphs else min(len(m[1]), 9))
        elif m := re.match(r"\s*(?:[-*•]|(\d+)[.)])\s+(.*)", line):
            _inline(document.add_paragraph(style="List Number" if m[1] else "List Bullet"), m[2])
        elif line.strip():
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


def _value(value: object) -> object:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise OfficeError("Mỗi ô chỉ nhận chữ, số, đúng/sai hoặc công thức.")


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
    if new:
        if path.suffix.lower() not in EXCEL:
            raise OfficeError("Tên tệp Excel phải có đuôi .xlsx.")
        book = Workbook()
        ws = book.active
        ws.title = (sheet or "Sheet1")[:31]
    else:
        with zipfile.ZipFile(io.BytesIO(_data(path, EXCEL))) as archive:
            lost = {what for name in archive.namelist() for part, what in (
                ("xl/charts/", "biểu đồ"), ("xl/media/", "hình ảnh"), ("xl/pivotTables/", "bảng tổng hợp (pivot)"), ("xl/slicers/", "slicer"),
                ("xl/ctrlProps/", "nút bấm"), ("xl/externalLinks/", "liên kết sang tệp khác")) if name.startswith(part)}
        if lost:
            raise OfficeError(f"{path.name} có {', '.join(sorted(lost))}. Sửa bằng công cụ này sẽ làm mất chúng, nên không sửa. "
                              "Hãy ghi kết quả ra một tệp mới.")
        book = _book(path, keep_vba=path.suffix.lower() == ".xlsm")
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
                count += 1
    except (AttributeError, ValueError) as exc:
        if isinstance(exc, OfficeError):
            raise
        raise OfficeError("Không ghi được: có ô nằm trong vùng đã gộp hoặc giá trị không hợp lệ.") from exc
    if new:
        for column, cells_ in enumerate(ws.iter_cols(), 1):
            ws.column_dimensions[get_column_letter(column)].width = min(60, max(9, *(len(_show(c.value)) + 2 for c in cells_)))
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


def slides_text(path: Path) -> str:
    out = []
    for n, slide in enumerate(_deck(path).slides, 1):
        out.append(f"## Trang {n}")
        for shape in _shapes(slide.shapes):
            if shape.has_text_frame and shape.text_frame.text.strip():
                out.append(shape.text_frame.text.strip())
            elif getattr(shape, "has_table", False) and shape.has_table:
                out += ["| " + " | ".join(c.text for c in row.cells) + " |" for row in shape.table.rows]
        if slide.has_notes_slide and (notes := slide.notes_slide.notes_text_frame) and notes.text.strip():
            out.append("Ghi chú: " + notes.text.strip())
    return "\n".join(out)


def slides_write(path: Path, slides: list) -> str:
    """A new deck. Each slide is ``{"title", "bullets", "notes"}``; the first without bullets is the cover."""
    from pptx import Presentation
    from pptx.util import Inches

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
        cover = n == 0 and len(bullets) < 2
        slide = deck.slides.add_slide(deck.slide_layouts[0 if cover else 1])
        # The built-in layouts are drawn for a 4:3 page
        title, body = slide.shapes.title, slide.placeholders[1]
        for shape, top, height in ((title, 2.2 if cover else .5, 1.6 if cover else 1.1), (body, 4 if cover else 1.8, 1.4 if cover else 5)):
            shape.left, shape.top, shape.width, shape.height = Inches(.9), Inches(top), Inches(11.5), Inches(height)
        title.text = str(spec.get("title") or "")
        body.text_frame.word_wrap = True
        for k, line in enumerate(bullets):
            paragraph = body.text_frame.paragraphs[0] if k == 0 else body.text_frame.add_paragraph()
            text = str(line)
            paragraph.text, paragraph.level = text.strip().lstrip("-• ").strip(), min((len(text) - len(text.lstrip())) // 2, 4)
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
