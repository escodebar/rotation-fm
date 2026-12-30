"""The Telegram bot: who it answers, its import questions and buttons.

Telegram itself and dj are outside the test: a stand-in bot records what
would be sent, and dj's answers are given.
"""

import asyncio
import datetime
import json
import logging
import os
from types import SimpleNamespace

import pytest
from telegram.ext import ApplicationHandlerStop

from rotation_fm import telegram_bot as bot_module
from rotation_fm.telegram_bot import (
    Guests, guests_view, import_button, import_summary, only_for, question, question_buttons, read_allowed_users,
    shown, until_morning,
)

ME, FRIEND, STRANGER = 111, 222, 999


class Chat:
    """Stands in for the message or button press the bot answers: records
    what it replies and how it edits the message."""

    def __init__(self, sender, data=""):
        self.replies, self.edits, self.answers = [], [], []
        self.effective_user = SimpleNamespace(id=sender, username=f"user{sender}", first_name=f"User {sender}")
        self.data, self.text = data, ""
        self.message = self if not data else None
        self.callback_query = self if data else None

    async def reply_text(self, text, reply_markup=None):
        self.replies.append(text)

    async def answer(self, text=None):
        if text:
            self.answers.append(text)

    async def edit_message_text(self, text, reply_markup=None):
        self.edits.append(text)

    async def edit_message_reply_markup(self, reply_markup=None):
        self.edits.append(reply_markup)


def run(coroutine):
    return asyncio.run(coroutine)


async def never(*args):
    pytest.fail("ran a command")


def answers(*outputs):
    """dj stand-in that records its arguments and answers in turn."""
    calls, outputs = [], list(outputs)

    async def dj(*args, user=None):
        calls.append(args)
        return outputs.pop(0)

    return dj, calls


def pending(*entries):
    async def pending_albums():
        return {e["id"]: e for e in entries}

    return pending_albums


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


class Bot:
    """Stands in for the bot's own messages: records what it sends."""

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.sent.append((chat_id, text, reply_markup))
        return SimpleNamespace(message_id=len(self.sent))


def guests(tmp_path, now="2026-12-25T22:00:00+01:00"):
    clock = {"now": datetime.datetime.fromisoformat(now)}
    g = Guests(tmp_path / "state" / "guests.json", now=lambda: clock["now"])
    g.clock = clock
    return g


def guard(chat, guest_list, admins=frozenset({ME, FRIEND}), bot=None):
    context = SimpleNamespace(bot=bot or Bot())
    run(only_for(set(admins), guest_list)(chat, context))
    return context.bot


def test_strangers_are_told_their_id_and_the_admins_are_asked(tmp_path):
    chat, bot = Chat(STRANGER), Bot()

    with pytest.raises(ApplicationHandlerStop):  # no other handler runs
        guard(chat, guests(tmp_path), bot=bot)

    assert chat.replies == ["I don't know you yet, so I've asked to let you in. Your user id is 999."]
    assert [(to, text) for to, text, _ in bot.sent] == [
        (ME, "User 999 (@user999) would like to use the bot."),
        (FRIEND, "User 999 (@user999) would like to use the bot.")]
    assert callback_data(bot.sent[0][2].to_dict()["inline_keyboard"]) == [
        "admit:999:night", "admit:999:good", "admit:999:no"]


def test_admins_are_asked_once_per_stranger(tmp_path):
    guest_list, bot = guests(tmp_path), Bot()
    for _ in range(3):
        with pytest.raises(ApplicationHandlerStop):
            guard(Chat(STRANGER), guest_list, bot=bot)

    assert len(bot.sent) == 2  # one question per admin


def test_without_admins_strangers_only_learn_their_id(tmp_path):
    chat, bot = Chat(STRANGER), Bot()

    with pytest.raises(ApplicationHandlerStop):
        guard(chat, guests(tmp_path), admins=set(), bot=bot)

    assert chat.replies == ["Sorry, I don't know you. Your user id is 999."] and bot.sent == []


def test_buttons_pressed_by_strangers_do_nothing(tmp_path):
    chat, bot = Chat(STRANGER, data="imp:a1b2c3d4:skip"), Bot()

    with pytest.raises(ApplicationHandlerStop):
        guard(chat, guests(tmp_path), bot=bot)

    assert chat.replies == [] and chat.edits == [] and bot.sent == []


def test_admins_pass():
    chat = Chat(ME)

    run(only_for({ME}, None)(chat, None))

    assert chat.replies == []


