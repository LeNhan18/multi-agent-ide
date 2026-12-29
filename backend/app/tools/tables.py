"""Exact answers from tables: SQL over spreadsheets and CSV files, and the usual finance formulas.

Language models add up badly, so they ask for the numbers here and only explain them.
"""
from __future__ import annotations

import ast
import csv
import io
import math
import operator
import re
import sqlite3
import statistics
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path

from backend.app.tools.office import EXCEL, MAX_FILE, OfficeError, _book, excel_write

CSV = {".csv", ".tsv"}
MAX_ROWS = 300_000
SHOWN = 200
SECONDS = 20


def _name(text: object, taken: set[str], fallback: str) -> str:
    """A column or table name that needs no quoting: 'Doanh thu (đ)' becomes doanh_thu_d."""
    plain = unicodedata.normalize("NFD", str(text or "").replace("đ", "d").replace("Đ", "D"))
    plain = re.sub(r"\W+", "_", "".join(c for c in plain if not unicodedata.combining(c)).lower()).strip("_") or fallback
    name = plain = "c_" + plain if plain[0].isdigit() else plain
    n = 2
    while name in taken:
        name, n = f"{plain}_{n}", n + 1
    taken.add(name)
    return name


def _bare(text: str) -> tuple[str, bool] | None:
    """The digits of a written number without currency signs, and whether it is a percentage."""
    s = re.sub(r"^\((.*)\)$", r"-\1", text.strip())
    s = re.sub(r"[\s\u00a0]|₫|đ$|VND$|USD$|[$€£¥]", "", s, flags=re.I)
    percent, s = s.endswith("%"), s.rstrip("%")
    if not re.fullmatch(r"[-+]?\d[\d.,]*", s) or re.fullmatch(r"0\d+", s):  # 0901… is a phone number or a code
        return None
    return s, percent


def _decimal_mark(texts: list[str]) -> str:
    """How one column writes decimals. 20.000 alone could be twenty or twenty thousand; its neighbours tell."""
    for mark, other in ((".", ","), (",", ".")):
        tails = [t for t in texts if mark in t]
        if any(other in t and t.rfind(mark) > t.rfind(other) for t in tails):
            return mark
    for mark in ".,":
        tails = [t for t in texts if mark in t]
        if tails and not all(re.fullmatch(rf"[-+]?[1-9]\d{{0,2}}(\{mark}\d{{3}})+", t) for t in tails):
            return mark
    return ""  # every mark separates thousands


def numbers(column: list[object]) -> list[object]:
    """Turn a column of written numbers into numbers. A column with other text in it stays as it is."""
    texts = [v for v in column if isinstance(v, str) and v.strip()]
    read = {t: _bare(t) for t in texts}
    good = [r for r in read.values() if r]
    if not good or len(good) < len(read) * 0.8:
        return column
    mark = _decimal_mark([r[0] for r in good])

    def value(cell: object) -> object:
        if not isinstance(cell, str) or not (found := read.get(cell)):
            return cell
        text, percent = found
        text = re.sub(r"[.,]", lambda m: "." if m[0] == mark else "", text)
        try:
            result = float(text)
        except ValueError:
            return cell
        result = result / 100 if percent else result
        return int(result) if result.is_integer() and abs(result) < 2**53 else result
    return [value(c) for c in column]


def _cell(value: object) -> object:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, datetime):
        return value.date().isoformat() if (value.hour, value.minute, value.second) == (0, 0, 0) else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return value if value is None or isinstance(value, (int, float, str)) else str(value)


def _csv(path: Path) -> list[list[object]]:
    if path.stat().st_size > MAX_FILE * 3:
        raise OfficeError(f"{path.name} quá lớn.")
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1258", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    head = "\n".join(text.splitlines()[:20])
    try:
        mark = "\t" if path.suffix.lower() == ".tsv" else csv.Sniffer().sniff(head, ",;\t|").delimiter
    except csv.Error:
        mark = ","
    return [[c if c.strip() else None for c in row] for row in csv.reader(io.StringIO(text), delimiter=mark)]


def _tables(path: Path) -> dict[str, list[list[object]]]:
    if path.suffix.lower() in CSV:
        return {"data": _csv(path)}
    if path.suffix.lower() not in EXCEL:
        raise OfficeError("Công cụ này đọc tệp .xlsx, .xlsm, .csv và .tsv.")
    book, taken = _book(path, data_only=True, read_only=True), set()
    return {_name(ws.title, taken, "sheet"): [[_cell(c) for c in row] for row in ws.iter_rows(values_only=True)]
            for ws in book.worksheets}


