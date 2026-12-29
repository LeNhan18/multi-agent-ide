import pytest

from backend.app.chat.route import level, route

ALL = ["claude", "gpt", "gemini"]


@pytest.mark.parametrize(("text", "edits", "wanted"), [
    ("mấy giờ rồi", False, "easy"), ("Thủ đô của Úc là gì?", True, "easy"), ("Viết email xin nghỉ phép", False, "normal"),
    ("Sửa lỗi nút Lưu", True, "normal"), ("Tích hợp VAD, STT, LLM và tool calling cho robot", True, "normal"),
    ("Xây dựng và tích hợp VAD, STT, LLM và tool calling cho robot", True, "hard"),
    ("Phân tích hợp đồng này và so sánh với bản cũ", False, "hard")])
def test_level(text, edits, wanted):
    assert level(text, edits=edits) == wanted


def test_route_spreads_work_and_keeps_a_running_talk():
    r = route("Viết email xin nghỉ phép", ALL, used={"claude": 900, "gpt": 100, "gemini": 500})
    assert r.provider == "gpt" and r.saving == "save" and "dùng ít nhất" in r.why
    r = route("làm tiếp đi", ALL, last="claude", last_level="hard", used={"claude": 900})
    assert (r.provider, r.model, r.saving) == ("claude", "opus", "balanced") and "tiếp nối" in r.why
    assert route("chào", ALL, last="claude", limited={"claude"}, used={"gpt": 5}).provider == "gemini"
    assert route("chào", ["claude"], limited={"claude"}).provider == "claude"  # nobody else is there
    assert route("chào", ["claude"], models={"claude": "fable"}).model == "fable"  # the user's own choice of model stands
