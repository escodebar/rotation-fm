"""What the sentences in the .feature files do to the system."""

import re
import time

import pytest
from pytest_bdd import given, parsers, then, when

from system import FakeTelegram, System

ME, FRIEND, STRANGER = 111, 222, 999


def into_track(system, track):
    """Wait until a second into the given track of what's playing: "during
    track N" means in the middle of it, not its very first moment."""
    system.wait_until_playing(system.current()[0], track)
    time.sleep(1)


def titles(text):
    """'"A", "B" and "C"' or '"A", then "B"' -> ["A", "B", "C"]"""
    return re.findall(r'"([^"]+)"', text)


@pytest.fixture
def system(tmp_path):
    COVERS.clear()
    system = System(tmp_path)
    system.start()
    yield system
    system.stop()


# --- Given ----------------------------------------------------------------------


@given(parsers.re(r"the library holds (?P<albums>.+) by (?P<artist>[^\"]+)$"))
def library(system, albums, artist):
    for album in titles(albums):
        system.add_album(artist, album)
    system.import_library()


@given(parsers.re(r'I heard "(?P<album>[^"]+)" from start to end (?P<times>\d+) times?, (?P<days>\d+) days ago'))
def heard_before(system, album, times, days):
    system.heard_before(album, int(times), int(days))


@given(parsers.parse('I heard track {track:d} of "{album}" to its end, {days:d} days ago'))
def heard_track_before(system, track, album, days):
    system.heard_track_before(album, track, days)


@given(parsers.re(r'I skipped "(?P<album>[^"]+)" (?P<times>\d+) times?, (?P<days>\d+) days ago'))
def skipped_before(system, album, times, days):
    system.skipped_before(album, int(times), int(days))


@given("the playlists are up to date")
def playlists_up_to_date(system):
    assert system.run("curator").returncode == 0, system.output


@given(parsers.parse('"{album}" by {artist} is in the incoming folder'))
def in_incoming(system, album, artist):
    system.add_album(artist, album, into=system.incoming)


@given(parsers.parse('"{album}" by {artist} is in the incoming folder, with track {track:d} damaged'))
def in_incoming_damaged(system, album, artist, track):
    system.add_album(artist, album, into=system.incoming)
    system.damage(system.incoming / artist / album, track)


@given(parsers.parse('track {track:d} of "{album}" is damaged'))
def damaged(system, track, album):
    system.damage(system.folder_of(album), track)


@given("the Telegram bot runs for me and my friend")
def telegram_bot(system):
    system.telegram = FakeTelegram()
    system.spawn("telegram-bot", "telegram-bot", env={
        **system.env,
        "TELEGRAM_BOT_TOKEN": "123:test",
        "TELEGRAM_ALLOWED_USERS": f"{ME},{FRIEND}",
        "TELEGRAM_API_URL": system.telegram.url,
    })


# --- When -----------------------------------------------------------------------


@when(parsers.parse('I listen to "{album}" from start to end'))
def listen(system, album):
    system.run("dj", "queue", album)
    system.wait_until_playing(album)
    system.wait_until_stopped()
    system.settle()


@when(parsers.parse('I start "{album}"'))
def start(system, album):
    system.run("dj", "queue", album)
    system.wait_until_playing(album)


@when(parsers.parse("I pause for {seconds:d} seconds during track {track:d}"))
def pause(system, seconds, track):
    into_track(system, track)
    system.mpd("pause", 1)
    time.sleep(seconds)
    system.mpd("pause", 0)


@when(parsers.parse("I set the volume to {volume:d}"))
def set_volume(system, volume):
    assert system.run("dj", "volume", str(volume)).returncode == 0, system.output


@then(parsers.re(r'the listening history recorded (?P<kinds>.+), in that order'))
def history_recorded(system, kinds):
    from system import wait_for
    expected = titles(kinds)

    def recorded():
        return [e["type"] for e in system.events() if e["type"] in expected]
    wait_for(lambda: recorded() == expected, f"the history to record {expected}; it has {recorded()}")


@then(parsers.parse("the volume went from {before:d} to {after:d}"))
def volume_went(system, before, after):
    [change] = [e for e in system.events() if e["type"] == "volume"]
    assert (change["from"], change["to"]) == (before, after)


@then(parsers.parse('the last track was interrupted because it was "{reason}"'))
def interrupted_because(system, reason):
    from system import wait_for
    wait_for(lambda: system.events()[-1]["type"] == "interrupt", "the history to record the interrupt")
    assert system.events()[-1]["reason"] == reason


@when("I let it play to the end")
def play_to_the_end(system):
    system.wait_until_stopped()
    system.settle()


@when(parsers.parse("I stop during track {track:d}"))
def stop(system, track):
    into_track(system, track)
    system.mpd("stop")
    system.settle()


