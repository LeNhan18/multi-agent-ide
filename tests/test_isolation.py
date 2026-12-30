import os
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.tools.files import FileToolkit
from backend.app.tools.isolation import (
    Approval,
    Draft,
    DraftBlockedError,
    DraftConflictError,
    DraftError,
    DraftKind,
    DraftManager,
)

APPROVED = Approval(reviewer_role="reviewer", reviewer_verdict="APPROVE", approved_by="le")


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "docs"
    root.mkdir()
    (root / "report.md").write_text("# Report\nRevenue: 10\n")
    (root / "old.md").write_text("obsolete\n")
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "Test")
    (root / "app.py").write_text("print('v1')\n")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "init")
    return root


async def test_snapshot_draft_isolates_and_promotes(folder):
    manager = DraftManager(folder)
    draft = await manager.create("writer", "t1")
    assert draft.kind is DraftKind.SNAPSHOT and Path(draft.path).is_relative_to(folder / ".agent-drafts")

    tk = FileToolkit(draft.path)
    assert (await tk.apply_search_replace_diff("report.md", "Revenue: 10", "Revenue: 12")).ok
    assert (await tk.write_file("summary.md", "ok\n")).ok
    (Path(draft.path) / "old.md").unlink()
    assert "Revenue: 10" in (folder / "report.md").read_text()

    change = await manager.changes(draft)
    assert (change.added, change.modified, change.deleted) == (["summary.md"], ["report.md"], ["old.md"])
    assert "+Revenue: 12" in change.diff

    await manager.promote(draft, APPROVED)
    assert "Revenue: 12" in (folder / "report.md").read_text()
    assert (folder / "summary.md").exists() and not (folder / "old.md").exists()
    assert not Path(draft.path).exists()


async def test_snapshot_conflict_blocks_promotion(folder):
    manager = DraftManager(folder)
    draft = await manager.create("writer", "t2")
    (Path(draft.path) / "report.md").write_text("draft edit\n")
    (folder / "report.md").write_text("human edit\n")
    with pytest.raises(DraftConflictError) as exc:
        await manager.promote(draft, APPROVED)
    assert exc.value.files == ["report.md"]
    assert (folder / "report.md").read_text() == "human edit\n"


async def test_rejected_or_unsigned_approval_cannot_promote(folder):
    manager = DraftManager(folder)
    draft = await manager.create("writer", "t3")
    (Path(draft.path) / "report.md").write_text("x\n")
    with pytest.raises(DraftError):
        await manager.promote(draft, Approval(reviewer_role="reviewer", reviewer_verdict="REJECT", approved_by="le"))
    with pytest.raises(ValidationError):
        Approval(reviewer_role="reviewer", reviewer_verdict="APPROVE", approved_by="  ")
    assert "Revenue: 10" in (folder / "report.md").read_text()


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "-rf", "x" * 65])
async def test_ids_validated(folder, bad):
    with pytest.raises(DraftError):
        await DraftManager(folder).create(bad, "t1")


async def test_snapshot_size_limit(folder):
    with pytest.raises(DraftError):
        await DraftManager(folder, max_snapshot_bytes=5).create("writer", "big")
    assert not (folder / ".agent-drafts" / "writer-big").exists()


async def test_git_worktree_draft_merges_after_approval(repo):
    manager = DraftManager(repo)
    draft = await manager.create("coder", "t1")
    assert draft.kind is DraftKind.GIT_WORKTREE and draft.branch == "agent/coder/t1"
    assert ".agent-worktrees" not in git(repo, "status", "--porcelain")

    tk = FileToolkit(draft.path)
    assert (await tk.apply_search_replace_diff("app.py", "v1", "v2")).ok
    assert (await tk.write_file("util.py", "X = 1\n")).ok
    assert (repo / "app.py").read_text() == "print('v1')\n"

    change = await manager.changes(draft)
    assert change.modified == ["app.py"] and change.added == ["util.py"]

    await manager.promote(draft, APPROVED, message="coder: bump version")
    assert (repo / "app.py").read_text() == "print('v2')\n"
    log = git(repo, "log", "--format=%s%n%b", "-3")
    assert "coder: bump version" in log and "Approved-by: le" in log
    assert not Path(draft.path).exists()
    assert "agent/coder/t1" not in git(repo, "branch", "--list")


