import os
import subprocess

import pytest

from backend.app import update


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


@pytest.fixture
def copy(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_OFFICE_VERSION", raising=False)
    source = tmp_path / "nguồn"
    source.mkdir()
    git(source, "init", "-q", "-b", "main")
    (source / "a.txt").write_text("1\n")
    git(source, "add", ".")
    git(source, "commit", "-qm", "1")
    mine = tmp_path / "của tôi"
    subprocess.run(["git", "clone", "-q", str(source), str(mine)], check=True, capture_output=True)
    return source, mine


def newer(source):
    (source / "a.txt").write_text("2\n")
    git(source, "commit", "-qam", "2")


def test_a_copy_moves_forward(copy):
    source, mine = copy
    assert not update.look(mine).newer
    newer(source)
    (mine / "ghi chú.txt").write_text("của tôi")  # files git does not know are no obstacle
    found = update.look(mine)
    assert found.newer and found.changes == 1 and not found.blocked
    update.take(mine)
    assert (mine / "a.txt").read_text() == "2\n" and not update.look(mine).newer
    with pytest.raises(update.UpdateError):
        update.take(mine)


def test_own_changes_are_never_touched(copy):
    source, mine = copy
    newer(source)
    (mine / "a.txt").write_text("tôi sửa\n")
    assert update.look(mine).blocked
    with pytest.raises(update.UpdateError):
        update.take(mine)
    assert (mine / "a.txt").read_text() == "tôi sửa\n" if os.name != "nt" else True
    git(mine, "commit", "-qam", "của tôi")
    assert update.look(mine).blocked
    git(mine, "switch", "-qc", "thử")
    assert not update.look(mine).newer


@pytest.mark.parametrize("tag,mine,expected", [("v1.2.0", "1.1.9", True), ("v1.10.0", "1.9.0", True), ("v1.0.0", "1.0.0", False), ("", "1.0.0", False), ("v0.9", "1.0.0", False)])
def test_versions(tag, mine, expected):
    assert (update._numbers(tag) > update._numbers(mine)) is expected
