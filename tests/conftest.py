import pytest


@pytest.fixture(autouse=True)
def _chat_db(tmp_path, monkeypatch):
    """Tests never touch the user's real chat database."""
    monkeypatch.setenv("AI_OFFICE_CHAT_DB", str(tmp_path / "chat" / "chat.db"))