async def test_git_conflict_aborts_merge(repo):
    manager = DraftManager(repo)
    draft = await manager.create("coder", "t2")
    (Path(draft.path) / "app.py").write_text("print('agent')\n")
    (repo / "app.py").write_text("print('human')\n")
    git(repo, "commit", "-qam", "human change")
    with pytest.raises(DraftConflictError) as exc:
        await manager.promote(draft, APPROVED)
    assert exc.value.files == ["app.py"]
    assert git(repo, "status", "--porcelain").strip() == ""
    assert (repo / "app.py").read_text() == "print('human')\n"
    await manager.discard(draft)


async def test_folder_inside_repo_uses_snapshot(repo):
    sub = repo / "sub"
    sub.mkdir()
    (sub / "a.txt").write_text("a\n")
    draft = await DraftManager(sub).create("writer", "t1")
    assert draft.kind is DraftKind.SNAPSHOT


async def drafted(root: Path, **files: str):
    manager = DraftManager(root, backup=root.parent / "trash")
    draft = await manager.create("chat", "t1")
    for name, text in files.items():
        (Path(draft.path) / name.replace("__", ".")).write_text(text)
    return manager, draft


async def test_apply_leaves_a_merge_in_progress_alone(repo):
    git(repo, "checkout", "-qb", "other")
    (repo / "app.py").write_text("other\n")
    git(repo, "commit", "-qam", "other")
    git(repo, "checkout", "-q", "main")
    (repo / "app.py").write_text("main\n")
    git(repo, "commit", "-qam", "main")
    manager, draft = await drafted(repo, new__txt="x\n")
    subprocess.run(["git", "merge", "other"], cwd=repo, capture_output=True)
    (repo / "app.py").write_text("resolved by hand\n")
    with pytest.raises(DraftBlockedError):
        await manager.promote(draft, APPROVED)
    assert (repo / ".git" / "MERGE_HEAD").exists() and (repo / "app.py").read_text() == "resolved by hand\n"