@given(parsers.parse('I queue "{album}"'))
@when(parsers.parse('I queue "{album}"'))
def queue(system, album):
    system.run("dj", "queue", album)


@when(parsers.parse("I skip during track {track:d}"))
def skip_during(system, track):
    into_track(system, track)
    system.run("dj", "skip")


@when("I skip")
def skip(system):
    system.run("dj", "skip")


@when(parsers.re(r'I play "(?P<playlist>[^"]+)"(?P<shuffled> shuffled)?$'))
def play(system, playlist, shuffled):
    system.run("dj", "play", playlist, *(["--shuffle"] if shuffled else []))


@when("I open the player")
def open_player(system):
    system.telegram.message(ME, "/start")
    system.player = system.telegram.wait_for_message_with_button(ME, "💿 Albums")


COVERS = {}  # album -> its cover in this scenario


@given(parsers.parse('"{album}" has a cover'))
def has_cover(system, album):
    from system import png
    COVERS[album] = png(len(COVERS) * 60 % 256, 100, 200)
    system.give_cover(album, COVERS[album])


def player_photo(system):
    message = system.telegram.messages[system.player]
    return system.telegram.photos.get(message["photo"])


@then(parsers.parse('the player shows the cover of "{album}"'))
def shows_cover(system, album):
    from system import wait_for
    wait_for(lambda: player_photo(system) == COVERS[album], f"the player to show the cover of {album}")


@then("the player shows no cover")
def shows_no_cover(system):
    from system import wait_for
    wait_for(lambda: player_photo(system) is not None, "the player to show a picture")
    assert player_photo(system) not in COVERS.values()


@then(parsers.re(r'the bot offers (?P<offered>.+), not "(?P<gone>[^"]+)"$'))
def bot_offers(system, offered, gone):
    from system import wait_for
    message = system.telegram.messages[system.player]

    def labels():
        return [b["text"] for row in message["buttons"] for b in row]
    wait_for(lambda: all(t in labels() for t in titles(offered)), f"the player to offer {titles(offered)}; it offers {labels()}")
    assert gone not in labels()


@when(parsers.parse("I tap volume level {level:d}"))
def tap_level(system, level):
    system.telegram.press_data(ME, f"level:{level - 1}", system.player)


@then(parsers.parse('the volume bar shows "{expected}"'))
def volume_bar(system, expected):
    from system import wait_for
    message = system.telegram.messages[system.player]

    def shown():
        rows = message["buttons"]
        return "".join(b["text"] for b in rows[-1]) if rows else ""
    wait_for(lambda: shown() == expected, f"the volume bar to show {expected}; it shows {shown()}")


@then(parsers.parse("MPD's volume is {volume:d}"))
def mpd_volume(system, volume):
    assert int(system.mpd("status")["volume"]) == volume


@then(parsers.parse('the player says "{text}"'))
def player_says(system, text):
    from system import wait_for
    text = text.replace("\\n", "\n")
    message = system.telegram.messages[system.player]
    wait_for(lambda: message["text"] == text, f"the player to say {text!r}; it says {message['text']!r}")


@when(parsers.parse('I send "{text}" to the bot'))
def send(system, text):
    system.telegram.message(ME, text)


@when(parsers.re(r'(a|the) (stranger|guest) sends "(?P<text>[^"]+)" to the bot'))
def stranger_sends(system, text):
    system.telegram.message(STRANGER, text)


@given("a guest I let in for good")
def guest_for_good(system):
    system.telegram.message(STRANGER, "/start")
    question = system.telegram.wait_for_message_starting(ME, "User 999 would like")
    system.telegram.press(ME, "✅ For good", message_id=question)
    system.telegram.wait_for_reply(STRANGER, "You're in. /start shows the player.")


# --- Then -----------------------------------------------------------------------


@then(parsers.re(r'"(?P<playlist>[^"]+)" lists (?P<albums>.+)$'))
def playlist_lists(system, playlist, albums):
    expected = [] if albums == "nothing" else titles(albums)
    assert system.playlist(playlist) == expected


@then(parsers.parse('"{album}" is playing'))
def is_playing(system, album):
    system.wait_until_playing(album)


@when(parsers.parse('I send "/queue {album}" to the bot'))
def send_queue(system, album):
    # A freshly imported album reaches MPD a moment after beets is done.
    from system import wait_for
    wait_for(lambda: system.mpd("search", "album", album), f"MPD to know {album}")
    system.telegram.message(ME, f"/queue {album}")


@then(parsers.parse('track {track:d} of "{album}" is playing'))
def track_is_playing(system, track, album):
    system.wait_until_playing(album, track)


@then("nothing is playing")
def nothing_playing(system):
    time.sleep(0.5)  # give anything that would start a moment to do so
    assert system.state() != "play", f"playing {system.current()}"


@then(parsers.re(r"the queue holds (?P<albums>.+)$"))
def queue_holds(system, albums):
    from system import wait_for
    wait_for(lambda: system.queued_albums() == titles(albums),
             f"the queue to hold {titles(albums)}; it holds {system.queued_albums()}")


