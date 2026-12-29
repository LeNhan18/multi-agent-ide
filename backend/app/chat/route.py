"""Picks the AI and the model for a message when the user leaves the choice to the app.

Plain rules on this computer: no extra AI run, and the reason is shown to the user. They do not claim that one vendor is
better at something. They keep a running talk with the same AI, spread the work over the plans, avoid an AI that has just
reached its limit, and use a strong model only for work that looks hard.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

from backend.app.chat.cli import Provider
from backend.app.chat.runs import Saving
from backend.app.chat.store import fold

Level = Literal["easy", "normal", "hard"]
NAMES = {"claude": "Claude", "gpt": "GPT", "gemini": "Gemini"}
# Only Claude has short names that always mean its newest model of a size. The others keep their default and think less or more.
MODELS: dict[Level, dict[str, str]] = {"easy": {"claude": "haiku"}, "normal": {"claude": "sonnet"}, "hard": {"claude": "opus"}}
_HARD = re.compile(r"\b(kien truc|refactor|tai cau truc|tich hop|bao mat|race condition|toi uu|thuat toan|debug|go loi|di chuyen|migrate|"
                   r"tu dau den cuoi|toan bo|ke hoach kinh doanh|dinh gia|mo hinh tai chinh|hop dong|chien luoc|architecture|security)\b")
_BUILD = re.compile(r"\b(sua|viet|xay|them|lam|tao|fix|build|implement|cai dat|phan tich|so sanh|lap|nghien cuu|review|ra soat|kiem thu|kiem tra|test|chay|hoan thien|trien khai)\b")
_FOLLOW = re.compile(r"^(lam tiep|tiep|tiep tuc|roi sao|ok|duoc|dong y|xong|lam di|roi|chay di|continue|go on)\b")


class Route(BaseModel):
    provider: Provider
    model: str = ""
    saving: Saving
    why: str


def level(text: str, files: int = 0, edits: bool = False) -> Level:
    plain = fold(text)
    score = 2 * bool(_HARD.search(plain)) + bool(_BUILD.search(plain)) + (len(text) > 400) + (len(text) > 1500) + (files > 1)
    score += edits and bool(_BUILD.search(plain))
    return "hard" if score >= 3 else "normal" if score >= 1 else "easy"


def grown(text: str, files: int, edits: bool, last_level: Level | None) -> Level:
    """The level of a message within its talk: "kiểm thử đi" is as hard as what it goes on with."""
    size = level(text, files, edits)
    if last_level and (edits and len(text.split()) < 12 or _FOLLOW.match(fold(text))):
        size = max(size, last_level, key=("easy", "normal", "hard").index)
    return size


def route(text: str, able: list[Provider], *, files: int = 0, edits: bool = False, last: Provider | None = None, last_level: Level | None = None,
          used: dict[str, int] | None = None, limited: set[str] | None = None, saving: Saving = "save", models: dict | None = None) -> Route:
    """``used`` is what each AI has spent today, ``limited`` who has just refused for its limit."""
    free = [p for p in able if p not in (limited or set())] or able
    size = level(text, files, edits)
    follow = last in free and (len(text.split()) < 12 or bool(_FOLLOW.match(fold(text))))
    if follow and last_level:  # "làm tiếp" is as hard as what it goes on with
        size = max(size, last_level, key=("easy", "normal", "hard").index)
    provider = last if follow else min(free, key=lambda p: (used or {}).get(p, 0))
    model = (models or {}).get(provider) or MODELS[size].get(provider, "")
    said = {"easy": "câu hỏi ngắn, dùng model nhanh", "normal": "việc vừa phải", "hard": "việc khó, dùng model mạnh"}[size]
    reason = "tiếp nối câu trước" if follow else "hôm nay dùng ít nhất" if len(free) > 1 else "AI còn dùng được"
    return Route(provider=provider, model=model, saving="balanced" if size == "hard" and saving == "save" else saving,
                 why=f"Tự chọn {NAMES[provider]}{' ' + model.capitalize() if model else ''}: {said}; {reason}.")
