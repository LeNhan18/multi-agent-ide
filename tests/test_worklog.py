from backend.app.chat import worklog
from backend.app.chat.store import ChatStore
from backend.app.chat.worklog import Work, WorkLog, merge, record, section, split_work


def test_tags_are_taken_out_and_broken_ones_do_no_harm():
    text, found = split_work('Xong.\n<work>{"next": "Gửi khách"}</work>\n`<work>{}</work>`\n<work>{hỏng</work>')
    assert text.startswith("Xong.") and "`<work>{}</work>`" in text and "hỏng" not in text and found == [{"next": "Gửi khách"}]


def test_merge_replaces_the_plan_and_adds_decisions():
    work = merge(Work(), {"goal": " Mở  quán ", "steps": ["Tìm chỗ", {"text": "Thuê", "status": "doing"}, {"status": "done"}, 7],
                          "constraints": ["Dưới 300 triệu"], "decisions": [{"what": "Chọn Hải Châu", "why": "đông khách"}], "next": "Gọi chủ nhà"})
    assert work.goal == "Mở quán" and [(s.text, s.status) for s in work.steps] == [("Tìm chỗ", "todo"), ("Thuê", "doing")]
    work = merge(work, {"steps": [{"text": "Tìm chỗ", "status": "done"}], "constraints": ["dưới 300 TRIỆU", "Không vay"],
                        "decisions": [{"what": "chọn hải châu", "why": "giá tốt"}, "sai dạng", {"why": "thiếu"}], "next": ""})
    assert [s.status for s in work.steps] == ["done"] and work.constraints == ["Dưới 300 triệu", "Không vay"]
    assert [d.why for d in work.decisions] == ["giá tốt"] and work.next == "" and work.goal == "Mở quán"
    for wrong in ({"goal": 5, "steps": "x", "constraints": {}, "decisions": 3, "next": None}, {"steps": [None]}):
        assert merge(work, wrong) == work


def test_the_log_has_limits():
    work = record(merge(Work(), {"constraints": [f"quy tắc {n}" for n in range(99)], "steps": [f"b{n}" for n in range(99)]}),
                  [f"{n}.docx" for n in range(99)], [{"tool": "calculate", "about": "1+1", "result": "x" * 9000}] * 50)
    Work.model_validate_json(work.model_dump_json())  # what is stored can always be read back
    assert len(section(work)) < 25_000 and work.artifacts[-1] == "98.docx" and len(work.results) == worklog.MAX_RESULTS


def test_going_back_takes_the_log_back(tmp_path):
    store = ChatStore(tmp_path / "c.db")
    log, session = WorkLog(store), store.create_session()
    log.set(session.id, 1, Work(goal="một"))
    log.set(session.id, 5, Work(goal="hai"))
    assert log.get(session.id).goal == "hai"
    log.forget_from(session.id, 5)
    assert log.get(session.id).goal == "một"
    store.delete_session(session.id)
    assert log.get(session.id).empty and section(Work()) == ""


def test_section_reads_well():
    text = section(Work(goal="Mở quán", constraints=["Không vay"], next="Gọi chủ nhà"))
    assert "Next action: Gọi chủ nhà" in text and "- Không vay" in text
