"""Draft isolation for agents (CLAUDE.md §4.2).

Each agent task works in its own draft and never touches the main workspace directly:

* Git repository root  -> ``git worktree`` at ``.agent-worktrees/<agent>-<task>`` on branch
  ``agent/<agent>/<task>``; promotion is a ``--no-ff`` merge.
* Plain folder         -> snapshot copy at ``.agent-drafts/<agent>-<task>``; promotion copies the
  changed files back after checking that the originals did not change since the snapshot.

A draft only ever merges its own commits, never touches a merge the user has in progress, and copies
what it overwrites in a plain folder to ``backup`` first.

``promote`` requires an ``Approval`` carrying both the reviewer's APPROVE verdict and the
human approver, so the merge step cannot run on an agent's word alone.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
import uuid
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from backend.app.tools.files import IGNORED_DIRS, MAX_FILE_BYTES
from backend.app.tools.office import OFFICE, text_of

WORKTREE_DIR = ".agent-worktrees"
SNAPSHOT_DIR = ".agent-drafts"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# What a build leaves behind. It counts only for files that .gitignore names as well, so a "bin" with sources is safe
BUILT_DIRS = frozenset({"obj", "bin", "dist", "build", "target", "out", ".next", ".nuxt", ".svelte-kit", ".turbo", ".cache", ".parcel-cache", ".vite", ".gradle",
                        ".vs", ".tox", ".nox", ".ruff_cache", ".angular", ".dart_tool", ".terraform", "coverage", "htmlcov", "TestResults", "test-results", "playwright-report"})
BUILT_FILES = (".pyc", ".log", ".dll", ".pdb", ".exe", ".obj", ".o", ".class", ".tsbuildinfo", ".nupkg", ".cache")
AGENT_EMAIL = "agents@ai-office.local"


class DraftError(Exception):
    """Base error for draft operations."""


class DraftConflictError(DraftError):
    """The main workspace changed in a way that conflicts with the draft."""

    def __init__(self, message: str, files: list[str], choosable: bool = False) -> None:
        super().__init__(message)
        self.files = files
        self.choosable = choosable  # promote() can settle these with ``choices``


class DraftBlockedError(DraftError):
    """The workspace is in a state where nothing may be applied. The message is shown to the user."""


class DraftKind(str, Enum):
    GIT_WORKTREE = "git_worktree"
    SNAPSHOT = "snapshot"


class Draft(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    agent_id: str
    task_id: str
    kind: DraftKind
    path: str
    branch: str | None = None
    base_ref: str | None = None
    base_branch: str | None = None
    snapshot: dict[str, str] = Field(default_factory=dict)


class ChangeSet(BaseModel):
    added: list[str] = Field(default_factory=list)
    modified: list[str] = Field(default_factory=list)
    deleted: list[str] = Field(default_factory=list)
    ignored: list[str] = Field(default_factory=list)  # new files that .gitignore leaves out of commits
    diff: str = ""
    parts: dict[str, str] = Field(default_factory=dict)  # the same diff, file by file
    joined: list[str] = Field(default_factory=list)  # applied into files where the user has uncommitted work

    @property
    def is_empty(self) -> bool:
        return not self.files

    @property
    def files(self) -> list[str]:
        return sorted({*self.added, *self.modified, *self.deleted, *self.ignored})


class Approval(BaseModel):
    reviewer_role: str
    reviewer_verdict: Literal["APPROVE", "REJECT"]
    approved_by: str

    @field_validator("approved_by", "reviewer_role")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()


def open_folder() -> Path:
    """An empty temporary folder that a restricted program may enter, with the rights of the temp folder around it.

    ``tempfile`` gives its folders an access list of their own on Windows (Python 3.13), naming only the user. Codex runs
    its commands there with a restricted token, which such a list shuts out: it could not read a single file.
    """
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix="ai-office-"))
    folder = Path(tempfile.gettempdir()) / f"ai-office-{uuid.uuid4().hex}"
    folder.mkdir()
    return folder


def _check_id(kind: str, value: str) -> str:
    if not _ID.fullmatch(value):
        raise DraftError(f"{kind} must match {_ID.pattern}: {value!r}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _walk_files(root: Path) -> dict[str, Path]:
    """Regular files under root (symlinks and ignored dirs skipped), keyed by posix relative path."""
    found: dict[str, Path] = {}
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not (Path(current) / d).is_symlink()]
        for name in files:
            file = Path(current) / name
            if file.is_symlink() or not file.is_file():
                continue
            found[file.relative_to(root).as_posix()] = file
    return found


def _remove_tree(path: Path) -> None:
    """Delete a draft folder. Git marks its objects read-only, which stops a plain delete on Windows."""
    def writable(function, name, _):
        try:
            os.chmod(name, stat.S_IWRITE)
            function(name)
        except OSError:
            pass  # still in use; the caller checks whether the folder is gone

    for wait in (0, 0.2, 0.5, 1):  # a virus scan or a process that is just ending may hold a file for a moment
        time.sleep(wait)
        shutil.rmtree(path, onerror=writable)
        if not path.exists():
            return


def _file_error(exc: OSError) -> DraftError:
    name = f" {exc.filename}" if exc.filename else ""
    return DraftBlockedError(f"Không đọc hoặc ghi được tệp{name}. Có thể tệp đang mở ở chương trình khác. ({exc.strerror or exc})")


def _text_diff(rel: str, before: Path | None, after: Path | None) -> str:
    def load(path: Path | None) -> list[str] | None:
        if path is None:
            return []
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        if path.suffix.lower() in OFFICE and (text := text_of(path)) is not None:
            return [line + "\n" for line in text.splitlines()]
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            return None
        return data.decode("utf-8", errors="replace").splitlines(keepends=True)

    old, new = load(before), load(after)
    if old is None or new is None:
        return f"Binary or large file {rel} changed\n"
    lines = difflib.unified_diff(old, new, fromfile=f"a/{rel}", tofile=f"b/{rel}")
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)


def _together(files: list[str], change: ChangeSet) -> list[str]:
    """A file that became a folder (or the reverse) is one choice: neither half fits without the other."""
    return [f for f in change.files if f in files
            or any(f.startswith(g + "/") or g.startswith(f + "/") for g in files)]


class DraftManager:
    """Creates, inspects, promotes and discards agent drafts for one workspace."""

    def __init__(self, workspace_root: str | Path, max_snapshot_bytes: int = 500 * 1024 * 1024,
                 backup: str | Path | None = None) -> None:
        self.backup = Path(backup) if backup else None
        self.root = Path(workspace_root).resolve()
        if not self.root.is_dir():
            raise DraftError(f"workspace_root does not exist: {self.root}")
        self.max_snapshot_bytes = max_snapshot_bytes

    # ------------------------------------------------------------------ git
    async def _git(self, cwd: Path, *args: str, check: bool = True) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            "git", "-c", "core.quotepath=off", "-c", "core.longpaths=true", *args,
            cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
        )
        out, err = await proc.communicate()
        result = (proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))
        if check and result[0] != 0:
            raise DraftError(f"git {' '.join(args)} failed: {result[2].strip() or result[1].strip()}")
        return result

    async def _office_diff(self, path: Path, base: str, rel: str, new: bool) -> str:
        with tempfile.TemporaryDirectory(prefix="ai-office-") as folder:
            before = Path(folder) / Path(rel).name
            if not new:
                proc = await asyncio.create_subprocess_exec("git", "cat-file", "blob", f"{base}:{rel}", cwd=path,
                                                            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
                before.write_bytes((await proc.communicate())[0])
                if proc.returncode:
                    return ""
            return await asyncio.to_thread(_text_diff, rel, None if new else before, path / rel)

    async def is_git_repo(self) -> bool:
        if shutil.which("git") is None:
            return False
        code, top, _ = await self._git(self.root, "rev-parse", "--show-toplevel", check=False)
        if code != 0 or Path(top.strip()).resolve() != self.root:
            return False
        code, _, _ = await self._git(self.root, "rev-parse", "--verify", "HEAD", check=False)
        return code == 0

    async def uncommitted(self) -> int:
        """Files in the main workspace that a worktree draft does not contain."""
        _, out, _ = await self._git(self.root, "status", "--porcelain")
        return len(out.splitlines())

    async def _exclude_draft_dirs(self) -> None:
        """Keep drafts out of the user's own Git status. The workspace may be a folder inside a repository."""
        if shutil.which("git") is None:
            return
        code, prefix, _ = await self._git(self.root, "rev-parse", "--show-prefix", check=False)
        if code != 0:
            return
        _, out, _ = await self._git(self.root, "rev-parse", "--git-path", "info/exclude")
        exclude = Path(out.strip())
        if not exclude.is_absolute():
            exclude = self.root / exclude
        exclude.parent.mkdir(parents=True, exist_ok=True)
        current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        missing = [p for p in (f"/{prefix.strip()}{WORKTREE_DIR}/", f"/{prefix.strip()}{SNAPSHOT_DIR}/")
                   if p not in current.splitlines()]
        if missing:
            line = "" if not current or current.endswith("\n") else "\n"
            exclude.write_text(current + line + "\n".join(missing) + "\n", encoding="utf-8")

    async def _branch(self) -> str:
        """The branch checked out in the workspace, empty when none is."""
        return (await self._git(self.root, "symbolic-ref", "-q", "--short", "HEAD", check=False))[1].strip()

    async def _own_worktree(self, path: Path) -> None:
        """Refuse a draft folder that lost its link to Git: commands there would act on the user's repository."""
        code, top, _ = await self._git(path, "rev-parse", "--show-toplevel", check=False)
        if code != 0 or Path(top.strip()).resolve() != path.resolve():
            raise DraftBlockedError("Bản nháp này đã hỏng, nên không đọc tiếp để tránh đụng vào dự án của bạn. Hãy bỏ bản nháp.")

    # ------------------------------------------------------------------ lifecycle
    async def create(self, agent_id: str, task_id: str) -> Draft:
        _check_id("agent_id", agent_id)
        _check_id("task_id", task_id)
        name = f"{agent_id}-{task_id}"
        try:
            await self._exclude_draft_dirs()
            if await self.is_git_repo():
                path = self.root / WORKTREE_DIR / name
                branch = f"agent/{agent_id}/{task_id}"
                if path.exists():
                    raise DraftError(f"Draft already exists: {path}")
                _, head, _ = await self._git(self.root, "rev-parse", "HEAD")
                await self._git(self.root, "worktree", "add", "-b", branch, str(path), head.strip())
                return Draft(agent_id=agent_id, task_id=task_id, kind=DraftKind.GIT_WORKTREE,
                             path=str(path), branch=branch, base_ref=head.strip(), base_branch=await self._branch())
            path = self.root / SNAPSHOT_DIR / name
            if path.exists():
                raise DraftError(f"Draft already exists: {path}")
            snapshot = await asyncio.to_thread(self._copy_snapshot, path)
        except OSError as exc:
            raise _file_error(exc) from exc
        return Draft(agent_id=agent_id, task_id=task_id, kind=DraftKind.SNAPSHOT,
                     path=str(path), snapshot=snapshot)

    def _copy_snapshot(self, target: Path) -> dict[str, str]:
        files = _walk_files(self.root)
        total = sum(f.stat().st_size for f in files.values())
        if total > self.max_snapshot_bytes:
            raise DraftError(
                f"Workspace is {total // (1024 * 1024)} MB, above the snapshot limit; "
                "use a Git repository or a smaller folder."
            )
        manifest: dict[str, str] = {}
        target.mkdir(parents=True)
        try:
            for rel, src in files.items():
                dst = target / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                manifest[rel] = _sha256(src)
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
        return manifest

    async def changes(self, draft: Draft) -> ChangeSet:
        path = Path(draft.path)
        if not path.is_dir():
            raise DraftError(f"Draft directory is missing: {path}")
        if draft.kind is DraftKind.GIT_WORKTREE:
            await self._own_worktree(path)
            await self._git(path, "add", "-A")
            _, status, _ = await self._git(path, "diff", "--cached", "--name-status", "--no-renames", "-z", draft.base_ref or "HEAD")
            change, parts = ChangeSet(), status.split("\0")
            entries = list(zip(parts[::2], parts[1::2]))
            for code, rel in entries:
                {"A": change.added, "D": change.deleted}.get(code[:1], change.modified).append(rel)
            _, change.diff, _ = await self._git(path, "diff", "--cached", "--no-renames", "--no-color", "--no-ext-diff", "--submodule=short",
                                             draft.base_ref or "HEAD")
            # Same order as the names above; a file that became a link takes two sections.
            sections = re.split(r"^(?=diff --git )", change.diff, flags=re.M)[1:]
            for code, rel in entries:
                take = 2 if code[:1] == "T" else 1
                change.parts[rel], sections = "".join(sections[:take]), sections[take:]
            # A fresh worktree holds no ignored files, so any found here were made in the draft.
            _, ignored, _ = await self._git(path, "ls-files", "--others", "--ignored", "--exclude-standard", "-z")
            change.ignored = [rel for rel in ignored.split("\0")
                              if rel and not (IGNORED_DIRS | BUILT_DIRS).intersection(Path(rel).parts[:-1]) and not rel.lower().endswith(BUILT_FILES)
                              and self._differs_or_new(path, rel)][:200]
            for code, rel in entries:  # what changed in the words and cells, instead of "binary files differ"
                if Path(rel).suffix.lower() in OFFICE and (path / rel).is_file():
                    change.parts[rel] = await self._office_diff(path, draft.base_ref or "HEAD", rel, code[:1] == "A") or change.parts[rel]
            change.diff = "".join(change.parts[rel] for _, rel in entries)
            change.parts.update({rel: _text_diff(rel, None, path / rel) for rel in change.ignored if (path / rel).is_file()})
            change.diff += "".join(change.parts.get(rel, "") for rel in change.ignored)
            return change
        try:
            return await asyncio.to_thread(self._snapshot_changes, draft)
        except OSError as exc:
            raise _file_error(exc) from exc

    def _snapshot_changes(self, draft: Draft) -> ChangeSet:
        current = _walk_files(Path(draft.path))
        change = ChangeSet()
        parts = change.parts
        originals = self.root
        for rel in sorted(set(current) | set(draft.snapshot)):
            if rel not in draft.snapshot:
                change.added.append(rel)
                parts[rel] = _text_diff(rel, None, current[rel])
            elif rel not in current:
                change.deleted.append(rel)
                original = originals / rel
                parts[rel] = _text_diff(rel, original if original.is_file() else None, None)
            elif _sha256(current[rel]) != draft.snapshot[rel]:
                change.modified.append(rel)
                original = originals / rel
                parts[rel] = _text_diff(rel, original if original.is_file() else None, current[rel])
        change.diff = "".join(parts.values())
        return change

    def _differs_or_new(self, draft_root: Path, rel: str) -> bool:
        target = self.root / rel
        return not target.is_file() or _sha256(target) != _sha256(draft_root / rel)

    async def drop(self, draft: Draft, files: list[str]) -> Draft:
        """Take single files back to how the workspace has them. Returns the draft to store."""
        change, root = await self.changes(draft), Path(draft.path)
        if unknown := set(files) - set(change.files):
            raise DraftBlockedError(f"Bản nháp không có thay đổi ở: {', '.join(sorted(unknown))}.")
        try:
            new = {*change.added, *change.ignored}
            for rel in sorted(_together(files, change), key=lambda f: f not in new):  # new files make room first
                if rel in new:
                    if (root / rel).is_dir() and not (root / rel).is_symlink():  # a repository of its own
                        await asyncio.to_thread(_remove_tree, root / rel)
                    else:
                        (root / rel).unlink(missing_ok=True)
                    for parent in list(Path(rel).parents)[:-1]:
                        if any((root / parent).iterdir()):
                            break
                        (root / parent).rmdir()
                elif draft.kind is DraftKind.GIT_WORKTREE:
                    await self._git(root, "checkout", draft.base_ref or "HEAD", "--", f":(literal){rel}")
                elif (self.root / rel).is_file():
                    (root / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(self.root / rel, root / rel)
                    draft.snapshot[rel] = _sha256(root / rel)
                else:
                    (root / rel).unlink(missing_ok=True)
                    draft.snapshot.pop(rel, None)
        except OSError as exc:
            raise _file_error(exc) from exc
        return draft

    def _in_draft(self, draft: Draft, rel: str) -> Path:
        root = Path(draft.path).resolve()
        path, parts = root / rel, Path(rel).parts
        if not rel or Path(rel).is_absolute() or ".." in parts or ".git" in (p.lower() for p in parts) or path.is_symlink() \
                or not path.parent.resolve().is_relative_to(root):
            raise DraftBlockedError(f"Tệp {rel} nằm ngoài bản nháp.")
        return path

    async def sides(self, draft: Draft, rel: str) -> tuple[bytes | None, bytes | None]:
        """One file as it was before the draft and as the draft has it. None where it does not exist."""
        path = self._in_draft(draft, rel)
        if draft.kind is DraftKind.GIT_WORKTREE:
            proc = await asyncio.create_subprocess_exec("git", "cat-file", "blob", f"{draft.base_ref or 'HEAD'}:{Path(rel).as_posix()}", cwd=path.parent if path.parent.is_dir() else draft.path,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out = (await proc.communicate())[0]
            before = out if proc.returncode == 0 else None
        else:
            source = self.root / rel
            before = source.read_bytes() if rel in draft.snapshot and source.is_file() else None
        try:
            return before, await asyncio.to_thread(path.read_bytes) if path.is_file() else None
        except OSError as exc:
            raise _file_error(exc) from exc

    async def write(self, draft: Draft, rel: str, data: bytes) -> None:
        """Replace one existing file of the draft with the user's own version."""
        path = self._in_draft(draft, rel)
        if not path.is_file():
            raise DraftBlockedError(f"Bản nháp không còn tệp {rel}.")
        try:
            await asyncio.to_thread(path.write_bytes, data)
        except OSError as exc:
            raise _file_error(exc) from exc

    async def restore(self, draft: Draft, files: dict[str, Path | None]) -> Draft:
        """Give the draft exactly these changes: contents by name, None for a deleted file. Returns the draft to store."""
        change, root = await self.changes(draft), Path(draft.path).resolve()
        if extra := [f for f in change.files if f not in files]:
            draft = await self.drop(draft, extra)

        def put() -> None:
            for name, source in files.items():
                target = root / name
                if not target.parent.resolve().is_relative_to(root):
                    raise DraftBlockedError(f"Tệp {name} nằm ngoài bản nháp.")
                if source is None:
                    if target.is_file():
                        target.unlink()
                    continue
                if target.is_dir() and not target.is_symlink():
                    _remove_tree(target)
                for parent in reversed(Path(name).parents[:-1]):
                    if (root / parent).is_file():
                        (root / parent).unlink()
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        try:
            await asyncio.to_thread(put)
        except OSError as exc:
            raise _file_error(exc) from exc
        return draft

    async def promote(self, draft: Draft, approval: Approval, message: str | None = None,
                      choices: dict[str, Literal["mine", "draft"]] | None = None,
                      only: list[str] | None = None) -> ChangeSet:
        """Apply an approved draft to the main workspace, then remove the draft.

        Files changed on both sides raise DraftConflictError and leave the workspace as it was. ``choices``
        settles them: "mine" keeps the workspace's version, "draft" takes the draft's. With ``only`` those files
        are applied and the draft goes on with the rest; the caller stores it again, as its base has moved.
        """
        if approval.reviewer_verdict != "APPROVE":
            raise DraftError("Draft can only be promoted after the reviewer verdict is APPROVE.")
        change = await self.changes(draft)
        if only is not None:
            if unknown := set(only) - set(change.files):
                raise DraftBlockedError(f"Bản nháp không có thay đổi ở: {', '.join(sorted(unknown))}.")
            everything, only = change, _together(only, change)
            partly = len(only) < len(change.files)
            change = ChangeSet(**{kind: [f for f in getattr(change, kind) if f in only]
                                  for kind in ("added", "modified", "deleted", "ignored")})
        else:
            partly, everything = False, change
        try:
            await asyncio.to_thread(self._stay_inside, change)
            if draft.kind is DraftKind.GIT_WORKTREE and not change.is_empty:
                await asyncio.to_thread(self._check_ignored, draft, change, choices or {})
                change.joined = await self._promote_git(draft, approval, message, choices or {}, change if partly else None, everything)
                await asyncio.to_thread(self._copy_ignored, draft, change, choices or {})
            elif not change.is_empty:
                await asyncio.to_thread(self._promote_snapshot, draft, change, choices or {})
            if partly:
                for rel in change.files if draft.kind is DraftKind.SNAPSHOT else change.ignored:
                    self._settle(draft, rel, (choices or {}).get(rel) == "mine")
                return change
        except OSError as exc:
            raise _file_error(exc) from exc
        try:
            await self.discard(draft)
        except DraftError:
            pass  # the work is applied; clear() removes the leftover folder before the next draft
        return change

    def _settle(self, draft: Draft, rel: str, mine: bool) -> None:
        """After applying one file: the draft goes on from what the workspace holds now."""
        ours, theirs = self.root / rel, Path(draft.path) / rel
        if mine:
            if ours.is_file():
                theirs.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ours, theirs)
            else:
                theirs.unlink(missing_ok=True)
        if draft.kind is DraftKind.SNAPSHOT:
            if ours.is_file():
                draft.snapshot[rel] = _sha256(ours)
            else:
                draft.snapshot.pop(rel, None)

    async def _promote_git(self, draft: Draft, approval: Approval, message: str | None, choices: dict[str, str],
                           part: ChangeSet | None, everything: ChangeSet) -> list[str]:
        """Returns the files where the user's uncommitted work was joined with the draft's."""
        path = Path(draft.path)
        title = message or f"{draft.agent_id}: {draft.task_id}"
        body = f"Reviewed-by: {approval.reviewer_role}\nApproved-by: {approval.approved_by}"
        identity = ["-c", f"user.name=AI Office ({draft.agent_id})", "-c", f"user.email={AGENT_EMAIL}",
                    "-c", "commit.gpgsign=false"]
        for state in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
            where = Path((await self._git(self.root, "rev-parse", "--git-path", state))[1].strip())
            if (where if where.is_absolute() else self.root / where).exists():
                raise DraftBlockedError("Dự án đang gộp nhánh (merge, rebase hoặc cherry-pick) dở. Hãy làm xong hoặc hủy việc đó rồi áp dụng lại.")
        if (await self._git(self.root, "ls-files", "--unmerged"))[1].strip():  # from a stash or a squash merge
            raise DraftBlockedError("Dự án còn tệp đang xung đột chưa xử lý xong. Hãy xử lý và commit rồi áp dụng lại.")
        _, head, _ = await self._git(self.root, "rev-parse", "HEAD")
        follows = (await self._git(self.root, "merge-base", "--is-ancestor", draft.base_ref or "HEAD", "HEAD", check=False))[0] == 0
        now = await self._branch()
        if not follows and now != draft.base_branch:
            raise DraftBlockedError(f"Bản nháp được tạo trên nhánh {draft.base_branch or 'khác'}, còn dự án đang ở nhánh {now or 'khác'}. "
                                    f"Hãy chuyển về nhánh {draft.base_branch or 'cũ'} rồi áp dụng lại.")
        if not follows and part is not None:  # moving the draft over needs all of it committed
            raise DraftBlockedError("Commit cuối của dự án đã được sửa lại sau khi AI làm, nên không áp dụng riêng từng tệp được. "
                                    "Hãy bỏ những tệp không cần rồi áp dụng tất cả.")
        unsaved = await self._join_unsaved(draft, part or everything, choices)
        # A promotion that hit a conflict earlier has already committed the draft. The project's hooks are for
        # the user's own commits, and may need packages that a draft does not have.
        # Starting over from the base keeps what was dropped or left out of the history as well.
        if part is None:
            await self._git(path, "reset", "-q", "--soft", draft.base_ref or "HEAD")
        else:  # leave the rest of the draft uncommitted
            await self._git(path, "reset", "-q", draft.base_ref or "HEAD")
            await self._add(path, [*part.added, *part.modified, *part.deleted])
        staged, _, _ = await self._git(path, "diff", "--cached", "--quiet", check=False)
        if staged:
            await self._git(path, *identity, "commit", "--no-verify", "-m", title, "-m", body)
        if part is not None:  # a file that .gitignore names by now stays part of the draft only while it is staged
            await self._add(path, [f for f in everything.added if f not in part.added])
        if (await self._git(path, "rev-parse", "HEAD"))[1].strip() == (draft.base_ref or "").strip():
            return []  # only ignored files
        done = (await self._git(path, "rev-parse", "HEAD"))[1].strip()
        if not follows:  # the last commit was amended or rebased: carry over the draft's own commits only
            code, _, err = await self._git(path, *identity, "rebase", "--onto", head.strip(), draft.base_ref or "", check=False)
            if code != 0:
                await self._git(path, "rebase", "--abort", check=False)
                raise DraftBlockedError("Lịch sử Git của dự án đã đổi ở đúng chỗ AI sửa, nên không áp dụng tự động được. "
                                        "Hãy bỏ bản nháp và nhờ AI làm lại trên bản mới.")
            draft.base_ref = head.strip()  # the caller stores it, so a retry starts from here
            done = (await self._git(path, "rev-parse", "HEAD"))[1].strip()
        if not unsaved:
            await self._merge(draft, identity, choices, done)
            return []
        # Git merges only into files without uncommitted work, so that work steps aside meanwhile and comes back joined
        with tempfile.TemporaryDirectory(prefix="ai-office-") as folder:
            place, aside = self._backup_place(), {rel: Path(folder) / str(n) for n, rel in enumerate(unsaved)}
            for rel, copy in aside.items():
                if (self.root / rel).is_file():
                    shutil.copy2(self.root / rel, copy)
                    if self.backup:
                        (place / rel).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(copy, place / rel)
            self._note_backup(place, [rel for rel, copy in aside.items() if copy.exists()])
            merged = False
            try:
                for rel, (_, _, in_head) in unsaved.items():
                    await self._git(self.root, "reset", "-q", "HEAD", "--", f":(literal){rel}")
                    if in_head:
                        await self._git(self.root, "checkout", "HEAD", "--", f":(literal){rel}")
                    else:
                        (self.root / rel).unlink(missing_ok=True)
                await self._merge(draft, identity, choices, done)
                merged = True
            finally:
                for rel, (data, staged, _) in unsaved.items():
                    target = self.root / rel
                    if merged and data is not None:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(data)
                    elif not merged and aside[rel].exists():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(aside[rel], target)
                    else:
                        target.unlink(missing_ok=True)
                    if staged:
                        await self._git(self.root, "add", "-A", "-f", "--", f":(literal){rel}", check=False)
        return list(unsaved)

    async def _join_unsaved(self, draft: Draft, change: ChangeSet, choices: dict[str, str]) -> dict[str, tuple[bytes | None, bool, bool]]:
        """For each file of the draft where the user has uncommitted work: what it holds after applying (None: deleted),
        whether that work was staged, and whether the last commit has the file. Changes nothing yet."""
        wanted = {*change.added, *change.modified, *change.deleted}
        _, out, _ = await self._git(self.root, "status", "--porcelain", "-z", "--no-renames", "-uall")
        found, clash = {}, []
        for entry in filter(None, out.split("\0")):
            code, rel = entry[:2], entry[3:]
            mine, theirs = self.root / rel, Path(draft.path) / rel
            if rel not in wanted or any(p.is_symlink() or p.is_dir() for p in (mine, theirs)) or (code[0] not in " ?" and code[1] != " "):
                continue  # only partly staged, or a link: Git says no below and the user settles it
            head, base = await self._blob("HEAD", rel), await self._blob(draft.base_ref or "HEAD", rel)
            now, new = (p.read_bytes() if p.is_file() else None for p in (mine, theirs))
            committed, fits = (new, True) if head == base else await self._join(head, base, new)
            data, clean = await self._join(now, head, committed) if fits else (None, False)
            if not clean:
                if rel not in choices:
                    clash.append(rel)
                data = now if choices.get(rel) == "mine" else committed if fits else new
            found[rel] = (data, code[0] not in " ?", head is not None)
        if clash:
            raise DraftConflictError("The user's uncommitted work and the draft change the same lines.", clash, True)
        return found

    async def _blob(self, ref: str, rel: str) -> bytes | None:
        """A committed file the way it would lie in the folder, with its line endings."""
        proc = await asyncio.create_subprocess_exec("git", "cat-file", "--filters", f"{ref}:{rel}", cwd=self.root,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        data = (await proc.communicate())[0]
        return None if proc.returncode else data

    async def _join(self, mine: bytes | None, base: bytes | None, theirs: bytes | None) -> tuple[bytes | None, bool]:
        """Both sides' changes to ``base`` in one file, and whether they fit together."""
        plain = [None if data is None else data if b"\0" in data else data.replace(b"\r\n", b"\n") for data in (mine, base, theirs)]
        if plain[0] == plain[2] or plain[2] == plain[1]:
            return mine, True
        if plain[0] == plain[1]:
            return theirs, True
        if None in plain or any(b"\0" in data for data in plain):
            return None, False
        with tempfile.TemporaryDirectory(prefix="ai-office-") as folder:
            names = [Path(folder) / name for name in ("mine", "base", "theirs")]
            for name, data in zip(names, plain):
                name.write_bytes(data)
            code, _, _ = await self._git(Path(folder), "merge-file", "-q", *map(str, names), check=False)
            data = names[0].read_bytes()
        return data.replace(b"\n", b"\r\n") if b"\r\n" in mine else data, code == 0

    async def _merge(self, draft: Draft, identity: list[str], choices: dict[str, str], done: str) -> None:
        code, out, err = await self._git(
            self.root, *identity, "-c", "merge.autostash=false", "merge", "--no-ff", "--no-edit", "--no-verify", draft.branch or "", check=False
        )
        if code == 0:
            draft.base_ref = done
            return
        _, listed, _ = await self._git(self.root, "diff", "--name-only", "--diff-filter=U", "-z", check=False)
        conflicted = [rel for rel in listed.split("\0") if rel]
        merging = (await self._git(self.root, "rev-parse", "--verify", "-q", "MERGE_HEAD", check=False))[0] == 0
        if not conflicted or not merging:  # refused before starting, usually because of uncommitted work in the same files
            if merging:
                await self._git(self.root, "merge", "--abort", check=False)
            blocking = [line.strip() for line in err.splitlines() if line.startswith("\t")]
            raise DraftConflictError(f"Merging {draft.branch} failed: {err.strip() or out.strip()}", blocking)
        if not all(rel in choices for rel in conflicted):
            await self._git(self.root, "merge", "--abort", check=False)
            raise DraftConflictError(f"Merging {draft.branch} failed: both sides changed the same lines", conflicted, True)
        try:
            for rel in conflicted:
                side = "--ours" if choices[rel] == "mine" else "--theirs"
                if (await self._git(self.root, "checkout", side, "--", f":(literal){rel}", check=False))[0] == 0:
                    await self._git(self.root, "add", "--", f":(literal){rel}")
                else:  # that side deleted the file
                    await self._git(self.root, "rm", "-q", "--force", "--", f":(literal){rel}")
            await self._git(self.root, *identity, "commit", "--no-edit", "--no-verify")
            draft.base_ref = done
        except DraftError:
            await self._git(self.root, "merge", "--abort", check=False)
            raise

    async def _add(self, path: Path, files: list[str]) -> None:
        for rel in files:
            await self._git(path, "add", "-A", "-f", "--", f":(literal){rel}")

    def _stay_inside(self, change: ChangeSet) -> None:
        """A linked folder in the workspace could lead a new file somewhere else."""
        for rel in change.files:
            if not (self.root / rel).parent.resolve().is_relative_to(self.root):
                raise DraftBlockedError(f"Tệp {rel} nằm trong một thư mục liên kết ra ngoài dự án nên không áp dụng được.")

    def _differs(self, draft: Draft, rel: str) -> bool:
        target = self.root / rel
        return target.exists() and (not target.is_file() or _sha256(target) != _sha256(Path(draft.path) / rel))

    def _check_ignored(self, draft: Draft, change: ChangeSet, choices: dict[str, str]) -> None:
        """Git never compares ignored files, so the user's own version is looked at here."""
        if folders := [rel for rel in change.ignored if (self.root / rel).is_dir()]:
            raise DraftBlockedError(f"Dự án đã có thư mục trùng tên với tệp AI tạo: {', '.join(folders)}.")
        if clash := [rel for rel in change.ignored if rel not in choices and self._differs(draft, rel)]:
            raise DraftConflictError("Ignored files exist in the main workspace.", clash, True)

    def _copy_ignored(self, draft: Draft, change: ChangeSet, choices: dict[str, str]) -> None:
        wanted = [rel for rel in change.ignored if not (self._differs(draft, rel) and choices.get(rel) == "mine")]
        place = self._backup_place()
        kept = [rel for rel in wanted if (self.root / rel).is_file()]
        for rel in kept if self.backup else ():
            (place / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.root / rel, place / rel)
        for rel in wanted:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(draft.path) / rel, self.root / rel)
        self._note_backup(place, kept)

    def _backup_place(self) -> Path:
        stamp = f"{time.strftime('%Y-%m-%dT%H-%M-%S')}-{uuid.uuid4().hex[:8]}"
        return (self.backup or self.root / SNAPSHOT_DIR / ".backup") / stamp / self.root.name

    def _note_backup(self, place: Path, kept: list[str]) -> None:
        """Lets the editor list and restore what was overwritten."""
        if self.backup and kept:
            (place.parent / "origin.json").write_text(
                json.dumps({"root": str(self.root), "at": time.time(), "paths": sorted(kept)}), encoding="utf-8")

    def _promote_snapshot(self, draft: Draft, change: ChangeSet, choices: dict[str, str]) -> None:
        """All or nothing: new contents are written beside the originals first, and a failure puts them back."""
        draft_root, conflicts, wanted = Path(draft.path), [], []
        for rel in change.files:
            original, source = self.root / rel, draft_root / rel
            now = _sha256(original) if original.is_file() else None
            if now == (_sha256(source) if source.is_file() else None):
                continue  # already as the draft wants it
            if now != draft.snapshot.get(rel) or (now is None and original.exists()):
                if choices.get(rel) == "mine":
                    continue
                if choices.get(rel) != "draft" or original.is_dir():
                    conflicts.append(rel)
                    continue
            wanted.append(rel)
        if conflicts:
            raise DraftConflictError("Files changed in the main workspace since the draft was created.", conflicts, True)
        mark, staged, kept, done = uuid.uuid4().hex[:8], {}, {}, []
        place = self._backup_place()
        try:
            for rel in wanted:
                target = self.root / rel
                if target.is_file():
                    kept[rel] = place / rel
                    kept[rel].parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, kept[rel])
                if (draft_root / rel).is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    staged[rel] = target.with_name(f".{target.name}.{mark}.tmp")
                    shutil.copy2(draft_root / rel, staged[rel])
            for rel in wanted:
                if rel in staged:
                    os.replace(staged[rel], self.root / rel)
                else:
                    (self.root / rel).unlink(missing_ok=True)
                done.append(rel)
            self._note_backup(place, list(kept))
        except OSError:
            for rel in done:
                if rel in kept:
                    shutil.copy2(kept[rel], self.root / rel)
                else:
                    (self.root / rel).unlink(missing_ok=True)
            raise
        finally:
            for temporary in staged.values():
                temporary.unlink(missing_ok=True)
            if self.backup is None:
                shutil.rmtree(place.parent, ignore_errors=True)

    async def clear(self, agent_id: str, task_id: str) -> None:
        """Remove whatever a draft left behind when the app was closed before anyone recorded it."""
        name = f"{_check_id('agent_id', agent_id)}-{_check_id('task_id', task_id)}"
        snapshot = self.root / SNAPSHOT_DIR / name
        if snapshot.exists():
            await self.discard(Draft(agent_id=agent_id, task_id=task_id, kind=DraftKind.SNAPSHOT, path=str(snapshot)))
        if await self.is_git_repo():
            await self.discard(Draft(agent_id=agent_id, task_id=task_id, kind=DraftKind.GIT_WORKTREE,
                                     path=str(self.root / WORKTREE_DIR / name), branch=f"agent/{agent_id}/{task_id}"))

    async def discard(self, draft: Draft) -> None:
        path = Path(draft.path)
        if draft.kind is DraftKind.GIT_WORKTREE:
            # Twice: a worktree whose creation was cut off is locked. Unknown to Git means it is only a folder.
            await self._git(self.root, "worktree", "remove", "--force", "--force", str(path), check=False)
            if path.exists():
                await asyncio.to_thread(_remove_tree, path)
            await self._git(self.root, "worktree", "prune", check=False)
            if draft.branch:
                await self._git(self.root, "branch", "-D", draft.branch, check=False)
        elif path.exists():
            await asyncio.to_thread(_remove_tree, path)
        if path.exists():
            raise DraftBlockedError(f"Chưa xóa được thư mục nháp vì chương trình khác đang dùng: {path}")
