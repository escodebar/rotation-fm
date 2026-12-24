"""The Telegram bot: who it answers, its import questions and buttons.

Telegram itself and dj are outside the test: a stand-in bot records what
would be sent, and dj's answers are given.
"""

import json

import pytest

from oldaq.music import telegram_bot as bot_module
from oldaq.music.telegram_bot import (
    handle, handle_import_button, import_summary, question, question_buttons, read_allowed_users,
)

ME, STRANGER = 111, 999


class FakeBot:
    def __init__(self):
        self.sent, self.edits = [], []

    def send(self, chat_id, text, buttons=None):
        self.sent.append((chat_id, text))

    def edit(self, message, text=None, buttons=None):
        self.edits.append((text, buttons))

    def call(self, method, params=None, wait=None):
        return True


def suggestion(n):
    return {"id": f"5f8b0a2c-1d3e-4f5a-9b6c-7d8e9f0a1b{n:02}", "source": "MusicBrainz",
            "artist": "Metronomy", "album": "Love Letters", "year": 2014, "country": "GB",
            "media": "CD", "label": "Because", "tracks": 10, "match": 90 - n}


def entry(suggestions=2):
    return {"id": "a1b2c3d4", "path": "/home/incoming/Metronomy/Love Letters", "tracks": 10,
            "tagged_as": "Metronomy - Love Letters", "suggestions": [suggestion(n) for n in range(suggestions)]}


def message(sender, text):
    return {"message": {"from": {"id": sender}, "chat": {"id": sender}, "text": text}}


def button(sender, data):
    return {"callback_query": {"id": "q", "from": {"id": sender}, "data": data,
                               "message": {"chat": {"id": sender}, "message_id": 1}}}


def callback_data(buttons):
    return [b["callback_data"] for row in buttons for b in row]


# --- Who the bot answers ------------------------------------------------------


def test_strangers_only_learn_their_user_id(monkeypatch):
    monkeypatch.setattr(bot_module, "dj", lambda *args: pytest.fail("ran dj for a stranger"))
    bot = FakeBot()

    handle(bot, None, message(STRANGER, "/skip"), allowed={ME})

    assert bot.sent == [(STRANGER, "Sorry, I don't know you. Your user id is 999.")]


def test_buttons_pressed_by_strangers_do_nothing(monkeypatch):
    monkeypatch.setattr(bot_module, "dj", lambda *args: pytest.fail("ran dj for a stranger"))
    bot = FakeBot()

    handle(bot, None, button(STRANGER, "imp:a1b2c3d4:skip"), allowed={ME})

    assert bot.sent == [] and bot.edits == []


def test_allowed_users_come_from_the_variable_and_the_file(monkeypatch, tmp_path):
    (tmp_path / "users").write_text("222\n333,444\n")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "111, 222")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS_FILE", str(tmp_path / "users"))

    assert read_allowed_users() == {111, 222, 333, 444}


def test_no_allowed_users_means_nobody(monkeypatch):
    monkeypatch.delenv("TELEGRAM_ALLOWED_USERS", raising=False)
    monkeypatch.delenv("TELEGRAM_ALLOWED_USERS_FILE", raising=False)

    assert read_allowed_users() == set()


# --- Questions about albums it can't place --------------------------------------


def test_the_question_names_the_folder_and_its_tags():
    assert question(entry()) == (
        "I can't place this one: Love Letters\n"
        "(10 tracks, tagged as Metronomy - Love Letters)\n"
        "Which release is it?"
    )


def test_without_suggestions_it_says_so_and_offers_tags_or_skip():
    assert question(entry(0)).endswith("I found no matching release.")
    assert callback_data(question_buttons(entry(0))) == ["imp:a1b2c3d4:asis", "imp:a1b2c3d4:skip"]


def test_suggestions_come_five_at_a_time():
    first_page = callback_data(question_buttons(entry(7)))
    second_page = callback_data(question_buttons(entry(7), page=1))

    assert first_page == [f"imp:a1b2c3d4:s:{n}" for n in range(5)] + [
        "imp:a1b2c3d4:p:1", "imp:a1b2c3d4:asis", "imp:a1b2c3d4:skip"]
    assert second_page == ["imp:a1b2c3d4:s:5", "imp:a1b2c3d4:s:6",
                           "imp:a1b2c3d4:p:0", "imp:a1b2c3d4:asis", "imp:a1b2c3d4:skip"]


def test_a_suggestion_button_shows_the_release():
    (first,) = question_buttons(entry(1))[0]

    assert first["text"] == "Metronomy - Love Letters (2014, GB, CD, 10 tracks) 90%"


def test_button_data_fits_telegram_s_limit_of_64_bytes():
    assert all(len(data.encode()) <= 64 for data in callback_data(question_buttons(entry(12), page=2)))


def test_choosing_a_suggestion_imports_that_release(monkeypatch):
    calls = []
    monkeypatch.setattr(bot_module, "pending_albums", lambda: {"a1b2c3d4": entry(2)})
    monkeypatch.setattr(bot_module, "dj", lambda *args: calls.append(args) or "Imported Metronomy - Love Letters")
    bot = FakeBot()

    handle_import_button(bot, button(ME, "")["callback_query"], "imp:a1b2c3d4:s:1")

    assert calls == [("resolve", "a1b2c3d4", "--release", suggestion(1)["id"])]
    assert bot.edits[-1] == ("Imported Metronomy - Love Letters", None)


def test_a_question_already_answered_says_so(monkeypatch):
    monkeypatch.setattr(bot_module, "pending_albums", lambda: {})
    monkeypatch.setattr(bot_module, "dj", lambda *args: pytest.fail("ran dj for a decided album"))
    bot = FakeBot()

    handle_import_button(bot, button(ME, "")["callback_query"], "imp:a1b2c3d4:skip")

    assert bot.edits == [("Already decided.", None)]


# --- The import report ----------------------------------------------------------


def test_the_import_report_is_short():
    report = {"imported": ["Metronomy - Love Letters"], "pending": [entry()],
              "duplicates": ["/home/incoming/Metronomy/Summer 08"], "errors": ["disk full"]}

    assert import_summary("some log line\n" + json.dumps(report)) == (
        "Imported 1 album(s):\n"
        "  Metronomy - Love Letters\n"
        "1 I can't place; questions follow.\n"
        "Already in the library: Summer 08\n"
        "Problem: disk full"
    )


def test_nothing_new_is_one_line():
    report = {"imported": [], "pending": [], "duplicates": [], "errors": []}

    assert import_summary(json.dumps(report)) == "Imported 0 album(s)."


def test_an_error_from_dj_is_passed_on():
    assert import_summary("dj: MPD is not running") == "dj: MPD is not running"