@then("each album in the queue has its tracks together and in order")
def albums_together(system):
    queue = [(s["album"], int(s["track"])) for s in system.mpd("playlistinfo")]
    albums = system.queued_albums()
    assert sorted(albums) == sorted(set(albums)), f"an album is split up: {albums}"
    for album in albums:
        assert [t for a, t in queue if a == album] == list(range(1, len(system.albums[album]) + 1))


@then(parsers.parse('dj says "{text}"'))
def dj_says(system, text):
    assert system.output.splitlines()[-1] == text


@then(parsers.re(r'"(?P<album>[^"]+)" was heard from start to end (?P<times>\d+) times?'))
def heard_times(system, album, times):
    last_track = system.albums[album][-1]
    finished = [e for e in system.events() if e["type"] == "finish" and e["file"] == last_track]
    assert len(finished) == int(times)


@when(parsers.parse('I press "{label}" on the same question'))
def press_again(system, label):
    system.telegram.press(ME, label, message_id=system.question)
    system.telegram.wait_for_reply(ME, "Already decided.")


@when(parsers.parse('I press "{label}"'))
def press(system, label):
    system.question = system.telegram.press(ME, label)


@then(parsers.parse('the bot answers "{text}"'))
def bot_answers(system, text):
    system.telegram.wait_for_reply(ME, text.replace("\\n", "\n"))


@when("I import from the terminal")
def import_from_terminal(system):
    system.run("librarian", "import")


@then(parsers.parse('the bot asks my friend "{text}"'))
def bot_asks_friend(system, text):
    system.telegram.wait_for_message_starting(FRIEND, text)


@then("my friend hears nothing from the bot")
def friend_hears_nothing(system):
    time.sleep(2)  # the bot looks for albums to ask about every 10 seconds; it already did
    assert system.telegram.texts(FRIEND) == []


@then(parsers.parse('the bot asks "{text}"'))
def bot_asks(system, text):
    system.question = system.telegram.wait_for_message_starting(ME, text.replace("\\n", "\n"))


@then(parsers.parse('the question turns into "{text}"'))
def question_turns_into(system, text):
    from system import wait_for
    wait_for(lambda: system.telegram.messages[system.question]["text"] == text,
             f"the question to say {text!r}; it says {system.telegram.messages[system.question]['text']!r}")


@then(parsers.re(r'the bot answers the (stranger|guest) "(?P<text>[^"]+)"'))
def bot_answers_stranger(system, text):
    system.telegram.wait_for_reply(STRANGER, text)


@then(parsers.re(r'(?P<app>dj|the librarian|the curator) recorded (?P<kinds>.+), done by me through Telegram'))
def app_recorded(system, app, kinds):
    import sqlite3
    from system import wait_for
    path = {"dj": system.root / "home" / ".local/share/rotation-fm/dj/events.sqlite",
            "the curator": system.root / "home" / ".local/share/rotation-fm/curator/events.sqlite",
            "the librarian": system.root / "librarian" / "events.sqlite"}[app]
    expected = titles(kinds)

    def events():
        if not path.exists():
            return []
        database = sqlite3.connect(path)
        try:
            return database.execute("select kind, result, who, via from events order by id").fetchall()
        finally:
            database.close()
    wait_for(lambda: len(events()) >= len(expected), f"dj to record {expected}; it recorded {events()}")
    assert events() == [(kind, "done", f"telegram:{ME}", "telegram") for kind in expected]


@given("the music is paused")
def paused(system):
    from system import wait_for
    system.mpd("pause", 1)
    wait_for(lambda: system.state() == "pause", "MPD to pause")


@then(parsers.parse('the bot recorded that I highlighted track {track:d} of "{album}"'))
def bot_recorded_highlight(system, track, album):
    import json
    import sqlite3
    from system import wait_for
    path = system.root / "home" / ".local/share/rotation-fm/telegram-bot/events.sqlite"

    def highlights():
        if not path.exists():
            return []
        database = sqlite3.connect(path)
        try:
            return database.execute("select who, details from events where kind = 'highlighted'").fetchall()
        finally:
            database.close()
    wait_for(highlights, "the bot to record a highlight")
    [(who, details)] = highlights()
    details = json.loads(details)
    assert who == f"telegram:{ME}"
    assert (details["track"]["number"], details["album"]["album"]) == (track, album)


@then(parsers.parse('the bot tells my friend "{text}"'))
def bot_tells_friend(system, text):
    system.telegram.wait_for_reply(FRIEND, text)


@then("I was asked about the stranger once")
def asked_once(system):
    time.sleep(1)  # time for a second question, if the bot were to send one
    asked = [t for t in system.telegram.texts(ME) if t.startswith("User 999")]
    assert len(asked) == 1, asked

