"""What surrounds the models: prompt order, search in documents, stand-ins, backups, quick decisions."""
import sqlite3
from datetime import date, timedelta

import pytest

from backend.app.chat import decide
from backend.app.chat.backup import back_up, copies, rescue
from backend.app.chat.cli import _usage, is_limit
from backend.app.chat.hub import RESULT_CHARS, _keep, _part, build_prompt
from backend.app.chat.store import ChatStore, Skill
from backend.app.tools import library
from backend.app.tools.library import Library, cut


def common(a: str, b: str) -> int:
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def test_a_new_message_only_changes_the_end_of_the_prompt(tmp_path):
    store = ChatStore(tmp_path / "c.db")
    session = store.create_session()
    for n in range(12):
        store.add_message(session.id, "user" if n % 2 == 0 else "gpt", f"Tin số {n} " + "nội dung " * 40)
    store.add_message(session.id, "user", "Câu hỏi một")
    first = build_prompt(store, session, "gpt", store.messages(session.id), fixed="# TOOLS\nx")
    store.add_message(session.id, "gpt", "Trả lời một")
    store.add_memory("Thích trả lời ngắn", "user")
    store.add_message(session.id, "user", "Câu hỏi hai")
    second = build_prompt(store, session, "gpt", store.messages(session.id), attached="Tệp mới", fixed="# TOOLS\nx")
    history_end = first.index("\n\n# MEMORY")
    assert common(first, second) >= history_end  # rules, tools and all earlier messages can come from the cache
    assert second.endswith("Câu hỏi hai")


def test_cached_tokens_are_read_from_each_cli():
    claude = '{"type":"result","usage":{"input_tokens":100,"cache_creation_input_tokens":200,"cache_read_input_tokens":700,"output_tokens":50}}'
    codex = '{"type":"turn.completed","usage":{"input_tokens":1000,"cached_input_tokens":800,"output_tokens":50}}'
    assert _usage(claude) == (1050, 1000, 700) and _usage(codex) == (1050, 1000, 800) and _usage("") == (0, 0, 0)


@pytest.mark.parametrize("text", ["You've hit your usage limit.", "Claude AI usage limit reached|1767000000", "429 Too Many Requests", "RESOURCE_EXHAUSTED", "Overloaded"])
def test_limits_are_recognised(text):
    assert is_limit(text)


def test_other_failures_are_not_limits():
    assert not is_limit("File not found") and not is_limit("Quá 300 giây chưa xong nên đã dừng.") and not is_limit("Not logged in")


def test_long_results_are_kept_aside():
    kept, text = [], "".join(chr(97 + i % 26) for i in range(RESULT_CHARS * 2 + 5))
    first = _keep(text, kept)
    assert kept == [text] and f'"start": {RESULT_CHARS}' in first and len(first) < RESULT_CHARS + 200
    assert _part(text, 1, RESULT_CHARS * 2) == text[-5:] and _keep("ngắn", kept) == "ngắn" and len(kept) == 1


# ------------------------------------------------------------------- documents
def test_search_finds_text_without_accents_and_by_file_name(tmp_path):
    docs = tmp_path / "docs"
    (docs / "2026").mkdir(parents=True)
    (docs / "2026" / "Báo cáo doanh thu quý 3.md").write_text("# Kết quả\nTăng 12% so với cùng kỳ.\n\n# Rủi ro\nThiếu hàng tháng 9.", encoding="utf-8")
    (docs / "hop-dong.txt").write_text("Bên B chịu phạt 8% khi giao hàng chậm.", encoding="utf-8")
    lib = Library(tmp_path / "library.db")
    assert "Báo cáo doanh thu quý 3.md › Kết quả" in lib.search([docs], "doanh thu quy 3 tang bao nhieu").split("###")[1]
    assert "phạt 8%" in lib.search([docs], "PHAT giao hang cham").split("###")[1]
    assert "Không thấy" in lib.search([docs], "vũ trụ")