class _Median:
    def __init__(self) -> None:
        self.values: list[float] = []

    def step(self, value: object) -> None:
        if isinstance(value, (int, float)):
            self.values.append(value)

    def finalize(self) -> float | None:
        return statistics.median(self.values) if self.values else None


class _Deviation(_Median):
    def finalize(self) -> float | None:
        return statistics.stdev(self.values) if len(self.values) > 1 else None


class _Correlation:
    def __init__(self) -> None:
        self.pairs: list[tuple[float, float]] = []

    def step(self, a: object, b: object) -> None:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            self.pairs.append((a, b))

    def finalize(self) -> float | None:
        try:
            return statistics.correlation(*zip(*self.pairs))
        except (statistics.StatisticsError, TypeError):
            return None


def _load(path: Path) -> tuple[sqlite3.Connection, list[str]]:
    """An in-memory database of the file and a description of its tables."""
    db, about = sqlite3.connect(":memory:"), []
    db.create_aggregate("median", 1, _Median)
    db.create_aggregate("stdev", 1, _Deviation)
    db.create_aggregate("corr", 2, _Correlation)
    for table, rows in _tables(path).items():
        rows = [r for r in rows if any(v not in (None, "") for v in r)]
        if not rows:
            continue
        if len(rows) > MAX_ROWS:
            raise OfficeError(f"{path.name} có hơn {MAX_ROWS:,} hàng.")
        # Reports often start with a title: the header is the first row that is as full as the ones below it
        full = max(sum(v not in (None, "") for v in r) for r in rows[:30])
        top = next(i for i, r in enumerate(rows[:30]) if sum(v not in (None, "") for v in r) >= max(1, full * 0.7))
        width, taken = max(len(r) for r in rows), set()
        head, body = rows[top], [list(r) + [None] * (width - len(r)) for r in rows[top + 1:]]
        columns = [numbers([r[i] for r in body]) for i in range(width)]
        body = list(zip(*columns)) if body else []
        names = [_name(head[i] if i < len(head) else "", taken, f"cot_{i + 1}") for i in range(width)]
        db.execute(f'CREATE TABLE "{table}" (' + ", ".join(f'"{n}"' for n in names) + ")")
        db.executemany(f'INSERT INTO "{table}" VALUES ({",".join("?" * width)})', body)
        lines = []
        for i, n in enumerate(names):
            values = [r[i] for r in body if r[i] not in (None, "")]
            numeric = [v for v in values if isinstance(v, (int, float))]
            kind = "number" if values and len(numeric) == len(values) else "text" if not numeric else f"mixed, {len(values) - len(numeric)} not numeric"
            extra = f", {min(numeric)} to {max(numeric)}" if numeric else ", e.g. " + "; ".join(dict.fromkeys(str(v)[:30] for v in values[:60]) if values else [])[:90]
            original = str(head[i]).strip() if i < len(head) and head[i] else ""
            lines.append(f"  {n}" + (f" ({original})" if original and original != n else "") + f": {kind}, {len(body) - len(values)} empty{extra if values else ''}")
        about.append(f"table {table}: {len(body)} rows\n" + "\n".join(lines))
    db.commit()
    if not about:
        raise OfficeError(f"{path.name} không có dữ liệu.")
    return db, about


def describe(path: Path) -> str:
    db, about = _load(path)
    db.close()
    return "\n\n".join(about)


def query(path: Path, sql: str, target: Path | None = None, sheet: str = "Kết quả") -> str:
    """Run one SELECT. With ``target`` the whole result goes to a new sheet there."""
    if not re.match(r"\s*(?:select|with)\b", sql, re.I):
        raise OfficeError("Chỉ chạy được một câu SELECT.")
    db, about = _load(path)
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, getattr(sqlite3, "SQLITE_RECURSIVE", 33)}
    db.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY)
    late = time.monotonic() + SECONDS
    db.set_progress_handler(lambda: time.monotonic() > late, 10_000)
    try:
        cursor = db.execute(sql.strip().rstrip(";"))
        names = [c[0] for c in cursor.description]
        rows = cursor.fetchmany(MAX_ROWS if target else SHOWN + 1)
    except sqlite3.Error as exc:
        hint = "Câu truy vấn chạy quá lâu." if "interrupt" in str(exc) else f"SQL sai: {exc}."
        raise OfficeError(f"{hint}\nCác bảng:\n" + "\n\n".join(about)) from exc
    finally:
        db.close()
    if target:
        done = excel_write(target, sheet, rows=[names, *(list(r) for r in rows)])
        return f"{done} {len(rows)} hàng."
    shown = ["| " + " | ".join(names) + " |", "|" + " --- |" * len(names)]
    shown += ["| " + " | ".join("" if v is None else str(round(v, 6) if isinstance(v, float) else v).replace("|", "\\|") for v in r) + " |" for r in rows[:SHOWN]]
    return "\n".join(shown) + (f"\n(only the first {SHOWN} rows; add up or filter in SQL)" if len(rows) > SHOWN else "")