def let_in(guest_list, how="good"):
    run(guest_list.ask(Bot(), SimpleNamespace(id=STRANGER, first_name="Ana", username=None), {ME}))
    return guest_list.decide(STRANGER, how)


@pytest.mark.parametrize("data", ["skip", "level:3", "library", "artists:0", "now:2", "playlists", "pplay:Top 10"])
def test_guests_may_use_the_player(tmp_path, data):
    guest_list = guests(tmp_path)
    let_in(guest_list)

    guard(Chat(STRANGER, data=data), guest_list)


@pytest.mark.parametrize("data", ["import", "tidy", "waiting", "ask:a1b2c3d4", "imp:a1b2c3d4:skip", "check:2",
                                  "admit:333:good", "guests:remove:333"])
def test_guests_may_not_press_the_admins_buttons(tmp_path, data):
    guest_list = guests(tmp_path)
    let_in(guest_list)
    chat = Chat(STRANGER, data=data)

    with pytest.raises(ApplicationHandlerStop):
        guard(chat, guest_list)

    assert chat.answers == ["Only admins can do that."]


@pytest.mark.parametrize("text", ["/guests", "/guests@rotation_fm_bot"])
def test_guests_may_not_use_the_admins_commands(tmp_path, text):
    guest_list = guests(tmp_path)
    let_in(guest_list)
    chat = Chat(STRANGER)
    chat.text = text

    with pytest.raises(ApplicationHandlerStop):
        guard(chat, guest_list)

    assert chat.replies == ["Only admins can do that."]


def test_tonight_lasts_until_six_in_the_morning():
    def at(text):
        return datetime.datetime.fromisoformat(text)

    assert until_morning(at("2026-12-25T22:00:00+01:00")) == at("2026-12-26T06:00:00+01:00")
    assert until_morning(at("2026-12-26T02:30:00+01:00")) == at("2026-12-26T06:00:00+01:00")


def test_a_guest_for_tonight_is_gone_in_the_morning(tmp_path):
    guest_list = guests(tmp_path)
    let_in(guest_list, "night")
    assert guest_list.let_in(STRANGER)

    guest_list.clock["now"] = datetime.datetime.fromisoformat("2026-12-26T06:00:00+01:00")

    assert not guest_list.let_in(STRANGER)
    assert guests_view(guest_list)[0] == "No guests."


def test_the_first_admin_to_answer_decides(tmp_path):
    guest_list = guests(tmp_path)

    assert let_in(guest_list, "good") is not None
    assert guest_list.decide(STRANGER, "no") is None  # the second admin is too late
    assert guest_list.let_in(STRANGER)


def test_someone_refused_is_not_asked_about_again(tmp_path):
    guest_list, bot = guests(tmp_path), Bot()
    let_in(guest_list, "no")

    told = run(guest_list.ask(bot, SimpleNamespace(id=STRANGER, first_name="Ana", username=None), {ME}))

    assert told == "Sorry, I don't know you. Your user id is 999." and bot.sent == []


def test_guests_survive_a_restart_in_a_private_file(tmp_path):
    guest_list = guests(tmp_path)
    let_in(guest_list, "good")

    path = tmp_path / "state" / "guests.json"
    assert path.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "state").stat().st_mode & 0o777 == 0o700
    assert guests(tmp_path).let_in(STRANGER)


def test_the_guest_list_offers_to_remove_guests_and_forget_refusals(tmp_path):
    guest_list = guests(tmp_path)
    let_in(guest_list, "night")
    guest_list.refused[333] = "Bob"

    text, buttons = guests_view(guest_list)

    assert text == "Guests:\nAna, until 06:00\nRefused: Bob"
    assert callback_data(buttons) == ["guests:remove:999", "guests:forget:333"]


def test_removing_a_guest(tmp_path):
    guest_list = guests(tmp_path)
    let_in(guest_list)

    guest_list.remove(STRANGER)

    assert not guest_list.let_in(STRANGER) and not guests(tmp_path).let_in(STRANGER)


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
    librarian, calls = answers("Imported Metronomy - Love Letters")
    monkeypatch.setattr(bot_module, "librarian", librarian)
    monkeypatch.setattr(bot_module, "pending_albums", pending(entry(2)))
    chat = Chat(ME, data="imp:a1b2c3d4:s:1")

    run(import_button(chat, None))

    assert calls == [("resolve", "a1b2c3d4", "--release", suggestion(1)["id"])]
    assert chat.edits[-1] == "Imported Metronomy - Love Letters"


