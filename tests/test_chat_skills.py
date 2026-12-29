import gzip
import io
import tarfile

import pytest

from backend.app.chat.skills import (PACKS, SkillCatalog, SkillError, parse_skill, read_archive, skill_list,
                                     repo_name)
from backend.app.chat.store import MAX_SKILLS, ChatStore, Skill, SkillLimitError
from tests.test_shared_chat import ask, chat, clis  # noqa: F401  (fixtures)

COMMIT = "a" * 40


def skill(name, **extra):
    return Skill(**{"id": f"o/r:skills/{name}", "repo": "o/r", "path": f"skills/{name}", "commit": COMMIT, "name": name,
                    "description": f"Use for {name}", "body": f"BODY-{name}"} | extra)


def archive(files, comment=COMMIT):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers={"comment": comment}) as tar:
        for path, text in files.items():
            info = tarfile.TarInfo("r-main/" + path)
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))
    raw.seek(0)
    return raw


def text(name, body="Do it", extra=""):
    return f"---\nname: {name}\ndescription: Use for {name}\n{extra}---\n{body}"


def test_archive_reads_only_usable_skills():
    found = read_archive(archive({
        "skills/copy/SKILL.md": text("copy"),
        ".cursor/skills/copy/SKILL.md": text("copy"),                      # same text for another agent
        "skills/run/SKILL.md": text("run", extra="disable-model-invocation: true\n"),
        "skills/run/scripts/run.py": "print(1)",
        "skills/bad/SKILL.md": "no frontmatter",
        "README.md": "x"}), "o/r")
    assert [(s.path, s.commit, s.auto, s.scripts) for s in found] == [
        ("skills/copy", COMMIT, True, False), ("skills/run", COMMIT, False, True)]
    with pytest.raises(SkillError):
        read_archive(io.BytesIO(b"not an archive"), "o/r")
    with pytest.raises(SkillError):
        read_archive(io.BytesIO(gzip.compress(b"")), "o/r")
    with pytest.raises(SkillError):
        read_archive(archive({"a/SKILL.md": text("a")}, comment="?"), "o/r")


def test_copies_for_other_programs_and_translations_are_left_out():
    found = read_archive(archive({
        "skills/copy/SKILL.md": text("copy"),
        ".kiro/skills/copy/SKILL.md": text("copy", "Another wording"),
        "docs/ja-JP/skills/copy/SKILL.md": text("copy", "Translated"),
        ".agents/skills/only/SKILL.md": text("only")}), "o/r")
    assert [s.path for s in found] == [".agents/skills/only", "skills/copy"]


def test_frontmatter_forms():
    assert parse_skill("---\nname: a\ndescription: >-\n  two\n  lines\n---\nx")[1] == "two lines"
    assert parse_skill("---\r\nname: a\r\ndescription: Use when: always\r\n---\r\nx")[1] == "Use when: always"
    for broken in ("---\nname: a\n---\nx", "---\nname: [a]\ndescription: b\n---\nx", "---\nname: a\ndescription: b\n---\n"):
        assert parse_skill(broken) is None


def test_repo_names():
    for value in ("anthropics/skills", "https://github.com/anthropics/skills.git", " github.com/anthropics/skills/tree/main/skills "):
        assert repo_name(value) == "anthropics/skills"
    for value in ("skills", "a/..", "a/b?x", "https://evil.example/a/b", "../../x"):
        with pytest.raises(SkillError):
            repo_name(value)


def test_install_uses_the_browsed_text():
    calls = []

    def fetch(repo, ref):
        calls.append((repo, ref))
        return [skill("one"), skill("two")]
    catalog = SkillCatalog(fetch)
    catalog.browse("o/r")
    assert [s.name for s in catalog.pick("o/r", COMMIT, ["skills/two"])] == ["two"] and len(calls) == 1
    with pytest.raises(SkillError):
        catalog.pick("o/r", COMMIT, ["skills/none"])
    with pytest.raises(SkillError):
        catalog.pick("o/r", "main", ["skills/one"])
    assert catalog.pick("o/r", "b" * 40, ["skills/one"]) and calls[-1] == ("o/r", "b" * 40)


def test_store_keeps_state_and_limits(tmp_path):
    store = ChatStore(tmp_path / "s.db")
    store.save_skills([skill("a")])
    store.enable_skill("o/r:skills/a", False)
    store.save_skills([skill("a", body="new")])
    assert [(s.body, s.enabled) for s in store.list_skills()] == [("new", False)]
    with pytest.raises(SkillLimitError):
        store.save_skills([skill(f"n{n}") for n in range(MAX_SKILLS)])
    assert len(store.list_skills()) == 1
    store.delete_skill("o/r:skills/a")
    assert store.list_skills() == []



async def test_an_assistant_opens_the_skill_that_fits(chat, clis, tmp_path):  # noqa: F811
    chat.store.save_skills([skill("a"), skill("b"), skill("c")])
    session = chat.store.create_session()
    await ask(chat, session, "Viết quảng cáo trà", "claude")
    listed = clis("claude")[0]["prompt"]
    assert "# GUIDES" in listed and "- b:" in listed and "BODY" not in listed and len(clis("claude")) == 1
    (tmp_path / "tool.txt").write_text('<tool name="skill_read">{"name": "B"}</tool>', encoding="utf-8")
    messages = await ask(chat, session, "TOOL viết quảng cáo trà", "claude")
    assert "BODY-b" in clis("claude")[-1]["prompt"] and "Kỹ năng đã dùng: b." in messages[-1].note


async def test_manual_choice_off_and_short_messages_skip_the_extra_run(chat, clis):  # noqa: F811
    chat.store.save_skills([skill("a", auto=False), skill("b"), skill("c")])
    chat.store.enable_skill("o/r:skills/c", False)
    session = chat.store.create_session()
    for choice, expected in (("o/r:skills/a", "BODY-a"), ("off", None), ("o/r:skills/c", None)):
        chat.send(session.id, "Viết quảng cáo trà", ["claude"], {}, choice)
        await chat.wait(session.id)
        prompt = clis("claude")[-1]["prompt"]
        assert (expected in prompt) if expected else ("BODY-" not in prompt)
    await ask(chat, session, "cảm ơn", "claude")
    assert len(clis("claude")) == 4


def test_packs_are_pinned():
    ids = [p.id for p in PACKS]
    assert len(ids) == len(set(ids)) and {"finance", "sales", "legal", "marketing", "people", "code", "stack", "ai", "supply", "founder"} <= set(ids)
    for (repo, commit), paths in (source for p in PACKS for source in p.skills):
        assert repo_name(repo) == repo and len(commit) == 40 and len(paths) == len(set(paths))
    assert sum(len(paths) for p in PACKS for _, paths in p.skills) <= MAX_SKILLS


def test_many_skills_are_listed_by_name_only():
    few, many = [skill(f"k{n}") for n in range(5)], [skill(f"k{n}") for n in range(60)]
    assert "- k1: " in skill_list(few) and "k59" in skill_list(many) and "- k1: " not in skill_list(many) and skill_list([]) == ""
