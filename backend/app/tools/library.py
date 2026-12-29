"""Search inside every document of a project at once.

Text is cut into pieces and indexed with SQLite FTS5 (BM25). Each piece carries its file name and nearest heading, so
a piece that only says "tăng 12%" is still found by the name of the report. Pieces are stored by the content of their
file, so a draft copy of the project needs no second reading. Everything stays on this computer.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import closing
from pathlib import Path

from backend.app.chat.store import fold
from backend.app.tools import office, tables

PLAIN = {".md", ".txt", ".html", ".htm", ".rst"}
KINDS = office.OFFICE | tables.CSV | PLAIN
PIECE = 1400            # characters of one piece
MAX_FILES = 3000
MAX_PLAIN = 5 * 1024 * 1024
BUDGET_S = 45           # reading time of one search; the next one goes on from there
SHOWN = 8
_SCHEMA = """
CREATE TABLE IF NOT EXISTS seen(path TEXT PRIMARY KEY, size INTEGER, mtime INTEGER, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files(hash TEXT PRIMARY KEY, problem TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS pieces(id INTEGER PRIMARY KEY, hash TEXT NOT NULL, n INTEGER NOT NULL, head TEXT NOT NULL, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS pieces_hash ON pieces(hash, n);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(folded);
"""
_STOP = frozenset("la va cua co cho cac nhung mot trong voi khong duoc thi ma nhu ve tu den theo tai nay do khi o the of and to in is".split())


def cut(text: str) -> Iterator[tuple[str, str]]:
    """(heading, piece) pairs, cut between lines where possible."""
    head, start, lines, size = "", "", [], 0
    for line in text.splitlines():
        title = re.match(r"\s*#{1,6}\s+(.+)", line)
        if lines and (title or size + len(line) > PIECE):
            yield start, "\n".join(lines)
            lines, size = [], 0
        if title:
            head = title[1].strip()[:160]
        if not lines:
            start = head
        while len(line) > PIECE:
            yield start, line[:PIECE]
            line = line[PIECE:]
        if line.strip():
            lines.append(line)
            size += len(line)
    if lines:
        yield start, "\n".join(lines)


def _pdf_pages(path: Path) -> str:
    """The whole PDF: ``pdf_text`` stops when a reply would get too long, an index must not."""
    from pypdf import PdfReader

    pages = office._open(path, office.PDF, lambda data: list(PdfReader(data).pages))
    out = []
    for n, page in enumerate(pages, 1):
        try:
            out.append(f"## Trang {n}\n{page.extract_text()}")
        except Exception:  # one odd page should not hide the others
            continue
    return "\n".join(out)


def read(path: Path) -> str:
    kind = path.suffix.lower()
    if kind in office.WORD:
        return office.word_text(path)
    if kind in office.EXCEL:
        return office.excel_text(path)
    if kind in office.SLIDES:
        return office.slides_text(path)
    if kind in office.PDF:
        return _pdf_pages(path)
    if path.stat().st_size > MAX_PLAIN:
        raise office.OfficeError("tệp quá lớn")
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1258", "replace")
    return re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", text, flags=re.S | re.I) if kind in (".html", ".htm") else text


def find(bases: Iterable[Path]) -> Iterator[tuple[Path, str]]:
    """(file, name to show) for every document."""
    count = 0
    for i, base in enumerate(bases):
        for folder, folders, names in os.walk(base):
            folders[:] = sorted(f for f in folders if not f.startswith((".", "$")) and f not in ("node_modules", "__pycache__", "dist", "build"))
            for name in sorted(names):
                if Path(name).suffix.lower() in KINDS and not name.startswith("~$"):
                    path = Path(folder) / name
                    yield path, path.relative_to(base).as_posix() if i == 0 else str(path)
                    count += 1
                    if count >= MAX_FILES:
                        return


class Library:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _db(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=20)
        db.executescript(_SCHEMA)
        return db

    def _index(self, db: sqlite3.Connection, files: list[tuple[Path, str]]) -> tuple[dict[str, str], int]:
        """Read new and changed files. Returns {hash: name} of what can be searched, and how many files are still to read."""
        until, ready, left = time.monotonic() + BUDGET_S, {}, 0
        known = {h for h, in db.execute("SELECT hash FROM files")}
        for path, name in files:
            try:
                stat, key = path.stat(), str(path)
                row = db.execute("SELECT hash FROM seen WHERE path=? AND size=? AND mtime=?", (key, stat.st_size, stat.st_mtime_ns)).fetchone()
                if row and row[0] in known:
                    ready.setdefault(row[0], name)
                    continue
                if time.monotonic() > until:
                    left += 1
                    continue
                if stat.st_size > office.MAX_FILE:
                    continue
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if digest not in known:
                    problem, pieces = "", []
                    try:
                        pieces = list(cut(read(path)))
                    except Exception as exc:  # a damaged or locked document must not stop the search
                        problem = str(exc)[:200] or type(exc).__name__
                    db.execute("INSERT OR REPLACE INTO files VALUES(?,?)", (digest, problem))
                    for n, (head, text) in enumerate(pieces):
                        cur = db.execute("INSERT INTO pieces(hash,n,head,text) VALUES(?,?,?,?)", (digest, n, head, text))
                        db.execute("INSERT INTO words(rowid,folded) VALUES(?,?)", (cur.lastrowid, fold(f"{Path(name).stem.replace('_', ' ')} {head} {text}")))
                    known.add(digest)
                db.execute("INSERT OR REPLACE INTO seen VALUES(?,?,?,?)", (key, stat.st_size, stat.st_mtime_ns, digest))
                db.commit()
                ready.setdefault(digest, name)
            except OSError:
                continue
        return ready, left

    def search(self, bases: list[Path], query: str) -> str:
        files = list(find(bases))
        if not files:
            return "Không có tài liệu nào để tìm."
        words = [w for w in dict.fromkeys(re.findall(r"\w+", fold(query))) if w not in _STOP][:24]
        if not words:
            raise office.OfficeError("Hãy cho từ khóa cụ thể hơn.")
        with closing(self._db()) as db:
            ready, left = self._index(db, files)
            db.execute("CREATE TEMP TABLE here(hash TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO here VALUES(?)", [(h,) for h in ready])
            rows = db.execute(
                "SELECT p.hash, p.n, p.head, p.text FROM words w JOIN pieces p ON p.id=w.rowid JOIN here USING(hash) "
                "WHERE words MATCH ? ORDER BY bm25(words) LIMIT 60", (" OR ".join(f'"{w}"' for w in words),)).fetchall()
            # BM25 favours a rare word said often; a piece holding more of the asked words comes first
            rows = sorted(enumerate(rows), key=lambda r: r[0] / 10 - 3 * sum(w in fold(f"{ready[r[1][0]]} {r[1][2]} {r[1][3]}") for w in words))
            out, per = [], {}
            for _, (digest, n, head, text) in rows:
                if per.get(digest, 0) >= 3:  # leave room for other documents
                    continue
                per[digest] = per.get(digest, 0) + 1
                after = db.execute("SELECT text FROM pieces WHERE hash=? AND n=?", (digest, n + 1)).fetchone()
                out.append(f"### {ready[digest]}{' › ' + head if head else ''}\n{text}" + (f"\n{after[0][:300]}…" if after else ""))
                if len(out) == SHOWN:
                    break
            bad = [ready[h] for h, in db.execute("SELECT hash FROM files JOIN here USING(hash) WHERE problem<>''")]
        notes = [f"Đã tìm trong {len(ready)} tài liệu."]
        if left:
            notes.append(f"Còn {left} tài liệu chưa đọc kịp. Gọi lại cùng câu hỏi để đọc tiếp.")
        if bad:
            notes.append("Không đọc được: " + ", ".join(bad[:10]) + ".")
        return "\n\n".join([" ".join(notes), *(out or ["Không thấy đoạn nào khớp. Thử từ khác."])])

    def prune(self) -> None:
        """Forget the text of documents that are gone."""
        if not self.path.exists():
            return
        with closing(self._db()) as db:
            gone = [(p,) for p, in db.execute("SELECT path FROM seen").fetchall() if not Path(p).exists()]
            db.executemany("DELETE FROM seen WHERE path=?", gone)
            old = [h for h, in db.execute("SELECT hash FROM files WHERE hash NOT IN (SELECT hash FROM seen)")]
            for digest in old:
                db.execute("DELETE FROM words WHERE rowid IN (SELECT id FROM pieces WHERE hash=?)", (digest,))
                db.execute("DELETE FROM pieces WHERE hash=?", (digest,))
                db.execute("DELETE FROM files WHERE hash=?", (digest,))
            db.commit()
            if old:
                db.execute("VACUUM")
