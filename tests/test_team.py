"""A team made for one request."""
import json
import os
import threading
import time
from pathlib import Path

import pytest

from backend.app.chat import team
from backend.app.chat.cli import CLIError, CLIReply, shell_activity
from backend.app.chat.team import Task, merge, read_tasks, waves
from tests.test_shared_chat import chat, clis, opened, project  # noqa: F401  (fixtures)

TASKS = {"tasks": [{"name": "Frontend", "goal": "Trang đăng nhập gọi POST /login", "files": ["web/"]},
                   {"name": "Backend", "goal": "Làm POST /login", "files": ["api/"]},
                   {"name": "Kiểm thử", "goal": "Viết test", "files": ["tests/"], "needs": ["Backend"]}]}


def test_plans_and_order():
    tasks = read_tasks("Đây:\n```json\n" + json.dumps(TASKS, ensure_ascii=False) + "\n```")
    assert [[t.name for t in w] for w in waves(tasks)] == [["Frontend", "Backend"], ["Kiểm thử"]]
    circle = [Task(name="a", goal="x", needs=["b"]), Task(name="b", goal="x", needs=["a"])]
    assert sum(len(w) for w in waves(circle)) == 2
    for broken in ("", "không chia", '{"tasks": [{"name": "a"}]}', '{"tasks": [{"name": "a", "goal": "x"}, {"name": "a", "goal": "y"}]}'):
        assert read_tasks(broken) == []


def test_parts_are_merged(tmp_path):
    lines = [f"dòng {n}\n" for n in range(20)]
    for name in ("base", "one", "two", "draft"):
        (tmp_path / name / "src").mkdir(parents=True)
        (tmp_path / name / "src" / "a.txt").write_text("".join(lines), encoding="utf-8", newline="")
        (tmp_path / name / "old.txt").write_text("x", encoding="utf-8")
    base, one, two, draft = (tmp_path / n for n in ("base", "one", "two", "draft"))
    (one / "src" / "a.txt").write_text("".join(["MỘT\n", *lines[1:]]), encoding="utf-8", newline="")
    (one / "new.py").write_text("a = 1\n", encoding="utf-8")
    (one / "old.txt").unlink()
    (two / "src" / "a.txt").write_text("".join([*lines[:-1], "HAI\n"]), encoding="utf-8", newline="")
    (two / "new.py").write_text("a = 2\n", encoding="utf-8")
    assert merge(base, one, draft) == (["new.py", "old.txt", "src/a.txt"], [])
    changed, clashes = merge(base, two, draft)
    text = (draft / "src" / "a.txt").read_text(encoding="utf-8")
    assert changed == ["src/a.txt"] and text.startswith("MỘT") and text.endswith("HAI\n") and not (draft / "old.txt").exists()
    assert len(clashes) == 1 and "+a = 2" in clashes[0] and (draft / "new.py").read_text(encoding="utf-8") == "a = 1\n"


def fake(chat, plan=TASKS, fail=()):
    """Stands in for the CLIs: the lead plans, each member writes its own file, and calls are recorded."""
    seen, lock, most = [], threading.Lock(), [0, 0]

    def run(provider, prompt, *args, cwd=None, access="none", **k):
        with lock:
            most[0] += 1
            most[1] = max(most)
        try:
            time.sleep(0.05)
            if "# YOU LEAD A TEAM" in prompt:
                seen.append(("lead", provider, access))
                return CLIReply(text=json.dumps(plan, ensure_ascii=False))
            if "# YOUR PART IN A TEAM" in prompt:
                name = prompt.split('specialist "')[1].split('"')[0]
                seen.append((name, provider, access))
                if (name, provider) in fail:
                    raise CLIError("hỏng")
                if cwd and access == "edit":
                    (Path(cwd) / f"{name}.txt").write_text(name, encoding="utf-8")
                return CLIReply(text=f"Xong {name}" + (" (thấy Backend)" if "Report of Backend" in prompt else ""))
            seen.append(("join" if "# YOU JOIN" in prompt else "direct", provider, prompt))
            return CLIReply(text="Cả đội xong.")
        finally:
            with lock:
                most[0] -= 1
    chat.runner.run = run
    return seen, most