def test_a_copy_is_not_read_twice_and_removed_text_is_forgotten(tmp_path, monkeypatch):
    docs, copy, reads = tmp_path / "a", tmp_path / "b", []
    docs.mkdir(), copy.mkdir()
    (docs / "x.md").write_text("Mật mã dự án là Hoa Sen", encoding="utf-8")
    (copy / "x.md").write_text("Mật mã dự án là Hoa Sen", encoding="utf-8")
    real = library.read
    monkeypatch.setattr(library, "read", lambda p: reads.append(p) or real(p))
    lib = Library(tmp_path / "library.db")
    assert "Hoa Sen" in lib.search([docs], "hoa sen") and "Hoa Sen" in lib.search([copy], "hoa sen") and len(reads) == 1
    (docs / "x.md").write_text("Đã đổi thành Hoa Mai", encoding="utf-8")
    assert "Hoa Mai" in lib.search([docs], "hoa mai") and "Không thấy" in lib.search([docs], "sen")
    (docs / "x.md").unlink(), (copy / "x.md").unlink()
    lib.prune()
    db = sqlite3.connect(lib.path)
    assert [db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("seen", "files", "pieces", "words")] == [0, 0, 0, 0]


def test_a_broken_document_is_named_and_does_not_stop_the_search(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "hong.pdf").write_bytes(b"%PDF-1.4 rubbish")
    (tmp_path / "d" / "tot.txt").write_text("doanh thu tốt", encoding="utf-8")
    found = Library(tmp_path / "library.db").search([tmp_path / "d"], "doanh thu")
    assert "tot.txt" in found and "Không đọc được: hong.pdf" in found


def test_cut_keeps_every_word():
    text = "# A\n" + "\n".join(f"dòng {n} " + "x" * 90 for n in range(60)) + "\n## B\n" + "y" * 4000
    pieces = list(cut(text))
    assert {h for h, _ in pieces} == {"A", "B"} and all(len(t) <= library.PIECE + 100 for _, t in pieces)
    assert sum(t.count("y") for _, t in pieces) == 4000 and all(f"dòng {n} " in "\n".join(t for _, t in pieces) for n in range(60))


# ------------------------------------------------------------------- backups
def test_backup_and_rescue(tmp_path):
    path = tmp_path / "chat.db"
    store = ChatStore(path)
    store.create_session("Quan trọng")
    today = date(2026, 12, 29)
    for n in range(9):
        assert back_up(path, today + timedelta(days=n))
    assert back_up(path, today + timedelta(days=8)) is None and len(copies(path)) == 7
    assert rescue(path) == ""  # a sound database is left alone
    path.write_bytes(b"not a database at all" * 500)
    assert "khôi phục" in rescue(path)
    assert ChatStore(path).list_sessions()[0].title == "Quan trọng" and list(tmp_path.glob("chat-damaged-*.db"))


# ------------------------------------------------------------------- Jev
def skill(n: int) -> Skill:
    return Skill(id=f"r/{n}", repo="r", path=str(n), commit="c", name=f"kỹ năng {n}", description="d", body="b", auto=True, scripts=False)


@pytest.mark.parametrize(("shares", "names"), [
    ({"s1": .9, "s2": .05, "none": .05}, ["kỹ năng 1"]), ({"s2": .5, "s1": .4, "none": .1}, ["kỹ năng 2", "kỹ năng 1"]),
    ({"none": .95, "s1": .05}, []), ({"none": .5, "s1": .5}, None), ({"s1": .5, "none": .4, "s2": .1}, None)])
async def test_jev_is_used_only_when_sure(monkeypatch, shares, names):
    async def ask(key, state, questions):
        assert set(questions["skill"]["criteria"]) == {"s1", "s2", "none"}
        return {"skill": {"type": "choice", "choice": "s1", "probabilities": shares}}
    monkeypatch.setattr(decide, "ask", ask)
    chosen = await decide.pick_skills("k", "Viết báo cáo", [], [skill(1), skill(2)])
    assert (None if chosen is None else [s.name for s in chosen]) == names