async def test_apply_never_carries_another_branch_along(repo):
    git(repo, "checkout", "-qb", "feature")
    (repo / "wip.py").write_text("wip\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "unfinished")
    manager, draft = await drafted(repo, new__txt="x\n")
    git(repo, "checkout", "-q", "main")
    with pytest.raises(DraftBlockedError, match="feature"):
        await manager.promote(draft, APPROVED)
    assert not (repo / "wip.py").exists()
    git(repo, "checkout", "-q", "feature")
    git(repo, "commit", "-q", "--amend", "-m", "unfinished, reworded")  # the draft's base is no longer in history
    await manager.promote(draft, APPROVED)
    assert (repo / "new.txt").exists() and "unfinished\n" not in git(repo, "log", "--format=%s")


async def test_a_broken_draft_never_reaches_the_users_repo(repo):
    manager, draft = await drafted(repo, new__txt="x\n")
    (Path(draft.path) / ".git").unlink()
    (repo / "mine.txt").write_text("not committed\n")
    for attempt in (manager.changes(draft), manager.promote(draft, APPROVED)):
        with pytest.raises(DraftBlockedError):
            await attempt
    assert "?? mine.txt" in git(repo, "status", "--porcelain")
    await manager.discard(draft)
    assert not Path(draft.path).exists()


@pytest.mark.parametrize("side, text", [("mine", "mine\n"), ("draft", "ai\n")])
@pytest.mark.parametrize("kind", ["repo", "folder"])
async def test_conflicts_are_settled_file_by_file(request, kind, side, text):
    root = request.getfixturevalue(kind)
    name = "app.py" if kind == "repo" else "report.md"
    manager, draft = await drafted(root, new__txt="x\n", **{name.replace(".", "__"): "ai\n"})
    (root / name).write_text("mine\n")
    if kind == "repo":
        git(root, "commit", "-qam", "mine")
    with pytest.raises(DraftConflictError) as exc:
        await manager.promote(draft, APPROVED)
    assert exc.value.files == [name] and exc.value.choosable
    assert (root / name).read_text() == "mine\n" and not (root / "new.txt").exists()
    await manager.promote(draft, APPROVED, choices={name: side})
    assert (root / name).read_text() == text and (root / "new.txt").exists()
    if kind == "repo":
        assert git(root, "status", "--porcelain").strip() == ""
    elif side == "draft":
        assert [p.read_text() for p in (root.parent / "trash").rglob(name)] == ["mine\n"]


async def test_conflict_with_a_deleted_file(repo):
    manager, draft = await drafted(repo, app__py="ai\n")
    git(repo, "rm", "-q", "app.py")
    git(repo, "commit", "-qm", "gone")
    await manager.promote(draft, APPROVED, choices={"app.py": "mine"})
    assert not (repo / "app.py").exists() and git(repo, "status", "--porcelain").strip() == ""


async def test_folder_apply_is_all_or_nothing(folder, monkeypatch):
    manager, draft = await drafted(folder, report__md="ai\n", a__md="ai\n", z__md="ai\n")
    (Path(draft.path) / "old.md").unlink()
    real = os.replace

    def locked(source, target):
        if Path(target).name == "z.md":
            raise PermissionError(13, "in use", str(target))
        return real(source, target)

    monkeypatch.setattr(os, "replace", locked)
    with pytest.raises(DraftBlockedError, match="z.md"):
        await manager.promote(draft, APPROVED)
    assert sorted(p.name for p in folder.iterdir() if p.is_file()) == ["old.md", "report.md"]
    assert "Revenue: 10" in (folder / "report.md").read_text()
    monkeypatch.undo()
    await manager.promote(draft, APPROVED)
    assert (folder / "report.md").read_text() == "ai\n" and not (folder / "old.md").exists()


async def test_ignored_files_are_reported_and_copied(repo):
    (repo / ".gitignore").write_text(".env\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "ignore")
    manager, draft = await drafted(repo, __env="A=1\n")
    change = await manager.changes(draft)
    assert change.ignored == [".env"] and "+A=1" in change.diff
    await manager.promote(draft, APPROVED)
    assert (repo / ".env").read_text() == "A=1\n" and git(repo, "status", "--porcelain").strip() == ""


async def test_project_hooks_do_not_block_apply(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    manager, draft = await drafted(repo, new__txt="x\n")
    await manager.promote(draft, APPROVED)
    assert (repo / "new.txt").exists()


async def test_leftover_branch_and_locked_worktree_are_cleared(repo):
    manager, draft = await drafted(repo)
    git(repo, "worktree", "lock", draft.path)
    await manager.clear("chat", "t1")
    git(repo, "branch", "agent/chat/t1")
    await manager.clear("chat", "t1")
    assert (await manager.create("chat", "t1")).branch == "agent/chat/t1"


async def test_drafts_stay_out_of_git_status(repo):
    sub = repo / "sub"
    sub.mkdir()
    (sub / "a.txt").write_text("a\n")
    await DraftManager(sub).create("chat", "t1")
    assert ".agent-drafts" not in git(repo, "status", "--porcelain", "-uall")


async def test_apply_waits_for_conflicts_from_a_stash_or_squash(repo):
    git(repo, "checkout", "-qb", "other")
    (repo / "app.py").write_text("other\n")
    git(repo, "commit", "-qam", "other")
    git(repo, "checkout", "-q", "main")
    (repo / "app.py").write_text("main\n")
    git(repo, "commit", "-qam", "main")
    manager, draft = await drafted(repo, app__py="ai\n")
    subprocess.run(["git", "merge", "--squash", "other"], cwd=repo, capture_output=True)
    (repo / "app.py").write_text("by hand\n")
    with pytest.raises(DraftBlockedError):
        await manager.promote(draft, APPROVED, choices={"app.py": "draft"})
    assert (repo / "app.py").read_text() == "by hand\n"


async def test_a_linked_folder_is_not_written_through(folder, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (folder / "link").symlink_to(outside)
    manager, draft = await drafted(folder)
    (Path(draft.path) / "link").mkdir()
    (Path(draft.path) / "link" / "new.txt").write_text("x")
    with pytest.raises(DraftBlockedError):
        await manager.promote(draft, APPROVED)
    assert not list(outside.iterdir())


@pytest.mark.parametrize("side, text", [("mine", "MINE=1\n"), ("draft", "AI=1\n")])
async def test_an_ignored_file_the_user_has_is_a_choice(repo, side, text):
    (repo / ".gitignore").write_text(".env\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "ignore")
    (repo / ".env").write_text("MINE=1\n")
    manager, draft = await drafted(repo, __env="AI=1\n", new__txt="x\n")
    with pytest.raises(DraftConflictError) as exc:
        await manager.promote(draft, APPROVED)
    assert exc.value.files == [".env"] and not (repo / "new.txt").exists()
    await manager.promote(draft, APPROVED, choices={".env": side})
    assert (repo / ".env").read_text() == text and (repo / "new.txt").exists()
    assert len(list((repo.parent / "trash").rglob(".env"))) == (side == "draft")


async def test_a_retry_after_another_amend_brings_nothing_back(repo):
    manager, draft = await drafted(repo, new__txt="ai\n")
    (repo / "z.txt").write_text("z\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "--amend", "-m", "with z")
    (repo / "new.txt").write_text("in the way\n")
    with pytest.raises(DraftConflictError):
        await manager.promote(draft, APPROVED)
    (repo / "new.txt").unlink()
    git(repo, "rm", "-q", "z.txt")
    git(repo, "commit", "-q", "--amend", "-m", "without z")
    await manager.promote(draft, APPROVED)
    assert (repo / "new.txt").read_text() == "ai\n" and not (repo / "z.txt").exists()
    assert "with z" not in git(repo, "log", "--format=%s")


async def test_odd_names_can_be_settled(repo):
    name = "a [b] ệ.txt" if os.name == "nt" else 'a "b" [c] ệ.txt'
    (repo / name).write_text("base\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "odd")
    manager, draft = await drafted(repo)
    (Path(draft.path) / name).write_text("ai\n")
    (repo / name).write_text("mine\n")
    git(repo, "commit", "-qam", "mine")
    assert (await manager.changes(draft)).modified == [name]
    await manager.promote(draft, APPROVED, choices={name: "draft"})
    assert (repo / name).read_text() == "ai\n"


async def test_ignored_and_git_conflicts_together(repo):
    (repo / ".gitignore").write_text(".env\ncfg\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "ignore")
    manager, draft = await drafted(repo, __env="AI=1\n", app__py="ai\n")
    (repo / ".env").write_text("MINE=1\n")
    (repo / "app.py").write_text("mine\n")
    git(repo, "commit", "-qam", "mine")
    choices, asked = {}, []
    for _ in range(2):
        with pytest.raises(DraftConflictError) as exc:
            await manager.promote(draft, APPROVED, choices=choices)
        asked += exc.value.files
        choices |= dict.fromkeys(exc.value.files, "draft")
    assert sorted(asked) == [".env", "app.py"]
    (repo / "cfg").mkdir()
    (Path(draft.path) / "cfg").write_text("x")
    with pytest.raises(DraftBlockedError, match="cfg"):
        await manager.promote(draft, APPROVED, choices=choices)
    (repo / "cfg").rmdir()
    await manager.promote(draft, APPROVED, choices=choices)
    assert (repo / ".env").read_text() == "AI=1\n" and (repo / "app.py").read_text() == "ai\n"


@pytest.mark.parametrize("kind", ["repo", "folder"])
async def test_files_are_applied_and_dropped_one_by_one(request, kind):
    root = request.getfixturevalue(kind)
    name = "app.py" if kind == "repo" else "report.md"
    before = (root / name).read_text()
    manager, draft = await drafted(root, a__txt="a\n", b__txt="b\n", c__txt="c\n", **{name.replace(".", "__"): "ai\n"})
    await manager.promote(draft, APPROVED, only=["a.txt"])
    assert (root / "a.txt").exists() and not (root / "b.txt").exists() and (root / name).read_text() == before
    draft = Draft.model_validate_json(draft.model_dump_json())
    assert (await manager.changes(draft)).files == sorted(["b.txt", "c.txt", name])
    draft = await manager.drop(draft, ["b.txt"])
    (root / name).write_text("mine\n")
    if kind == "repo":
        git(root, "commit", "-qam", "mine")
    await manager.promote(draft, APPROVED, only=["c.txt"])
    assert (root / "c.txt").exists() and not (root / "b.txt").exists() and (root / name).read_text() == "mine\n"
    with pytest.raises(DraftConflictError):
        await manager.promote(draft, APPROVED)
    await manager.promote(draft, APPROVED, choices={name: "draft"})
    assert (root / name).read_text() == "ai\n" and not Path(draft.path).exists()
    with pytest.raises(DraftBlockedError):
        manager, draft = await drafted(root, z__txt="z\n")
        await manager.promote(draft, APPROVED, only=["other.txt"])


async def test_dropping_restores_edits_and_deletions(repo):
    manager, draft = await drafted(repo, app__py="ai\n")
    (repo / "keep.txt").write_text("k\n")
    draft = await manager.drop(draft, ["app.py"])
    assert (await manager.changes(draft)).is_empty
    (Path(draft.path) / "app.py").unlink()
    draft = await manager.drop(draft, ["app.py"])
    assert (await manager.changes(draft)).is_empty


async def test_single_files_are_refused_after_an_amend(repo):
    manager, draft = await drafted(repo, a__txt="a\n", b__txt="b\n")
    git(repo, "commit", "-q", "--amend", "-m", "reworded")
    (repo / "app.py").write_text("mine, stashed\n")
    git(repo, "stash")
    with pytest.raises(DraftBlockedError):
        await manager.promote(draft, APPROVED, only=["a.txt"])
    assert (await manager.changes(draft)).files == ["a.txt", "b.txt"]
    await manager.promote(draft, APPROVED)
    assert (repo / "b.txt").exists() and "stash@{0}" in git(repo, "stash", "list")


async def test_keeping_mine_in_a_part_never_loses_the_users_file(folder):
    (folder / "s").mkdir()
    (folder / "s" / "x.txt").write_text("old\n")
    manager = DraftManager(folder)
    draft = await manager.create("a", "t")
    shutil.rmtree(Path(draft.path) / "s")
    (Path(draft.path) / "b.txt").write_text("b\n")
    (folder / "s" / "x.txt").write_text("mine\n")
    await manager.promote(draft, APPROVED, choices={"s/x.txt": "mine"}, only=["s/x.txt"])
    assert (await manager.changes(draft)).files == ["b.txt"]
    await manager.promote(draft, APPROVED)
    assert (folder / "s" / "x.txt").read_text() == "mine\n" and (folder / "b.txt").exists()


async def test_a_part_keeps_files_that_gitignore_names_later(repo):
    manager, draft = await drafted(repo, a__txt="a\n", run__log="log\n")
    await manager.changes(draft)  # staged before the rule exists
    (Path(draft.path) / ".gitignore").write_text("*.log\n")
    await manager.promote(draft, APPROVED, only=["a.txt"])
    assert (await manager.changes(draft)).files == [".gitignore", "run.log"]
    await manager.promote(draft, APPROVED, only=["run.log"])
    assert (repo / "run.log").exists()


async def test_a_file_that_became_a_folder_is_one_choice(repo):
    manager, draft = await drafted(repo, z__txt="z\n")
    place = Path(draft.path) / "app.py"
    place.unlink()
    place.mkdir()
    (place / "part.py").write_text("p\n")
    kept = await manager.drop(draft, ["app.py"])
    assert (await manager.changes(kept)).files == ["z.txt"] and place.is_file()
    place.unlink()
    place.mkdir()
    (place / "part.py").write_text("p\n")
    await manager.promote(draft, APPROVED, only=["app.py"])
    assert (repo / "app.py" / "part.py").exists() and not (repo / "z.txt").exists()


async def test_what_was_dropped_stays_out_of_the_history(repo):
    manager, draft = await drafted(repo, key__txt="secret\n", a__txt="a\n")
    git(Path(draft.path), "add", "-A")
    git(Path(draft.path), "commit", "-qm", "by the AI")
    draft = await manager.drop(draft, ["key.txt"])
    await manager.promote(draft, APPROVED)
    assert (repo / "a.txt").exists() and "key.txt" not in git(repo, "log", "--full-history", "-m", "--name-only", "--format=")


@pytest.mark.parametrize("kind", ["repo", "folder"])
async def test_the_diff_is_split_by_file(request, kind):
    root = request.getfixturevalue(kind)
    (root / "q.sql").write_text("-- keep\nselect 1")
    if kind == "repo":
        git(root, "add", "-A")
        git(root, "commit", "-qm", "sql")
    manager, draft = await drafted(root, b__txt="++ b/q.sql\nx\n")
    (Path(draft.path) / "q.sql").write_text("select 2")
    parts = {rel: text.replace("\r", "") for rel, text in (await manager.changes(draft)).parts.items()}
    assert "--- keep" in parts["q.sql"] and parts["q.sql"].count("No newline") == 2 and "+select 2\n" in parts["q.sql"]
    assert "+++ b/q.sql\n+x\n" in parts["b.txt"] and set(parts) == {"q.sql", "b.txt"}


LINES = "".join(f"line {n}\n" for n in range(1, 21))


@pytest.fixture
def busy(repo):
    """A project whose files get uncommitted work after the draft was made."""
    for name in ("long.txt", "crlf.txt", "gone.txt"):
        (repo / name).write_bytes((LINES.replace("\n", "\r\n") if name == "crlf.txt" else LINES).encode())
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "lines")
    return repo


@pytest.mark.parametrize("staged", [False, True])
async def test_the_draft_joins_uncommitted_work(busy, staged, tmp_path):
    manager = DraftManager(busy, backup=tmp_path / "trash")
    draft = await manager.create("chat", "t1")
    for name in ("long.txt", "crlf.txt"):
        for root, old, new in ((Path(draft.path), b"line 18", b"AI 18"), (busy, b"line 2", b"MINE 2")):
            (root / name).write_bytes((root / name).read_bytes().replace(old, new, 1))
    (Path(draft.path) / "new.txt").write_text("ai\n")
    (busy / "other.txt").write_text("not the draft's\n")
    if staged:
        git(busy, "add", "long.txt")
    before = (busy / "long.txt").read_bytes()
    change = await manager.promote(draft, APPROVED, "AI work")
    assert sorted(change.joined) == ["crlf.txt", "long.txt"] and (busy / "new.txt").exists()
    text, crlf = (busy / "long.txt").read_text(), (busy / "crlf.txt").read_bytes()
    assert "MINE 2\n" in text and "AI 18\n" in text and b"MINE 2\r\n" in crlf and b"AI 18\r\n" in crlf
    committed = git(busy, "show", "HEAD:long.txt")
    assert "AI 18" in committed and "MINE 2" not in committed  # the user's part stays uncommitted
    assert git(busy, "status", "--porcelain", "long.txt")[:2] == ("M " if staged else " M") and (busy / "other.txt").exists()
    assert [p.read_bytes() for p in (tmp_path / "trash").rglob("long.txt")] == [before]


@pytest.mark.parametrize("side, line", [("mine", "MINE"), ("draft", "AI")])
async def test_uncommitted_work_on_the_same_line_is_a_choice(busy, side, line):
    manager = DraftManager(busy)
    draft = await manager.create("chat", "t1")
    (Path(draft.path) / "long.txt").write_text(LINES.replace("line 5\n", "AI\n"))
    (busy / "long.txt").write_text(LINES.replace("line 5\n", "MINE\n"))
    head, status = git(busy, "rev-parse", "HEAD"), git(busy, "status", "--porcelain")
    with pytest.raises(DraftConflictError) as exc:
        await manager.promote(draft, APPROVED)
    assert exc.value.files == ["long.txt"] and exc.value.choosable
    assert git(busy, "rev-parse", "HEAD") == head and git(busy, "status", "--porcelain") == status
    await manager.promote(draft, APPROVED, choices={"long.txt": side})
    assert line + "\n" in (busy / "long.txt").read_text() and "AI\n" in git(busy, "show", "HEAD:long.txt")


async def test_new_and_deleted_files_meet_uncommitted_work(busy):
    manager = DraftManager(busy)
    draft = await manager.create("chat", "t1")
    (Path(draft.path) / "new.txt").write_text("ai\n")
    (Path(draft.path) / "gone.txt").write_text(LINES + "ai\n")
    (busy / "new.txt").write_text("mine\n")
    (busy / "gone.txt").unlink()
    with pytest.raises(DraftConflictError) as exc:
        await manager.promote(draft, APPROVED)
    assert sorted(exc.value.files) == ["gone.txt", "new.txt"]
    await manager.promote(draft, APPROVED, choices={"new.txt": "mine", "gone.txt": "mine"})
    assert (busy / "new.txt").read_text() == "mine\n" and not (busy / "gone.txt").exists()


async def test_uncommitted_work_returns_when_the_merge_stops(busy):
    """One file joins, another was committed on both sides: nothing may be applied and nothing lost."""
    manager = DraftManager(busy)
    draft = await manager.create("chat", "t1")
    (Path(draft.path) / "long.txt").write_text(LINES.replace("line 18", "AI 18"))
    (Path(draft.path) / "app.py").write_text("ai\n")
    (busy / "app.py").write_text("mine\n")
    git(busy, "commit", "-qam", "mine")
    mine = LINES.replace("line 2\n", "MINE 2\n")
    (busy / "long.txt").write_text(mine)
    with pytest.raises(DraftConflictError) as exc:
        await manager.promote(draft, APPROVED)
    assert exc.value.files == ["app.py"] and (busy / "long.txt").read_text() == mine and git(busy, "status", "--porcelain").split() == ["M", "long.txt"]
    await manager.promote(draft, APPROVED, choices={"app.py": "draft"})
    assert (busy / "app.py").read_text() == "ai\n" and "MINE 2" in (busy / "long.txt").read_text() and "AI 18" in (busy / "long.txt").read_text()


async def test_build_output_is_not_part_of_a_draft(repo):
    (repo / ".gitignore").write_text("obj/\n*.dll\n.env\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "ignore")
    manager = DraftManager(repo)
    draft = await manager.create("chat", "t1")
    root = Path(draft.path)
    (root / "api" / "obj" / "Release").mkdir(parents=True)
    (root / "api" / "obj" / "project.assets.json").write_text("{}")
    (root / "api" / "obj" / "Release" / "a.dll").write_bytes(b"MZ\0")
    (root / "b.dll").write_bytes(b"MZ\0")
    (root / ".env").write_text("A=1\n")
    assert (await manager.changes(draft)).files == [".env"]
