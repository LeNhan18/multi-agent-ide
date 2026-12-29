from datetime import datetime

import pytest

from backend.app.chat.schedules import Plan, Schedules, next_time
from backend.app.chat.store import ChatStore

MONDAY = datetime(2026, 12, 28, 9, 0)


def plan(**more) -> Plan:
    return Plan(**{"text": "Báo cáo tuần", "targets": ["claude"], "days": [0, 4], "time": "08:00", **more})


class Hub:
    def __init__(self) -> None:
        self.sent, self.working = [], False

    def busy(self, session_id: str) -> bool:
        return self.working

    def send(self, session_id, text, targets, models, squad="", web=False, backup=False, saving="save", auto=False):
        if text == "hỏng":
            raise RuntimeError("dự án không còn")
        self.sent.append((session_id, text, web))


def test_next_time_is_the_next_chosen_day():
    assert next_time(plan(), MONDAY) == datetime(2027, 1, 1, 8, 0)  # Monday 8:00 has passed, so Friday
    assert next_time(plan(time="10:30"), MONDAY) == datetime(2026, 12, 28, 10, 30)
    assert next_time(plan(days=[0]), MONDAY) == datetime(2027, 1, 4, 8, 0)
    for bad in ({"days": []}, {"days": [7]}, {"time": "24:00"}, {"targets": []}):
        with pytest.raises(ValueError):
            plan(**bad)


def test_due_work_is_sent_once_and_missed_days_are_not_repeated(tmp_path):
    store, hub = ChatStore(tmp_path / "s.db"), Hub()
    schedules, session = Schedules(store), store.create_session()
    schedules.add(session.id, plan(web=True), MONDAY)
    assert schedules.due(hub, datetime(2027, 1, 1, 7, 59)) == 0
    later = datetime(2027, 1, 20, 12, 0)  # the app was closed for almost three weeks
    hub.working = True
    assert schedules.due(hub, later) == 0
    hub.working = False
    assert schedules.due(hub, later) == 1 and schedules.due(hub, later) == 0
    assert hub.sent == [(session.id, "Báo cáo tuần", True)]
    assert schedules.list()[0].next_at == "2027-01-22T08:00:00"


def test_a_broken_or_paused_schedule_does_not_stop_the_others(tmp_path):
    store, hub = ChatStore(tmp_path / "s.db"), Hub()
    schedules, session = Schedules(store), store.create_session()
    for text in ("hỏng", "nghỉ", "chạy"):
        schedules.add(session.id, plan(text=text), MONDAY)
    paused = next(s for s in schedules.list() if s.plan.text == "nghỉ")
    assert schedules.enable(paused.id, False, MONDAY) and not schedules.enable(999, True)
    assert schedules.due(hub, datetime(2027, 1, 1, 8, 0)) == 1 and hub.sent[0][1] == "chạy"
    assert next(s for s in schedules.list() if s.plan.text == "hỏng").problem == "dự án không còn"
    store.delete_session(session.id)
    assert schedules.list() == []