def test_a_question_already_answered_says_so(monkeypatch):
    monkeypatch.setattr(bot_module, "librarian", never)
    monkeypatch.setattr(bot_module, "pending_albums", pending())
    chat = Chat(ME, data="imp:a1b2c3d4:skip")

    run(import_button(chat, None))

    assert chat.edits == ["Already decided."]


# --- The import report ----------------------------------------------------------


def test_the_import_report_is_short():
    report = {"imported": ["Metronomy - Love Letters"], "pending": [entry()],
              "duplicates": ["/home/incoming/Metronomy/Summer 08"], "errors": ["disk full"],
              "removed": [{"album": "OutKast - Speakerboxxx/The Love Below",
                           "problems": ["07 Roses.flac: doesn't play to the end", "1 of 39 tracks missing"]}]}

    assert import_summary("some log line\n" + json.dumps(report)) == (
        "Imported 1 album(s):\n"
        "  Metronomy - Love Letters\n"
        "1 I can't place; questions follow.\n"
        "Already in the library: Summer 08\n"
        "Removed OutKast - Speakerboxxx/The Love Below: 07 Roses.flac: doesn't play to the end; 1 of 39 tracks missing\n"
        "Problem: disk full"
    )


def test_nothing_new_is_one_line():
    report = {"imported": [], "pending": [], "duplicates": [], "errors": []}

    assert import_summary(json.dumps(report)) == "Imported 0 album(s)."


def test_an_error_from_the_librarian_is_passed_on():
    assert import_summary("librarian: no incoming folders") == "librarian: no incoming folders"


# --- The log --------------------------------------------------------------------


def record(name, level, text):
    return logging.LogRecord(name, level, __file__, 1, text, None, None)


def test_the_log_shows_that_telegram_is_unreachable():
    assert shown(record("telegram.ext", logging.DEBUG,
                        "Network Retry Loop (Polling Updates): Failed run number 3 of -1. Retrying."))


def test_the_log_never_shows_the_token():
    assert not shown(record("telegram.ext.ExtBot", logging.DEBUG,
                            "Set Bot API URL: https://api.telegram.org/bot123:secret"))


# --- The player -----------------------------------------------------------------

from rotation_fm.telegram_bot import artist_view, artists_view, player_text, playlist_card  # noqa: E402


def library(artists, albums_each=1):
    return [{"artist": f"Artist {a:02}", "album": f"Album {n}"}
            for a in range(artists) for n in range(albums_each)]


def labels(buttons):
    return [b["text"] for row in buttons for b in row]


def test_nothing_playing():
    assert player_text({"state": "stop", "album": None, "next": None}) == "⏹ Nothing is playing"


def test_paused_with_a_note():
    status = {"state": "pause", "album": {"artist": "Metronomy", "album": "Love Letters"}, "next": None}

    assert player_text(status, "Up next: Metronomy - Summer 08") == (
        "Up next: Metronomy - Summer 08\n\n⏸ Metronomy - Love Letters")


def test_artists_come_ten_at_a_time():
    _, first = artists_view(library(23), 0)
    _, last = artists_view(library(23), 2)

    orders = ["🔥 Most played", "🧊 Least played", "⏭ Most skipped"]
    assert labels(first) == orders + [f"Artist {a:02}" for a in range(10)] + ["Next ▶", "◀ Back"]
    assert labels(last) == orders + ["Artist 20", "Artist 21", "Artist 22", "◀ Previous", "◀ Back"]


def test_back_from_an_artist_returns_to_their_page():
    title, buttons = artist_view(library(23, albums_each=2), 12)

    assert title == "Artist 12"
    assert labels(buttons) == ["Album 0", "Album 1", "◀ Back"]
    assert buttons[-1][0]["callback_data"] == "artists:1"


def test_a_long_playlist_lists_its_first_ten_albums():
    text, buttons = playlist_card({"playlist": "Top 50", "albums": library(50)})

    assert text.splitlines()[0] == "Top 50: 50 album(s)"
    assert text.splitlines()[10:] == ["10. Artist 09 - Album 0", "... and 40 more"]
    assert labels(buttons) == ["▶ Play", "🔀 Shuffle", "◀ Back"]


def test_an_empty_playlist_cannot_be_played():
    text, buttons = playlist_card({"playlist": "Top 10", "albums": []})

    assert text == "Top 10: 0 album(s)"
    assert labels(buttons) == ["◀ Back"]


# --- The cover ------------------------------------------------------------------

import struct  # noqa: E402

from rotation_fm.telegram_bot import Players, on_the_record, vinyl  # noqa: E402

LOVE_LETTERS = {"artist": "Metronomy", "album": "Love Letters"}


