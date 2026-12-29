"""Files made from a reply: PDF pages from Markdown, and pictures of the charts an assistant wrote."""
from __future__ import annotations

import io
import json
import math
import os
import re
from functools import cache
from pathlib import Path
from xml.sax.saxutils import escape

from backend.app.tools.office import OfficeError

SERIES = ("#257de0", "#f47230", "#00b894", "#f2a600")  # the chat's own chart colours, in the same order
INK, MUTED, GRID = "#17211d", "#5b6862", "#dfe5e2"
# (regular, bold, italic) files that hold Vietnamese, best first
_FONTS = (("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf"), ("arial.ttf", "arialbd.ttf", "ariali.ttf"), ("Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf"),
          ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSans-Italic.ttf"),
          ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf"),
          ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf"))
_MONO = ("consola.ttf", "cour.ttf", "Courier New.ttf", "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf")


@cache
def _font_files() -> dict[str, str]:
    places = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"] if os.name == "nt" else [
        Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path("/usr/share/fonts"), Path.home() / ".fonts"]
    return {p.name: str(p) for place in places if place.is_dir() for p in place.rglob("*.ttf")}


@cache
def fonts() -> tuple[str, str, str, str]:
    """Paths of the regular, bold, italic and fixed-width fonts."""
    found = _font_files()
    for regular, bold, italic in _FONTS:
        if regular in found:
            return (found[regular], found.get(bold, found[regular]), found.get(italic, found[regular]),
                    next((found[m] for m in _MONO if m in found), found[regular]))
    raise OfficeError("Máy này không có phông chữ tiếng Việt để tạo PDF.")


