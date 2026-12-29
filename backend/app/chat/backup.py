"""Daily copies of the chat database, and a way back when it is damaged."""
from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

log = logging.getLogger(__name__)
KEEP = 7


def _sound(path: Path) -> bool:
    try:
        with closing(sqlite3.connect(path, timeout=10)) as db:
            return db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc) or "busy" in str(exc):  # in use is not damaged
            return True
        return False
    except sqlite3.DatabaseError:
        return False


def copies(path: Path) -> list[Path]:
    """Newest first."""
    return sorted((path.parent / "backups").glob(f"{path.stem}-????-??-??.db"), reverse=True)


def back_up(path: Path, today: date | None = None) -> Path | None:
    """One copy a day, the newest KEEP of them."""
    if not path.exists():
        return None
    target = path.parent / "backups" / f"{path.stem}-{(today or date.today()).isoformat()}.db"
    if target.exists():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    part.unlink(missing_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as source, closing(sqlite3.connect(part)) as out:
        source.backup(out)
        out.execute("PRAGMA journal_mode=DELETE")
    os.replace(part, target)
    for old in copies(path)[KEEP:]:
        old.unlink(missing_ok=True)
    return target


def rescue(path: Path) -> str:
    """Put the newest sound copy in place of a damaged database. The damaged one is kept. Returns a note for the log."""
    if not path.exists() or _sound(path):
        return ""
    aside = path.with_name(f"{path.stem}-damaged-{datetime.now():%Y%m%d-%H%M%S}.db")
    os.replace(path, aside)
    for tail in ("-wal", "-shm"):
        extra = path.with_name(path.name + tail)
        if extra.exists():
            os.replace(extra, aside.with_name(aside.name + tail))
    for copy in copies(path):
        if _sound(copy):
            with closing(sqlite3.connect(copy)) as source, closing(sqlite3.connect(path)) as out:
                source.backup(out)
            note = f"Dữ liệu chat bị hỏng, đã khôi phục bản ngày {copy.stem[-10:]}. Tệp hỏng được giữ ở {aside.name}."
            log.warning(note)
            return note
    note = f"Dữ liệu chat bị hỏng và chưa có bản sao, nên bắt đầu dữ liệu mới. Tệp hỏng được giữ ở {aside.name}."
    log.warning(note)
    return note