def playing(*playlists):
    return {"state": "play", "album": LOVE_LETTERS, "next": None, "playlists": list(playlists)}


def test_nothing_playing_is_a_black_record_of_what_you_really_listen_to():
    assert on_the_record(None) == ("record", None, None, "what you really listen to", None)
    assert on_the_record({"state": "stop", "album": None, "next": None, "playlists": []}, "Keepers") == (
        "record", None, None, "what you really listen to", None)


def test_the_label_names_the_playlist_started_while_its_album_plays():
    assert on_the_record(playing("Keepers"), "keepers") == (
        "record", "Love Letters", "Metronomy", "Keepers", None)


def test_an_album_not_in_the_playlist_started_plays_on_its_own():
    assert on_the_record(playing("Keepers"), "Second Chance")[3] == "what you really listen to"
    assert on_the_record(playing("Keepers"))[3] == "what you really listen to"


def test_an_album_of_the_top_lists_gets_the_color_of_the_highest():
    assert on_the_record(playing("Keepers", "Top 250", "Top 50"))[4] == "Top 50"
    assert on_the_record(playing("Top 250"), "Top 250") == ("record", "Love Letters", "Metronomy", "Top 250", "Top 250")


def texts(svg):
    import re
    return re.findall(r">([^<>]+)</text(?:Path)?>", svg)


def test_the_record_s_label():
    svg = vinyl.svg("Love Letters", "Metronomy", "Keepers")

    assert texts(svg) == ["ROTATION FM", "KEEPERS", "Love", "Letters", "Metronomy"]
    assert 'fill="#111111"' in svg  # black: in no Top list


def test_a_top_10_record_is_gold():
    assert 'fill="#d4a017"' in vinyl.svg("Love Letters", "Metronomy", top="Top 10")


def test_a_long_title_gets_three_lines_at_most_cut_short():
    shown = texts(vinyl.svg("Hymns for the Exiled and the Unwilling Departed of the Long Grey Winter", "Metronomy"))

    title = shown[2:-1]
    assert len(title) == 3 and title[-1].endswith(" …")


def test_names_are_escaped_on_the_label():
    assert "Simon &amp; Garfunkel" in vinyl.svg("Bookends", "Simon & Garfunkel")