# ------------------------------------------------------------------- Markdown
def blocks(text: str) -> list[tuple]:
    """("title", level, text), ("text", text), ("item", number or 0, depth, text), ("table", rows), ("code", language, text), ("line",)."""
    from backend.app.tools.office import _cells

    out, lines, at, para = [], text.splitlines(), 0, []

    def flush() -> None:
        if para:
            out.append(("text", "\n".join(para)))
            para.clear()

    while at < len(lines):
        line, at = lines[at], at + 1
        if m := re.match(r"\s*```\s*(\S*)", line):
            flush()
            code = []
            while at < len(lines) and not lines[at].lstrip().startswith("```"):
                code.append(lines[at])
                at += 1
            at += 1
            out.append(("code", m[1].lower(), "\n".join(code)))
        elif "|" in line and at < len(lines) and re.fullmatch(r"\s*\|?\s*:?-{2,}[-:|\s]*", lines[at]):
            flush()
            rows, at = [_cells(line)], at + 1
            while at < len(lines) and "|" in lines[at]:
                rows.append(_cells(lines[at]))
                at += 1
            width = len(rows[0])
            out.append(("table", [(r + [""] * width)[:width] for r in rows]))
        elif m := re.match(r"(#{1,6})\s+(.*)", line):
            flush()
            out.append(("title", len(m[1]), m[2].strip()))
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            flush()
            out.append(("line",))
        elif m := re.match(r"(\s*)(?:[-*•]|(\d+)[.)])\s+(.*)", line):
            flush()
            out.append(("item", int(m[2] or 0), min(len(m[1]) // 2, 3), m[3]))
        elif line.strip():
            para.append(line.strip())
        else:
            flush()
    flush()
    return out


# ------------------------------------------------------------------- charts
def read_chart(text: str) -> dict | None:
    """The same rules as the chat page. None when it is not a chart that can be drawn."""
    try:
        data = json.loads(text)
        labels, series = [str(x) for x in data["labels"]], list(data["series"].items())[:4]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    good = all(isinstance(v, list) and len(v) == len(labels) and all(x is None or type(x) in (int, float) and math.isfinite(x) for x in v) for _, v in series)
    if not series or not 0 < len(labels) <= 60 or not good or not any(x is not None for _, v in series for x in v):
        return None
    kind = {"line": "line", "bar": "bar", "pie": "bar"}.get(data.get("type"), "column")
    return {"type": kind, "title": str(data.get("title") or ""), "labels": labels, "series": series}


def number(value: float | None) -> str:
    """1234567.5 as 1.234.567,5"""
    if value is None:
        return "–"
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def chart_rows(chart: dict) -> list[list[str]]:
    return [["", *(name for name, _ in chart["series"])], *([label, *(number(v[i]) for _, v in chart["series"])] for i, label in enumerate(chart["labels"]))]


def draw_chart(chart: dict) -> bytes:
    """A PNG, 1600 pixels wide."""
    from PIL import Image, ImageDraw, ImageFont

    regular, bold, *_ = fonts()
    small, strong = ImageFont.truetype(regular, 26), ImageFont.truetype(bold, 32)
    labels, series, flat = chart["labels"], chart["series"], chart["type"] == "bar"
    n, k, width = len(labels), len(series), 1600
    head = 20 + (54 if chart["title"] else 0) + (46 if k > 1 else 0)
    row = max(58, k * 34 + 22)
    height = head + (n * row + 20 if flat else 620)
    image = Image.new("RGB", (width, height), "white")
    pen = ImageDraw.Draw(image)
    if chart["title"]:
        pen.text((20, 16), chart["title"], INK, strong)
    if k > 1:
        x = 20
        for s, (name, _) in enumerate(series):
            y = head - 38
            pen.rounded_rectangle((x, y + 5, x + 22, y + 27), 5, SERIES[s])
            pen.text((x + 32, y), name, INK, small)
            x += 72 + pen.textlength(name, small)
    values = [v for _, vs in series for v in vs if v is not None]
    low, high = min(0, *values), max(0, *values)
    if chart["type"] == "line" and low == 0 and min(values) > high * .6:
        low = min(values) - (high - min(values)) * .3
    high = high if high > low else low + 1
    raw = (high - low) / 4
    power = 10 ** math.floor(math.log10(raw))
    step = next(s * power for s in (1, 2, 2.5, 5, 10) if s * power >= raw * .999)
    low, high = math.floor(low / step) * step, math.ceil(high / step) * step

    def fit(text: str, room: float) -> str:
        if pen.textlength(text, small) <= room:
            return text
        while text and pen.textlength(text + "…", small) > room:
            text = text[:-1]
        return text + "…"

    if flat:
        left = min(width * .36, max(pen.textlength(x, small) for x in labels) + 40)
        ends = max(pen.textlength(number(v), small) for v in values) + 24

        def px(v: float) -> float:
            return left + (v - low) / (high - low) * (width - left - ends)

        for i, label in enumerate(labels):
            top = head + i * row
            name = fit(label, left - 36)
            pen.text((left - 18 - pen.textlength(name, small), top + row / 2 - 17), name, MUTED, small)
            for s, (_, vs) in enumerate(series):
                if vs[i] is not None:
                    y, a, b = top + (row - k * 34) / 2 + s * 34, px(min(0, vs[i])), px(max(0, vs[i]))
                    pen.rounded_rectangle((a, y, max(b, a + 2), y + 28), 6, SERIES[s], corners=(vs[i] < 0, vs[i] >= 0, vs[i] >= 0, vs[i] < 0))
                    pen.text((b + 10, y - 3), number(vs[i]), INK, small)
        pen.line((px(0), head, px(0), head + n * row), MUTED, 2)
    else:
        ticks = [low + step * i for i in range(round((high - low) / step) + 1)]
        left, bottom, top = max(pen.textlength(number(t), small) for t in ticks) + 40, height - 56, head + 20

        def py(v: float) -> float:
            return bottom - (v - low) / (high - low) * (bottom - top)

        for t in ticks:
            pen.line((left, py(t), width - 20, py(t)), MUTED if abs(t) < step / 1e6 else GRID, 2)
            pen.text((left - 16 - pen.textlength(number(t), small), py(t) - 17), number(t), MUTED, small)
        slot = (width - 20 - left) / n
        every = max(1, math.ceil(max(min(pen.textlength(x, small), 220) + 20 for x in labels) / slot))
        for i, label in enumerate(labels):
            if i % every == 0:
                name = fit(label, slot * every - 10)
                pen.text((left + slot * (i + .5) - pen.textlength(name, small) / 2, bottom + 14), name, MUTED, small)
        for s, (_, vs) in enumerate(series):
            if chart["type"] == "line":
                points = [None if v is None else (left + slot * (i + .5), py(v)) for i, v in enumerate(vs)]
                for a, b in zip(points, points[1:]):
                    if a and b:
                        pen.line((*a, *b), SERIES[s], 5)
                for p in filter(None, points):
                    pen.ellipse((p[0] - 8, p[1] - 8, p[0] + 8, p[1] + 8), SERIES[s], "white", 2)
            else:
                bar = max(3, min(64, slot * .72 / k - 4))
                for i, v in enumerate(vs):
                    if v is not None:
                        x = left + slot * (i + .5) - (bar + 4) * k / 2 + s * (bar + 4)
                        a, b = py(max(0, v)), py(min(0, v))
                        pen.rounded_rectangle((x, a, x + bar, max(b, a + 2)), min(8, bar / 3), SERIES[s], corners=(v >= 0, v >= 0, v < 0, v < 0))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


# ------------------------------------------------------------------- PDF
def _rich(text: str) -> str:
    """Bold, italic, code and links as ReportLab's small markup; everything else is escaped."""
    out, at = [], 0
    for m in re.finditer(r"`([^`\n]+)`|\*\*(.+?)\*\*|(?<![\w*])\*([^*\n]+)\*(?![\w*])|\[([^\]\n]+)\]\((https?://[^\s)]+)\)", text):
        out.append(escape(text[at:m.start()]))
        at = m.end()
        if m[1]:
            out.append(f'<font face="Office-Mono">{escape(m[1])}</font>')
        elif m[2]:
            out.append(f"<b>{_rich(m[2])}</b>")
        elif m[3]:
            out.append(f"<i>{escape(m[3])}</i>")
        else:
            out.append(f'<link href="{escape(m[5], {chr(34): "&quot;"})}" color="#1f5fb8">{escape(m[4])}</link>')
    return "".join([*out, escape(text[at:])]).replace("\n", "<br/>")


def pdf(text: str, title: str = "") -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFError, TTFont
    from reportlab.platypus import HRFlowable, Image, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

    try:
        for name, file in zip(("Office", "Office-Bold", "Office-Italic", "Office-Mono"), fonts()):
            pdfmetrics.registerFont(TTFont(name, file))
    except TTFError as exc:
        raise OfficeError("Không đọc được phông chữ để tạo PDF.") from exc
    pdfmetrics.registerFontFamily("Office", normal="Office", bold="Office-Bold", italic="Office-Italic", boldItalic="Office-Bold")
    base = ParagraphStyle("base", fontName="Office", fontSize=11, leading=16.5, textColor=INK, spaceAfter=7, splitLongWords=1)
    heads = {n: ParagraphStyle(f"h{n}", base, fontName="Office-Bold", fontSize=size, leading=size * 1.3, spaceBefore=before, spaceAfter=6, keepWithNext=1)
             for n, size, before in ((1, 20, 4), (2, 15, 12), (3, 12.5, 10), (4, 11, 8))}
    cell = ParagraphStyle("cell", base, fontSize=9.5, leading=13, spaceAfter=0)
    code = ParagraphStyle("code", fontName="Office-Mono", fontSize=8.5, leading=12, backColor="#f4f6f5", borderPadding=7, spaceBefore=6, spaceAfter=12, textColor=INK)
    wide = A4[0] - 44 * mm

    def table(rows: list[list[str]]) -> Table:
        numeric = [all(re.fullmatch(r"[-+(]?[\d.,\s]+(%|đ|[a-zA-Z₫$€]{0,4})?\)?|–|", re.sub(r"\*", "", r[c]).strip()) for r in rows[1:]) for c in range(len(rows[0]))]
        sizes = [max(4, min(40, max(len(r[c]) for r in rows))) for c in range(len(rows[0]))]
        total = max(sum(sizes), 1)
        right = ParagraphStyle("right", cell, alignment=2)
        made = Table([[Paragraph(f"<b>{_rich(v)}</b>" if n == 0 else _rich(v), right if numeric[c] and len(rows) > 1 else cell) for c, v in enumerate(r)] for n, r in enumerate(rows)],
                     colWidths=[wide * s / total for s in sizes], repeatRows=1)
        made.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), "#eef3f1"), ("LINEBELOW", (0, 0), (-1, -1), .5, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                  ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        return made

    story: list = []
    for block in blocks(text):
        kind = block[0]
        if kind == "title":
            story.append(Paragraph(_rich(block[2]), heads[min(block[1], 4)]))
        elif kind == "text":
            story.append(Paragraph(_rich(block[1]), base))
        elif kind == "item":
            indent = 16 + block[2] * 16
            story.append(Paragraph(_rich(block[3]), ParagraphStyle("item", base, leftIndent=indent, bulletIndent=indent - 14, spaceAfter=3),
                                   bulletText=f"{block[1]}." if block[1] else "•"))
        elif kind == "table":
            story += [table(block[1]), Spacer(1, 10)]
        elif kind == "line":
            story.append(HRFlowable(width="100%", color=colors.HexColor(GRID), spaceBefore=6, spaceAfter=10))
        elif block[1] == "chart" and (chart := read_chart(block[2])):
            picture = Image(io.BytesIO(draw_chart(chart)))
            scale = min(wide / picture.imageWidth, 200 * mm / picture.imageHeight)
            picture.drawWidth, picture.drawHeight = picture.imageWidth * scale, picture.imageHeight * scale
            story += [picture, Spacer(1, 10)]
        else:
            lines = [line[i:i + 92] for line in block[2].expandtabs(4).splitlines() or [""] for i in range(0, max(len(line), 1), 92)]
            for i in range(0, len(lines), 50):  # a block taller than a page cannot be placed
                story.append(Preformatted("\n".join(lines[i:i + 50]), code))

    def footer(canvas, document) -> None:
        canvas.setFont("Office", 9)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(A4[0] - 22 * mm, 12 * mm, str(document.page))

    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm, bottomMargin=20 * mm, title=title or "AI Office",
                      author="AI Office").build(story or [Paragraph("", base)], onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()
