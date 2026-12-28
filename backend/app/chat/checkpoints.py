"""The state of a chat's draft before each message, so the user can go back to any of them.

Only files that differ from the project are kept. Equal contents are stored once.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from pydantic import BaseModel, Field

from backend.app.tools.isolation import ChangeSet, Draft

MAX_BYTES = 200 * 1024 * 1024


class Checkpoint(BaseModel):
    draft: str = ""  # id of the draft it belongs to; empty when there was none yet
    files: dict[str, str] = Field(default_factory=dict)  # name: stored content, empty for a deleted file


class Checkpoints:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _file(self, session_id: str, message_id: int) -> Path:
        return self.root / session_id / f"{int(message_id)}.json"

    def save(self, session_id: str, message_id: int, draft: Draft | None = None, change: ChangeSet | None = None) -> None:
        """Nothing is saved for a draft that is too large or holds links; going back to it is then not offered."""
        point, base = Checkpoint(draft=draft.id if draft else ""), Path(draft.path) if draft else None
        blobs = self.root / session_id / "blobs"
        blobs.mkdir(parents=True, exist_ok=True)
        if base and change:
            files = [base / f for f in change.files]
            if any(f.is_symlink() or f.is_dir() for f in files) or sum(f.stat().st_size for f in files if f.is_file()) > MAX_BYTES:
                return
            for name, file in zip(change.files, files):
                if not file.is_file():
                    point.files[name] = ""
                    continue
                digest = hashlib.sha256(file.read_bytes()).hexdigest()
                if not (blobs / digest).exists():
                    shutil.copy2(file, blobs / (digest + ".tmp"))
                    (blobs / (digest + ".tmp")).replace(blobs / digest)
                point.files[name] = digest
        self._file(session_id, message_id).write_text(point.model_dump_json(), encoding="utf-8")

    def load(self, session_id: str, message_id: int) -> Checkpoint | None:
        try:
            return Checkpoint.model_validate_json(self._file(session_id, message_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def ids(self, session_id: str) -> list[int]:
        folder = self.root / session_id
        return sorted(int(f.stem) for f in folder.glob("*.json") if f.stem.isdigit()) if folder.is_dir() else []

    def contents(self, session_id: str, point: Checkpoint) -> dict[str, Path | None]:
        return {name: self.root / session_id / "blobs" / digest if digest else None for name, digest in point.files.items()}

    def forget_from(self, session_id: str, message_id: int) -> None:
        for known in self.ids(session_id):
            if known >= message_id:
                self._file(session_id, known).unlink(missing_ok=True)

    def delete(self, session_id: str) -> None:
        shutil.rmtree(self.root / session_id, ignore_errors=True)