def test_the_record_is_a_png_telegram_can_show():
    image = vinyl.png("Love Letters", "Metronomy")

    assert image[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", image[16:24]) == (640, 640)


def test_without_a_cover_the_player_shows_the_record_and_asks_dj_once(monkeypatch):
    asked = []

    async def cover_image():
        asked.append(1)
        return None

    monkeypatch.setattr(bot_module, "cover_image", cover_image)
    monkeypatch.setattr(vinyl, "png", lambda *label: ("png",) + label)
    players = Players()
    players.status = playing("Top 10")
    players.started = "Top 10"

    shown, photo = run(players.picture())
    assert shown == ("record", "Love Letters", "Metronomy", "Top 10", "Top 10")
    assert photo == ("png", "Love Letters", "Metronomy", "Top 10", "Top 10")
    players.remember(shown, SimpleNamespace(photo=[SimpleNamespace(file_id="AgAD2")]))
    assert run(players.picture()) == (shown, "AgAD2")
    assert len(asked) == 1


def test_a_cover_is_uploaded_once(monkeypatch):
    asked = []

    async def cover_image():
        asked.append(1)
        return b"the cover"

    monkeypatch.setattr(bot_module, "cover_image", cover_image)
    players = Players()
    players.status = {"state": "play", "album": {"artist": "Metronomy", "album": "Love Letters"}, "next": None}

    assert run(players.picture()) == ("Metronomy - Love Letters", b"the cover")
    players.remember("Metronomy - Love Letters", SimpleNamespace(photo=[SimpleNamespace(file_id="AgAD1")]))
    assert run(players.picture()) == ("Metronomy - Love Letters", "AgAD1")
    assert len(asked) == 1


class Profile:
    """Stands in for Telegram: records the profile pictures set, or refuses."""

    def __init__(self, refuse=False):
        self.set, self.refuse = [], refuse

    async def set_my_profile_photo(self, photo):
        from telegram.error import BadRequest
        if self.refuse:
            raise BadRequest("Too many requests")
        self.set.append(photo.photo.input_file_content)


def test_the_profile_picture_is_the_record_of_the_playlist_started(monkeypatch):
    monkeypatch.setattr(vinyl, "jpg", lambda *label, **more: repr((label, more)).encode())
    players, bot = Players(), Profile()

    run(players.profile(bot, "Top 10"))
    run(players.profile(bot, "top-10"))  # the same playlist: no change
    run(players.profile(bot, "Keepers"))

    assert bot.set == [b"(('Top 10',), {'top': 'Top 10'})", b"(('Keepers',), {'top': None})"]


def test_a_refused_profile_picture_is_tried_again_with_the_next_playlist(monkeypatch, caplog):
    monkeypatch.setattr(vinyl, "jpg", lambda *label, **more: b"jpg")
    players = Players()

    run(players.profile(Profile(refuse=True), "Keepers"))
    assert "could not change the profile picture" in caplog.text
    bot = Profile()
    run(players.profile(bot, "Keepers"))
    assert bot.set == [b"jpg"]


def test_the_profile_picture_is_a_jpg():
    assert vinyl.jpg("Keepers")[:3] == b"\xff\xd8\xff"


from rotation_fm.telegram_bot import album_view, check_result  # noqa: E402


def test_guests_are_not_offered_to_check_an_album():
    albums = [{"artist": "Metronomy", "album": "Love Letters"}]

    assert callback_data(album_view(albums, 0, admin=False)[1]) == ["now:0", "next:0", "artist:0"]


# --- The albums in order of plays and skips ---------------------------------------

from rotation_fm.telegram_bot import numbers_text, order_view  # noqa: E402

NOW = datetime.datetime(2026, 12, 28, 12, 0, tzinfo=datetime.timezone.utc)


def numbers(artist, album, plays=0, skips=0, days_ago=None):
    last = (NOW - datetime.timedelta(days=days_ago)).isoformat() if days_ago is not None else None
    return {"artist": artist, "album": album, "musicbrainz_albumid": None, "plays": plays, "skips": skips,
            "first_played": last, "last_played": last, "last_skipped": None}


ALBUMS = [{"artist": "Metronomy", "album": "Love Letters"}, {"artist": "Metronomy", "album": "Summer 08"},
          {"artist": "Suede", "album": "Night Thoughts"}]


def test_an_order_lists_the_albums_with_their_numbers():
    listed = [numbers("Metronomy", "Love Letters", 12, 1, 3), numbers("Suede", "Night Thoughts", 9, 0, 5)]

    title, rows = order_view(ALBUMS, listed, "plays", 0)

    assert title == "🔥 Most played"
    assert rows == [[{"text": "Metronomy - Love Letters · 12▶ 1⏭", "callback_data": "album:0:plays:0"}],
                    [{"text": "Suede - Night Thoughts · 9▶", "callback_data": "album:2:plays:0"}],
                    [{"text": "◀ Back", "callback_data": "artists:0"}]]


def test_an_order_comes_ten_at_a_time():
    albums = library(23)
    listed = [numbers(a["artist"], a["album"], 23 - n) for n, a in enumerate(albums)]

    _, rows = order_view(albums, listed, "least", 1)

    assert labels(rows)[0] == "Artist 10 - Album 0 · 13▶"
    assert callback_data(rows)[-3:] == ["order:least:0", "order:least:2", "artists:0"]


def test_albums_skipped_but_never_played_show_only_their_skips():
    _, rows = order_view(ALBUMS, [numbers("Metronomy", "Summer 08", 0, 2)], "skips", 0)

    assert labels(rows)[0] == "Metronomy - Summer 08 · 2⏭"


def test_an_empty_order_says_so():
    assert order_view(ALBUMS, [], "plays", 0)[0] == "🔥 Most played: nothing played yet."
    assert order_view(ALBUMS, [], "skips", 0)[0] == "⏭ Most skipped: nothing skipped yet."


def test_an_album_from_an_order_says_its_numbers_and_leads_back_there():
    text, rows = album_view(ALBUMS, 0, numbers=numbers("Metronomy", "Love Letters", 12, 1, 3), came_from="plays:0",
                            now=NOW)

    assert text == "Metronomy - Love Letters\nPlayed 12 times, skipped once; last played 3 days ago."
    assert rows[-1][-1] == {"text": "◀ Back", "callback_data": "order:plays:0"}


@pytest.mark.parametrize("plays, skips, days_ago, said", [
    (0, 0, None, "Not played yet."),
    (1, 0, 0, "Played once; last played today."),
    (2, 0, 1, "Played twice; last played yesterday."),
    (3, 2, 10, "Played 3 times, skipped twice; last played 10 days ago."),
    (0, 3, None, "Skipped 3 times; not played yet."),
])
def test_an_albums_numbers_in_words(plays, skips, days_ago, said):
    assert numbers_text(numbers("A", "B", plays, skips, days_ago) if plays or skips else None, NOW) == said


def test_a_play_almost_ten_days_ago_is_ten_days_ago():
    played = numbers("A", "B", 1, 0)
    played["last_played"] = (NOW - datetime.timedelta(days=10) + datetime.timedelta(hours=3)).isoformat()

    assert numbers_text(played, NOW) == "Played once; last played 10 days ago."


def test_an_album_card_offers_to_check_it():
    _, buttons = album_view(library(3), 1)

    assert labels(buttons) == ["▶ Play now", "⏭ Play next", "🩺 Check", "◀ Back"]


def test_checking_a_sound_album_says_so():
    album = {"artist": "Metronomy", "album": "Love Letters"}

    assert check_result(album, json.dumps({"checked": 1, "removed": []})) == (
        "Metronomy - Love Letters: every track plays to the end.")


def test_checking_a_broken_album_says_it_was_removed_and_why():
    album = {"artist": "Metronomy", "album": "Love Letters"}
    report = {"checked": 1, "removed": [{"album": "Metronomy - Love Letters",
                                         "problems": ["02 Track 2.flac: doesn't play to the end"]}]}

    assert check_result(album, json.dumps(report)) == (
        "Removed Metronomy - Love Letters: 02 Track 2.flac: doesn't play to the end")


from rotation_fm.telegram_bot import player_buttons, volume_levels  # noqa: E402


def mpd_sets_db(percent, range_db):
    """What MPD's ALSA mixer does with a percent (VolumeMapping.cxx), on a
    control from -range_db to 0 dB in 6 dB steps: the dB value, rounded up."""
    import math
    if percent >= 100:
        return 0
    min_norm = 10 ** (-range_db / 60)
    db = 60 * math.log10(percent / 100 * (1 - min_norm) + min_norm)
    return -6 * math.floor(-db / 6 + 1e-9)


def bar(status, levels=None):
    return "".join(b["text"] for b in player_buttons(status, levels)[1])


def test_without_a_range_the_levels_spread_over_mpd_s_volume():
    assert volume_levels() == [0, 14, 29, 43, 57, 71, 86, 100]


def test_mpd_s_mapping_matches_what_the_amp_did():
    # amixer on the maintainer's amp after dj volume 50, 30, 20 and 10.
    assert [mpd_sets_db(p, 42) for p in (50, 30, 20, 10)] == [-12, -18, -24, -30]


def test_with_the_amp_s_range_each_level_is_one_of_its_steps():
    # The amp in the maintainer's setup: 0 to -42 dB in 6 dB steps (amixer).
    levels = volume_levels(42)

    assert levels == [0, 6, 14, 24, 37, 53, 74, 100]
    assert [mpd_sets_db(p, 42) for p in levels] == [-42, -36, -30, -24, -18, -12, -6, 0]


def test_a_narrow_range_is_spaced_linearly_like_mpd_does():
    assert volume_levels(21) == [0, 14, 28, 42, 57, 71, 85, 100]


def test_the_bar_is_green_up_to_the_volume():
    status = {"state": "play", "album": None, "next": None, "volume": 53}

    assert bar(status, volume_levels(42)) == "🟩🟩🟩🟩🟩🟩⬜⬜"


def test_a_volume_between_levels_shows_the_closest():
    status = {"state": "play", "album": None, "next": None, "volume": 40}

    assert bar(status) == "🟩🟩🟩🟩⬜⬜⬜⬜"  # 43 is the closest


def test_without_a_mixer_the_player_has_no_volume_bar():
    status = {"state": "play", "album": None, "next": None, "volume": None}

    assert labels(player_buttons(status)) == ["⏭ Skip", "⭐", "📚 Library"]


# --- Telling dj who's acting ----------------------------------------------------

from rotation_fm.telegram_bot import acting, command  # noqa: E402


def test_dj_is_told_who_is_acting_through_telegram():
    user = SimpleNamespace(id=222, first_name="Ana", username="ana")

    env = acting(user)

    assert (env["DJ_WHO"], env["DJ_WHO_NAME"], env["DJ_VIA"]) == ("telegram:222", "Ana (@ana)", "telegram")
    assert (env["LIBRARIAN_WHO"], env["LIBRARIAN_VIA"]) == ("telegram:222", "telegram")
    assert env["PATH"]  # and everything else dj needs


def test_the_phone_isnt_shown_that_an_event_could_not_be_recorded(tmp_path):
    script = tmp_path / "dj"
    script.write_text("#!/bin/sh\necho 'dj: warning: could not record what happened (disk full)' >&2\n"
                      "echo 'Playing Metronomy - Love Letters'\n")
    script.chmod(0o755)

    assert run(command(str(script))) == "Playing Metronomy - Love Letters"


# --- What the bot records -----------------------------------------------------

from rotation_fm.events import Events, read  # noqa: E402
from rotation_fm.telegram_bot import act, admit_button, highlight  # noqa: E402


def recording(tmp_path, guest_list=None):
    """A context whose events go to the tests' NATS."""
    events = Events("telegram-bot", environ={**os.environ, "TELEGRAM_STATE": str(tmp_path / "bot")},
                    prefix="TELEGRAM")
    context = SimpleNamespace(bot=Bot(), bot_data={"events": events, "admins": {ME, FRIEND},
                                                    "guests": guest_list or guests(tmp_path)})
    return context, lambda: read(app="telegram-bot")


def test_what_someone_pressed_is_recorded_whatever_dj_makes_of_it(tmp_path, monkeypatch):
    context, events = recording(tmp_path)

    async def command(program, *args, env=None):
        assert env["DJ_WHO"] == f"telegram:{ME}"  # dj records what it did, for whom
        return "dj: nothing is playing"

    monkeypatch.setattr(bot_module, "command", command)
    assert run(act(Chat(ME), context, "skip", "skip")) == "dj: nothing is playing"

    [event] = events()
    assert (event["kind"], event["result"], event["who"], event["via"]) == ("pressed", "done", f"telegram:{ME}",
                                                                             "telegram")
    assert event["details"] == {"role": "admin", "action": "skip", "asked": ["skip"]}


def test_a_highlight_is_the_track_playing(tmp_path, monkeypatch):
    context, events = recording(tmp_path)
    status = {"state": "play", "album": {"artist": "Suede", "album": "Night Thoughts"}, "next": None,
              "volume": 100, "track": {"title": "Outsiders", "number": 3, "file": "Suede/Night Thoughts/03.flac",
                                       "musicbrainz_trackid": None}}
    monkeypatch.setattr(bot_module, "dj", answers(json.dumps(status))[0])

    note = run(highlight(context, Chat(FRIEND).effective_user))

    assert note == "⭐ Night Thoughts: 3. Outsiders"
    [event] = events()
    assert (event["kind"], event["who"]) == ("highlighted", f"telegram:{FRIEND}")
    assert event["details"]["track"]["title"] == "Outsiders"
    assert event["details"]["album"] == {"artist": "Suede", "album": "Night Thoughts"}


def test_a_highlight_when_nothing_plays(tmp_path, monkeypatch):
    context, events = recording(tmp_path)
    stopped = {"state": "stop", "album": None, "next": None, "volume": 100, "track": None}
    monkeypatch.setattr(bot_module, "dj", answers(json.dumps(stopped))[0])

    assert run(highlight(context, Chat(ME).effective_user)) == "Nothing is playing."
    assert events()[0]["result"] == "nothing is playing"


def test_a_guest_trying_what_only_admins_may_is_recorded(tmp_path):
    guest_list = guests(tmp_path)
    let_in(guest_list)
    context, events = recording(tmp_path, guest_list)
    chat = Chat(STRANGER, data="import")

    with pytest.raises(ApplicationHandlerStop):
        run(only_for({ME, FRIEND}, guest_list)(chat, context))

    [event] = events()
    assert (event["kind"], event["details"]) == ("not allowed", {"role": "guest", "asked": "import"})


def test_someone_asking_to_join_is_recorded_once(tmp_path):
    guest_list = guests(tmp_path)
    context, events = recording(tmp_path, guest_list)
    for _ in range(2):
        with pytest.raises(ApplicationHandlerStop):
            run(only_for({ME, FRIEND}, guest_list)(Chat(STRANGER), context))

    assert [(e["kind"], e["details"]["role"]) for e in events()] == [("asked to join", "stranger")]


def test_letting_someone_in_records_who_and_until_when(tmp_path):
    guest_list = guests(tmp_path)
    context, events = recording(tmp_path, guest_list)
    run(guest_list.ask(Bot(), SimpleNamespace(id=STRANGER, first_name="Ana", username=None), {ME}))
    press = Chat(ME, data=f"admit:{STRANGER}:night")
    press.from_user = press.effective_user

    async def edit_message_text(*args, **kwargs):
        pass
    context.bot.edit_message_text = edit_message_text
    run(admit_button(SimpleNamespace(callback_query=press, effective_user=press.effective_user), context))

    [event] = events()
    assert (event["kind"], event["who"]) == ("let in", f"telegram:{ME}")
    assert event["details"] == {"role": "admin", "guest": STRANGER, "name": "Ana", "until": "tonight"}


# --- The library -------------------------------------------------------------------

from rotation_fm.telegram_bot import COMMANDS, ADMIN_COMMANDS, library_view, waiting_view  # noqa: E402


def test_the_menu_is_the_player_the_library_and_the_guests():
    assert [c for c, _ in COMMANDS] == ["player", "library"]
    assert [c for c, _ in ADMIN_COMMANDS] == ["player", "library", "guests"]


def test_an_admin_imports_and_sees_the_albums_waiting_in_the_library():
    text, rows = library_view(312, waiting=2)

    assert text == "📚 Library: 312 albums"
    assert labels(rows) == ["💿 Albums", "📋 Playlists", "📥 Import", "⏳ Waiting (2)", "🧹 Tidy up", "◀ Back"]


def test_a_guest_only_browses_the_library():
    text, rows = library_view(1)

    assert text == "📚 Library: 1 album"
    assert labels(rows) == ["💿 Albums", "📋 Playlists", "◀ Back"]


def test_the_library_says_what_an_import_brought():
    text, _ = library_view(3, waiting=1, note="Imported 0 album(s).")

    assert text == "Imported 0 album(s).\n\n📚 Library: 3 albums"


def test_the_albums_waiting_each_ask_again():
    entry = {"path": "/incoming/Night Thoughts/", "tracks": 10, "tagged_as": "Suede - Night Thoughts",
             "suggestions": []}

    text, rows = waiting_view({"a1b2c3d4": entry})

    assert text == "Waiting for a decision:"
    assert rows == [[{"text": "Night Thoughts", "callback_data": "ask:a1b2c3d4"}],
                    [{"text": "◀ Back", "callback_data": "library"}]]
    assert waiting_view({})[0] == "Nothing is waiting."


# --- Tidying up ---------------------------------------------------------------------

from rotation_fm.telegram_bot import tidy_summary  # noqa: E402


def stray():
    return {"id": "e5f6a7b8", "path": "/home/music/Suede/Night Thoughts", "tracks": 10,
            "tagged_as": "Suede - Night Thoughts", "suggestions": [], "in_library": True}


def test_a_folder_no_album_knows_is_asked_about_with_import_or_delete():
    assert question(stray()) == ("This folder isn't in the library: Night Thoughts\n"
                                 "(10 tracks, tagged as Suede - Night Thoughts)")
    assert question_buttons(stray()) == [[{"text": "Import as tagged", "callback_data": "imp:e5f6a7b8:asis"},
                                          {"text": "🗑 Delete", "callback_data": "imp:e5f6a7b8:del"}]]


def test_deleting_asks_once_more(monkeypatch):
    monkeypatch.setattr(bot_module, "librarian", never)
    monkeypatch.setattr(bot_module, "pending_albums", pending(stray()))
    chat = Chat(ME, data="imp:e5f6a7b8:del")

    run(import_button(chat, None))

    assert chat.edits == ["Delete Night Thoughts and its 10 tracks?"]


def test_no_leads_back_to_the_question(monkeypatch):
    monkeypatch.setattr(bot_module, "librarian", never)
    monkeypatch.setattr(bot_module, "pending_albums", pending(stray()))
    chat = Chat(ME, data="imp:e5f6a7b8:back")

    run(import_button(chat, None))

    assert chat.edits == [question(stray())]


def test_yes_deletes_the_folder(monkeypatch):
    librarian, calls = answers("Deleted Night Thoughts (10 tracks)")
    monkeypatch.setattr(bot_module, "librarian", librarian)
    monkeypatch.setattr(bot_module, "pending_albums", pending(stray()))
    chat = Chat(ME, data="imp:e5f6a7b8:delete")

    run(import_button(chat, None))

    assert calls == [("resolve", "e5f6a7b8", "--delete")]
    assert chat.edits == ["Deleting Night Thoughts ...", "Deleted Night Thoughts (10 tracks)"]


def test_the_tidy_report_says_what_was_removed_and_what_follows():
    report = {"albums": 3, "removed": [{"album": "The Maccabees - Given To The Wild",
                                        "problems": ["every file is missing"]}], "pending": [stray()]}

    assert tidy_summary("a log line\n" + json.dumps(report)) == (
        "Removed The Maccabees - Given To The Wild: every file is missing\n"
        "1 folder(s) no album knows; questions follow.")


def test_a_tidy_library_says_so():
    assert tidy_summary(json.dumps({"albums": 3, "removed": [], "pending": []})) == (
        "Beets and the music folder match.")