# ------------------------------------------------------------------- finance
def npv(rate: float, flows: list[float]) -> float:
    """Present value of flows at the end of periods 1, 2, …, as in Excel."""
    return sum(f / (1 + rate) ** (n + 1) for n, f in enumerate(flows))


def irr(flows: list[float]) -> float:
    """Rate that brings flows from period 0 on to zero."""
    def value(rate: float) -> float:
        return sum(f / (1 + rate) ** n for n, f in enumerate(flows))
    steps = [-0.99, -0.9, -0.5, -0.2, *(x / 20 for x in range(0, 41)), 3, 5, 10, 100]
    for low, high in zip(steps, steps[1:]):
        if value(low) == 0:
            return low
        if value(low) * value(high) < 0:
            for _ in range(200):
                middle = (low + high) / 2
                low, high = (middle, high) if value(low) * value(middle) > 0 else (low, middle)
            return (low + high) / 2
    raise ValueError("dòng tiền này không có IRR")


def pmt(rate: float, periods: float, amount: float) -> float:
    """Equal payment per period that pays off a loan."""
    return amount / periods if rate == 0 else amount * rate / (1 - (1 + rate) ** -periods)


def pv(rate: float, periods: float, payment: float) -> float:
    return payment * periods if rate == 0 else payment * (1 - (1 + rate) ** -periods) / rate


def fv(rate: float, periods: float, payment: float = 0, start: float = 0) -> float:
    grown = start * (1 + rate) ** periods
    return grown + (payment * periods if rate == 0 else payment * ((1 + rate) ** periods - 1) / rate)


def payback(flows: list[float]) -> float:
    """Periods until the running total of flows from period 0 on is no longer negative."""
    total = 0.0
    for n, flow in enumerate(flows):
        if total < 0 <= total + flow and n:
            return n - 1 + -total / flow
        total += flow
    raise ValueError("chưa hoàn vốn trong các kỳ đã cho")


FUNCTIONS = {
    "npv": npv, "irr": irr, "pmt": pmt, "pv": pv, "fv": fv, "payback": payback,
    "cagr": lambda first, last, periods: (last / first) ** (1 / periods) - 1,
    "breakeven": lambda fixed, price, variable: fixed / (price - variable),
    "sum": sum, "min": min, "max": max, "abs": abs, "round": round, "len": len, "sqrt": math.sqrt, "log": math.log, "exp": math.exp,
    "mean": statistics.fmean, "median": statistics.median, "stdev": statistics.stdev,
}
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
              ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def _work(node: ast.AST, known: dict[str, object]) -> object:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in known:
        return known[node.id]
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_work(e, known) for e in node.elts]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_work(node.operand, known))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left, right = _work(node.left, known), _work(node.right, known)
        if not all(isinstance(v, (int, float)) for v in (left, right)):
            raise ValueError("chỉ tính được với số")
        if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or abs(left) > 1e12):
            raise ValueError("lũy thừa quá lớn")
        return _OPERATORS[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS and not node.keywords:
        return FUNCTIONS[node.func.id](*(_work(a, known) for a in node.args))
    raise ValueError("chỉ nhận số, tên đã đặt ở dòng trên, + - * / ** và các hàm " + ", ".join(FUNCTIONS))


def calculate(text: str) -> str:
    """Lines such as ``loan = 500e6`` or ``pmt(0.09/12, 60, loan)``; returns every line with its value."""
    known: dict[str, object] = {}
    out = []
    for line in text.splitlines()[:100]:
        if not line.strip():
            continue
        try:
            step = ast.parse(line.strip()).body[0]
            if isinstance(step, ast.Assign) and len(step.targets) == 1 and isinstance(step.targets[0], ast.Name):
                value = known[step.targets[0].id] = _work(step.value, known)
            elif isinstance(step, ast.Expr):
                value = _work(step.value, known)
            else:
                raise ValueError("chỉ nhận phép tính hoặc tên = phép tính")
        except (ValueError, TypeError, ArithmeticError, SyntaxError, RecursionError, IndexError) as exc:
            raise OfficeError(f"Không tính được dòng “{line.strip()[:120]}”: {exc}.") from exc
        out.append(f"{line.strip()} → {value}")
    if not out:
        raise OfficeError("Chưa có phép tính nào.")
    return "\n".join(out)