@pytest.mark.parametrize("git", [True, False])
async def test_a_team_divides_works_together_and_joins(chat, clis, tmp_path, git):  # noqa: F811
    session = opened(chat, project(tmp_path, git=git), "edit")
    seen, most = fake(chat)
    chat.send(session.id, "Làm đăng nhập", ["claude", "gpt"], {}, team=True)
    await chat.wait(session.id)
    assert seen[0] == ("lead", "claude", "read") and {s[0] for s in seen[1:3]} == {"Frontend", "Backend"} and seen[3][0] == "Kiểm thử" and seen[4][0] == "join"
    assert dict((s[0], s[1]) for s in seen)["Frontend"] == "gpt" and most[1] >= 2
    assert "Xong Frontend" in seen[4][2] and "thấy Backend" in seen[4][2]
    view = await chat.workspaces.view(chat.store.get_session(session.id))
    assert view.files == ["Backend.txt", "Frontend.txt", "Kiểm thử.txt"]
    last = chat.store.messages(session.id)[-1]
    assert last.text == "Cả đội xong." and [m["name"] for m in last.trail["team"]] == ["Trưởng nhóm", "Frontend", "Backend", "Kiểm thử", "Ghép và kiểm tra"]
    assert all(m["state"] == "done" for m in last.trail["team"][:-1]) and chat.runs.latest(session.id).status == "done"


async def test_another_ai_takes_over_a_failed_part(chat, clis, tmp_path):  # noqa: F811
    session = opened(chat, project(tmp_path), "edit")
    seen, _ = fake(chat, fail={("Frontend", "gpt")} | {("Backend", p) for p in ("claude", "gpt")})
    chat.send(session.id, "Làm đăng nhập", ["claude", "gpt"], {}, team=True)
    await chat.wait(session.id)
    assert "Report: NOT DONE, it failed: hỏng" in seen[-1][2] and seen[-1][0] == "join"
    assert "Frontend.txt" in (await chat.workspaces.view(chat.store.get_session(session.id))).files


async def test_small_work_stays_with_one(chat, clis, tmp_path):  # noqa: F811
    session = opened(chat, project(tmp_path), "edit")
    seen, _ = fake(chat, plan={"tasks": TASKS["tasks"][:1]})
    chat.send(session.id, "Đổi chữ trên nút", ["claude"], {}, team=True)
    await chat.wait(session.id)
    assert [s[0] for s in seen] == ["lead", "direct"]
    seen, _ = fake(chat)
    chat.send(session.id, "chào", ["claude"], {}, divide=True)
    await chat.wait(session.id)
    assert [s[0] for s in seen] == ["direct"]
    chat.send(session.id, "Xây dựng và tích hợp đăng nhập từ đầu đến cuối", ["claude"], {}, divide=True)
    await chat.wait(session.id)
    assert seen[1][0] == "lead" and seen[-1][0] == "join"


async def test_a_team_without_a_project_writes_reports(chat, clis):  # noqa: F811
    session = chat.store.create_session()
    seen, _ = fake(chat)
    chat.send(session.id, "Lên chiến dịch ra mắt", ["gemini"], {}, team=True)
    await chat.wait(session.id)
    assert [s[0] for s in seen][-1] == "join" and chat.store.messages(session.id)[-1].text == "Cả đội xong."


def test_copies_leave_libraries_behind(tmp_path):
    for name in ("src", "node_modules", ".git"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x").write_text("x")
    copy = team.copy(tmp_path)
    assert [p.name for p in copy.iterdir()] == ["src"]


@pytest.mark.parametrize(("command", "label", "detail"), [
    (r'''"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe" -Command 'Get-Content -Raw server/main.py' ''', "Đọc tệp", "server/main.py"),
    ("bash -lc \"sed -n '1,200p' src/app.py\"", "Đọc tệp", "src/app.py"),
    ("""powershell.exe -NoProfile -Command "rg -n 'def split' server" """, "Tìm trong tệp", "def split"),
    ("bash -lc 'rg --files'", "Tìm tệp", ""), ("bash -lc 'python -m pytest -q'", "Chạy lệnh", "python -m pytest -q"), ("npm test", "Chạy lệnh", "npm test")])
def test_shell_commands_in_plain_words(command, label, detail):
    found = shell_activity(command)
    assert (found.label, found.detail) == (label, detail)


async def test_the_producer_of_a_squad_gets_branches(chat, clis, tmp_path):  # noqa: F811
    session = opened(chat, project(tmp_path), "edit")
    seen = []

    def run(provider, prompt, *args, cwd=None, access="none", **k):
        if "Output only this JSON, with every text" in prompt:
            seen.append("intake" + (" parts" if '"parts"' in prompt else ""))
            return CLIReply(text=json.dumps({"scope": "s", "criteria": ["c"], "specialist": "tìm", "producer": "làm", "reviewer": "soát",
                                             "parts": [{"name": "Frontend", "goal": "trang"}, {"name": "Backend", "goal": "tuyến"}]}))
        if "# YOUR PART IN A TEAM" in prompt:
            name = prompt.split('specialist "')[1].split('"')[0]
            seen.append((name, provider, "FINDINGS FROM THE SPECIALIST" in prompt))
            (Path(cwd) / f"{name}.txt").write_text(name, encoding="utf-8")
            return CLIReply(text=f"Xong {name}")
        if "End with exactly one line" in prompt:
            seen.append("review")
            return CLIReply(text="<verdict>reject</verdict>" if seen.count("review") == 1 else "<verdict>approve</verdict>")
        seen.append("produce" + (" joined" if "# YOUR BRANCHES HAVE WORKED" in prompt and "Xong Backend" in prompt else "")
                    if "Produce the complete deliverable" in prompt else "find")
        return CLIReply(text="Bản đăng nhập")
    chat.runner.run = run
    chat.send(session.id, "Làm đăng nhập", ["claude", "gpt"], {}, squad="engineering", divide=True)
    await chat.wait(session.id)
    assert seen[:2] == ["intake parts", "find"] and set(seen[2:4]) == {("Frontend", "claude", True), ("Backend", "gpt", True)}
    assert seen[4:] == ["produce joined", "review", "produce", "review"]  # a version that comes back is not divided again
    assert (await chat.workspaces.view(chat.store.get_session(session.id))).files == ["Backend.txt", "Frontend.txt"]
    done = chat.runs.latest(session.id)
    assert done.status == "done" and [k["name"] for k in done.kids] == ["Frontend", "Backend"]
    board = chat.team(done, chat.runs.events(done.id))
    assert [(m["name"], m.get("sub", False)) for m in board] == [("Quản lý yêu cầu", False), ("Phân tích kỹ thuật", False), ("Lập trình viên", False),
                                                                ("Frontend", True), ("Backend", True), ("Review mã", False), ("Tích hợp bản vá", False)]
    seen.clear()
    chat.send(session.id, "Làm tiếp", ["claude"], {}, squad="engineering")
    await chat.wait(session.id)
    assert "intake" in seen and not any(isinstance(s, tuple) for s in seen)


def test_one_part_is_no_branch():
    from backend.app.graphs.office import read_plan

    one = {"name": "Frontend", "goal": "x"}
    for parts, count in (([one], 0), ([one, one], 0), ("x", 0), ([one, {"name": "B"}], 0), ([{"name": n, "goal": "x"} for n in "abcd"], 3)):
        assert len(read_plan(json.dumps({"scope": "s", "parts": parts}), "r").parts) == count


@pytest.mark.skipif(os.name != "nt", reason="access lists are a Windows matter")
def test_a_members_copy_takes_the_rights_of_the_temp_folder(tmp_path):
    """A folder with a list of its own shuts out Codex, whose commands run with a restricted token."""
    import subprocess

    (tmp_path / "a.txt").write_text("a")
    folder = team.copy(tmp_path)
    rights = subprocess.run(["icacls", str(folder)], capture_output=True, text=True, errors="replace").stdout
    assert "OWNER RIGHTS" not in rights and (folder / "a.txt").exists()  # what tempfile.mkdtemp would have given it
