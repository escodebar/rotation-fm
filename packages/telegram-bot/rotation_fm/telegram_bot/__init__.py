"""Telegram bot: control the music from a phone. Playing runs `dj`; the
library is the librarian's (`librarian`)."""

import asyncio
import datetime
import json
import logging
import math
import os
import re
import sys
from pathlib import Path

from rotation_fm.events import Events
from rotation_fm.telegram_bot import vinyl
from telegram import BotCommand, BotCommandScopeChat, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, InputProfilePhotoStatic, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)

log = logging.getLogger(__name__)

COMMANDS = [  # everyone's: the menu
    ("player", "What's playing, and what to play next"),
    ("library", "The albums and playlists"),
]
ADMIN_COMMANDS = COMMANDS + [
    ("guests", "The guests, to remove them"),
]
HELP = """/player shows the player: what's playing, and what to play next.
/library shows the library: the albums and playlists."""
ADMIN_HELP = HELP + """ There you also import new music and decide about the albums waiting.
/guests shows the guests, to remove them."""
ONLY_ADMINS = "Only admins can do that."
PAGE = 5  # suggestions per page
ARTISTS_PAGE = 10
LISTED = 10  # albums listed on a playlist's card
ASK_EVERY = 10  # seconds between looks for albums waiting for a decision


async def dj(*args, user=None):
    """Run dj and return what it printed; for someone, it's told who (act()
    also records what they pressed)."""
    return await command("dj", *args, env=acting(user) if user else None)


def acting(user):
    """dj's and the librarian's environment when they act for someone: who, for their events."""
    who = {"WHO": f"telegram:{user.id}", "WHO_NAME": display_name(user), "VIA": "telegram"}
    return {**os.environ, **{f"{app}_{k}": v for app in ("DJ", "LIBRARIAN") for k, v in who.items()}}


async def librarian(*args, user=None):
    """Run the librarian and return what it printed; for someone, it's told who."""
    return await command("librarian", *args, env=acting(user) if user else None)


async def command(program, *args, env=None):
    try:
        process = await asyncio.create_subprocess_exec(
            program, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env
        )
    except FileNotFoundError:
        return f"{program} is not installed where the bot runs."
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=600)
    except asyncio.TimeoutError:
        process.kill()
        return f"{program} took too long."
    lines = output.decode().splitlines()
    # Not for the phone: notices meant for whoever maintains the setup.
    hidden = ("deprecated", ": warning: could not record")
    return "\n".join(line for line in lines if not any(h in line for h in hidden)).strip()


async def act(update, context, action, *args):
    """Run dj for someone, and record what they pressed (dj records what it did)."""
    record(context, update.effective_user, "pressed", action=action, asked=list(args))
    return await command("dj", *args, env=acting(update.effective_user))


def role(context, user_id):
    data = getattr(context, "bot_data", {})
    if user_id in data.get("admins", ()):
        return "admin"
    guests = data.get("guests")
    return "guest" if guests is not None and guests.let_in(user_id) else "stranger"


def record(context, user, kind, result="done", **details):
    """Add to the bot's events: who did what, and whether it worked."""
    events = getattr(context, "bot_data", {}).get("events")
    if events is None or user is None:
        return
    events.record(kind, result, actor=(f"telegram:{user.id}", display_name(user), "telegram"),
                  role=role(context, user.id), **details)


async def pending_albums():
    try:
        return {entry["id"]: entry for entry in json.loads(await librarian("pending", "--json") or "[]")}
    except ValueError:
        log.warning("could not read pending albums")
        return {}


def keyboard(rows):
    """Buttons as plain dicts (easy to test) -> Telegram's inline keyboard."""
    if not rows:
        return None
    return InlineKeyboardMarkup([[InlineKeyboardButton(**button) for button in row] for row in rows])


# --- Playlists ---------------------------------------------------------------


async def playlist_buttons(action):
    names = [n for n in (await dj("playlists")).splitlines() if n and not n.startswith("dj:")]
    return [[{"text": name, "callback_data": f"{action}:{name}"[:64]}] for name in names]


# --- Pending albums ----------------------------------------------------------


def describe(suggestion):
    details = ", ".join(
        str(d) for d in (suggestion["year"], suggestion["country"], suggestion["media"],
                         f"{suggestion['tracks']} tracks") if d
    )
    return f"{suggestion['artist']} - {suggestion['album']} ({details}) {suggestion['match']}%"


def folder_of(entry):
    return entry["path"].rstrip("/").rsplit("/", 1)[-1]


def question(entry):
    if entry.get("in_library"):  # found tidying up
        return (f"This folder isn't in the library: {folder_of(entry)}\n"
                f"({entry['tracks']} tracks, tagged as {entry['tagged_as']})")
    text = f"I can't place this one: {folder_of(entry)}\n({entry['tracks']} tracks, tagged as {entry['tagged_as']})"
    if entry["suggestions"]:
        return text + "\nWhich release is it?"
    return text + "\nI found no matching release."


def question_buttons(entry, page=0):
    if entry.get("in_library"):
        return [[{"text": "Import as tagged", "callback_data": f"imp:{entry['id']}:asis"},
                 {"text": "🗑 Delete", "callback_data": f"imp:{entry['id']}:del"}]]
    suggestions = entry["suggestions"]
    start = page * PAGE
    buttons = [
        [{"text": describe(s), "callback_data": f"imp:{entry['id']}:s:{start + i}"}]
        for i, s in enumerate(suggestions[start:start + PAGE])
    ]
    navigation = []
    if page > 0:
        navigation.append({"text": "Previous", "callback_data": f"imp:{entry['id']}:p:{page - 1}"})
    if start + PAGE < len(suggestions):
        navigation.append({"text": "More suggestions", "callback_data": f"imp:{entry['id']}:p:{page + 1}"})
    if navigation:
        buttons.append(navigation)
    buttons.append([
        {"text": "Import as tagged", "callback_data": f"imp:{entry['id']}:asis"},
        {"text": "Skip", "callback_data": f"imp:{entry['id']}:skip"},
    ])
    return buttons


def decision(entry, action, argument=None):
    """What an answer to a question does: (message meanwhile, the librarian's arguments)."""
    if action == "s":
        suggestion = entry["suggestions"][int(argument)]
        return (f"Importing {folder_of(entry)} as {describe(suggestion)} ...",
                ["resolve", entry["id"], "--release", suggestion["id"]])
    if action == "asis":
        return f"Importing {folder_of(entry)} as tagged ...", ["resolve", entry["id"], "--as-is"]
    if action == "delete":
        return f"Deleting {folder_of(entry)} ...", ["resolve", entry["id"], "--delete"]
    return None, ["resolve", entry["id"], "--skip"]


def import_summary(output):
    try:
        report = json.loads(output.splitlines()[-1])
    except (ValueError, IndexError):
        return output  # an error message
    lines = [f"Imported {len(report['imported'])} album(s)" + (":" if report["imported"] else ".")]
    lines += [f"  {name}" for name in report["imported"]]
    if report["pending"]:
        lines.append(f"{len(report['pending'])} I can't place; questions follow.")
    for path in report.get("duplicates", []):
        lines.append(f"Already in the library: {path.rstrip('/').rsplit('/', 1)[-1]}")
    for entry in report.get("removed", []):
        lines.append(f"Removed {entry['album']}: " + "; ".join(entry["problems"]))
    lines += [f"Problem: {error}" for error in report["errors"]]
    return "\n".join(lines)


def tidy_summary(output):
    try:
        report = json.loads(output.splitlines()[-1])
    except (ValueError, IndexError):
        return output  # an error message
    lines = [f"Removed {entry['album']}: " + "; ".join(entry["problems"]) for entry in report["removed"]]
    if report["pending"]:
        lines.append(f"{len(report['pending'])} folder(s) no album knows; questions follow.")
    return "\n".join(lines) or "Beets and the music folder match."


class Asker:
    """Asks about albums the import couldn't place: whoever started the
    import, or everyone allowed when it was started from the terminal."""

    def __init__(self, users):
        self.users, self.asked = users, set()
        self.importing = 0  # imports started from Telegram, running now

    async def check(self, bot, only=None):
        pending = await pending_albums()
        for pending_id, entry in pending.items():
            if pending_id not in self.asked:
                for user in [only] if only else self.users:  # a private chat's id is the user's id
                    await bot.send_message(user, question(entry), reply_markup=keyboard(question_buttons(entry)))
                self.asked.add(pending_id)
        self.asked &= set(pending)  # forget the ones decided elsewhere

    async def keep_checking(self, bot):
        while True:
            try:
                if not self.importing:  # its albums are for whoever started it
                    await self.check(bot)
            except Exception:
                log.exception("could not check pending albums")
            await asyncio.sleep(ASK_EVERY)


# --- The player ----------------------------------------------------------------
#
# One message per chat that says what's playing. Tapping its buttons edits it
# into other views (artists, albums, playlists) and back. While it shows the
# player, it follows the music: `dj status --follow` says when the album changes.

SYMBOL = {"play": "▶", "pause": "⏸"}


def name(album):
    return f"{album['artist']} - {album['album']}"


def player_text(status, note=None):
    if status is None or status["album"] is None:
        lines = ["⏹ Nothing is playing"]
    else:
        lines = [f"{SYMBOL[status['state']]} {name(status['album'])}"]
        if status["next"]:
            lines.append(f"Next: {name(status['next'])}")
    return "\n".join(([note, ""] if note else []) + lines)


PLAYER_BUTTONS = [[
    {"text": "⏭ Skip", "callback_data": "skip"},
    {"text": "⭐", "callback_data": "star"},
    {"text": "📚 Library", "callback_data": "library"},
]]
VOLUME_LEVELS = 8  # as many buttons as Telegram fits in a row


def volume_levels(range_db=None, count=VOLUME_LEVELS):
    """MPD volumes (percent) of the volume bar's levels, quietest first.

    Without a range, evenly spaced in MPD's percent. With the range in dB of
    the sound card's control that MPD turns, evenly spaced in dB: MPD's ALSA
    mixer maps its percent onto dB like this (VolumeMapping.cxx: linear for up
    to 24 dB, else cubic) and rounds up to the control's next step: rounding
    the percent down keeps each level on its step, not the one above."""
    if not range_db:
        return [round(100 * i / (count - 1)) for i in range(count)]
    levels = []
    for i in range(count):
        db = -range_db * (count - 1 - i) / (count - 1)
        if range_db <= 24:
            exact = 100 * (db + range_db) / range_db
        else:
            min_norm = 10 ** (-range_db / 60)
            exact = 100 * (10 ** (db / 60) - min_norm) / (1 - min_norm)
        levels.append(math.floor(exact + 1e-9))
    return levels


def player_buttons(status, levels=None):
    """The player's buttons, and the volume bar when MPD can change the volume:
    green up to the level closest to MPD's volume."""
    volume = (status or {}).get("volume")
    if volume is None:
        return PLAYER_BUTTONS
    levels = levels or volume_levels()
    current = min(range(len(levels)), key=lambda i: abs(levels[i] - volume))
    return PLAYER_BUTTONS + [[
        {"text": "🟩" if i <= current else "⬜", "callback_data": f"level:{i}"} for i in range(len(levels))
    ]]
BACK_TO_PLAYER = {"text": "◀ Back", "callback_data": "player"}
BACK_TO_LIBRARY = {"text": "◀ Back", "callback_data": "library"}


def library_view(albums, waiting=None, note=None):
    """The library: browsing for everyone; importing and the albums waiting
    for admins (waiting: how many, None for a guest)."""
    text = f"📚 Library: {albums} album{'' if albums == 1 else 's'}"
    rows = [[{"text": "💿 Albums", "callback_data": "artists:0"},
             {"text": "📋 Playlists", "callback_data": "playlists"}]]
    if waiting is not None:
        rows.append([{"text": "📥 Import", "callback_data": "import"},
                     {"text": f"⏳ Waiting ({waiting})", "callback_data": "waiting"}])
        rows.append([{"text": "🧹 Tidy up", "callback_data": "tidy"}, BACK_TO_PLAYER])
    else:
        rows.append([BACK_TO_PLAYER])
    return "\n".join(([note, ""] if note else []) + [text]), rows


def waiting_view(pending):
    """The albums on hold; tapping one asks about it again."""
    rows = [[{"text": folder_of(entry), "callback_data": f"ask:{pending_id}"}]
            for pending_id, entry in pending.items()]
    return ("Waiting for a decision:" if rows else "Nothing is waiting."), rows + [[BACK_TO_LIBRARY]]


def artists_of(albums):
    return list(dict.fromkeys(album["artist"] for album in albums))


ORDERS = {"plays": "🔥 Most played", "least": "🧊 Least played", "skips": "⏭ Most skipped"}


def artists_view(albums, page):
    artists = artists_of(albums)
    start = page * ARTISTS_PAGE
    rows = [[{"text": title, "callback_data": f"order:{by}:0"} for by, title in ORDERS.items()]]
    rows += [[{"text": artist, "callback_data": f"artist:{start + i}"}]
             for i, artist in enumerate(artists[start:start + ARTISTS_PAGE])]
    navigation = []
    if page > 0:
        navigation.append({"text": "◀ Previous", "callback_data": f"artists:{page - 1}"})
    if start + ARTISTS_PAGE < len(artists):
        navigation.append({"text": "Next ▶", "callback_data": f"artists:{page + 1}"})
    if navigation:
        rows.append(navigation)
    rows.append([BACK_TO_LIBRARY])
    return ("Artists" if artists else "The library is empty."), rows


def artist_view(albums, index):
    artist = artists_of(albums)[index]
    rows = [[{"text": album["album"], "callback_data": f"album:{i}"}]
            for i, album in enumerate(albums) if album["artist"] == artist]
    rows.append([{"text": "◀ Back", "callback_data": f"artists:{index // ARTISTS_PAGE}"}])
    return artist, rows


def counts(numbers):
    return " ".join(([f"{numbers['plays']}▶"] if numbers["plays"] else [])
                    + ([f"{numbers['skips']}⏭"] if numbers["skips"] else []))


def order_view(albums, listed, by, page):
    """The albums in one of curator stats' orders (listed: its numbers, in
    order), ten per page, each with its numbers."""
    index = {(a["artist"], a["album"]): i for i, a in enumerate(albums)}
    entries = [(index[(n["artist"], n["album"])], n) for n in listed if (n["artist"], n["album"]) in index]
    start = page * ARTISTS_PAGE
    rows = [[{"text": f"{name(albums[i])} · {counts(n)}", "callback_data": f"album:{i}:{by}:{page}"}]
            for i, n in entries[start:start + ARTISTS_PAGE]]
    navigation = []
    if page > 0:
        navigation.append({"text": "◀ Previous", "callback_data": f"order:{by}:{page - 1}"})
    if start + ARTISTS_PAGE < len(entries):
        navigation.append({"text": "Next ▶", "callback_data": f"order:{by}:{page + 1}"})
    if navigation:
        rows.append(navigation)
    rows.append([{"text": "◀ Back", "callback_data": "artists:0"}])
    title = ORDERS[by] if entries else f"{ORDERS[by]}: nothing {'skipped' if by == 'skips' else 'played'} yet."
    return title, rows


def times(count):
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


def numbers_text(numbers, now):
    """An album's plays and skips in words, for its card."""
    if not numbers or not (numbers["plays"] or numbers["skips"]):
        return "Not played yet."
    said = []
    if numbers["plays"]:
        said.append(f"Played {times(numbers['plays'])}")
    if numbers["skips"]:
        said.append(f"{'skipped' if said else 'Skipped'} {times(numbers['skips'])}")
    if not numbers["plays"]:
        return f"{', '.join(said)}; not played yet."
    days = round((now - datetime.datetime.fromisoformat(numbers["last_played"])) / datetime.timedelta(days=1))
    when = {0: "today", 1: "yesterday"}.get(days, f"{days} days ago")
    return f"{', '.join(said)}; last played {when}."


def album_view(albums, index, admin=True, numbers=..., came_from=None, now=None):
    """An album's card, with its numbers when they're known (numbers: curator
    stats' for it, None when it has none); checking it (which can remove it)
    is for admins. Back leads to the order it was chosen from, or its artist."""
    album = albums[index]
    if came_from:
        back = {"text": "◀ Back", "callback_data": f"order:{came_from}"}
    else:
        back = {"text": "◀ Back", "callback_data": f"artist:{artists_of(albums).index(album['artist'])}"}
    text = name(album)
    if numbers is not ...:
        text += "\n" + numbers_text(numbers, now or datetime.datetime.now(datetime.timezone.utc))
    return text, [
        [{"text": "▶ Play now", "callback_data": f"now:{index}"},
         {"text": "⏭ Play next", "callback_data": f"next:{index}"}],
        [{"text": "🩺 Check", "callback_data": f"check:{index}"}, back] if admin else [back],
    ]


def check_result(album, output):
    """What the player says after `librarian check --json` for one album."""
    try:
        report = json.loads(output.splitlines()[-1])
    except (ValueError, IndexError):
        return output or f"Could not check {name(album)}."
    if not report["removed"]:
        return f"{name(album)}: every track plays to the end."
    return "\n".join(f"Removed {entry['album']}: " + "; ".join(entry["problems"]) for entry in report["removed"])


def playlist_card(shown):
    albums = shown["albums"]
    lines = [f"{shown['playlist']}: {len(albums)} album(s)"]
    lines += [f"{n}. {name(album)}" for n, album in enumerate(albums[:LISTED], 1)]
    if len(albums) > LISTED:
        lines.append(f"... and {len(albums) - LISTED} more")
    buttons = [{"text": "▶ Play", "callback_data": f"pplay:{shown['playlist']}"[:64]},
               {"text": "🔀 Shuffle", "callback_data": f"pshuffle:{shown['playlist']}"[:64]}]
    return "\n".join(lines), [(buttons if albums else []) + [{"text": "◀ Back", "callback_data": "playlists"}]]


async def current_status():
    try:
        return json.loads(await dj("status", "--json"))
    except ValueError:
        return None


def simple(playlist):
    return re.sub(r"[^a-z0-9]+", "", playlist.lower())


def on_the_record(status, started=None):
    """What the record shows when the album has no cover, or nothing plays:
    ("record", album, band, where it comes from, the Top list it is in)."""
    if not status or not status["album"]:
        return ("record", None, None, vinyl.TAGLINE, None)
    held = {simple(p): p for p in status.get("playlists") or []}
    where = held.get(simple(started), vinyl.TAGLINE) if started else vinyl.TAGLINE
    top = next((t for t in vinyl.TOPS if simple(t) in held), None)
    return ("record", status["album"]["album"], status["album"]["artist"], where, top)


async def cover_image():
    """The cover of the album playing, from `dj cover`; None without one."""
    try:
        process = await asyncio.create_subprocess_exec(
            "dj", "cover", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        image, _ = await asyncio.wait_for(process.communicate(), timeout=60)
    except (OSError, asyncio.TimeoutError):
        return None
    return image if process.returncode == 0 and image else None


class Players:
    """The player message of each chat: a photo (the cover) with a caption."""

    def __init__(self, levels=None, may_see=lambda chat_id: True):
        self.status = None
        self.may_see = may_see  # a guest's time can run out
        self.levels = levels or volume_levels()
        # chat id -> {"message": id, "showing": the player (not browsing),
        #             "note": what dj said last, "cover": the album whose cover it shows}
        self.messages = {}
        self.uploaded = {}  # what a picture shows (see picture) -> Telegram's file id for it
        self.coverless = set()  # albums dj has no cover of
        self.started = None  # the playlist last started from the bot
        self.profiled = None  # the playlist the bot's profile picture shows
        self.drawing = {}  # chat id -> lock: one redraw at a time

    async def picture(self):
        """(what it shows, photo): the cover of the album playing (what it
        shows: the album's name), else a record (see on_the_record); a file
        id once uploaded."""
        album = name(self.status["album"]) if self.status and self.status["album"] else None
        if album and album not in self.coverless:
            if album in self.uploaded:
                return album, self.uploaded[album]
            if image := await cover_image():
                return album, image
            self.coverless.add(album)
        shown = on_the_record(self.status, self.started)
        return shown, self.uploaded.get(shown) or vinyl.png(*shown[1:])

    async def profile(self, bot, playlist):
        """The bot's profile picture: the record of the playlist last started."""
        if simple(playlist) == simple(self.profiled or ""):
            return
        top = next((t for t in vinyl.TOPS if simple(t) == simple(playlist)), None)
        try:
            await bot.set_my_profile_photo(InputProfilePhotoStatic(vinyl.jpg(playlist, top=top)))
        except TelegramError as error:
            log.warning("could not change the profile picture: %s", error)
            return
        self.profiled = playlist

    def remember(self, album, message):
        if message is not True and message.photo:
            self.uploaded[album] = message.photo[-1].file_id

    async def create(self, bot, chat_id):
        if self.status is None:
            self.status = await current_status()
        album, photo = await self.picture()
        message = await bot.send_photo(chat_id, photo, caption=player_text(self.status),
                                       reply_markup=keyboard(player_buttons(self.status, self.levels)))
        self.remember(album, message)
        self.messages[chat_id] = {"message": message.message_id, "showing": True, "note": None, "cover": album}

    async def draw(self, bot, chat_id):
        """Redraw a player, one redraw at a time: drawing waits for the cover,
        and an older redraw finishing last would show what played before."""
        async with self.drawing.setdefault(chat_id, asyncio.Lock()):
            await self.redraw(bot, chat_id)

    async def redraw(self, bot, chat_id):
        player = self.messages[chat_id]
        status = self.status
        album, photo = await self.picture()
        if self.status is not status:
            album, photo = await self.picture()  # the music moved on meanwhile
        text = player_text(self.status, player["note"])  # the latest, after waiting
        if album == player["cover"]:
            await edit(bot, chat_id, player["message"], text, player_buttons(self.status, self.levels))
            return
        try:
            message = await bot.edit_message_media(InputMediaPhoto(photo, caption=text), chat_id=chat_id,
                                                   message_id=player["message"], reply_markup=keyboard(player_buttons(self.status, self.levels)))
        except BadRequest as error:
            log.warning("could not update a player: %s", error)
            return
        self.remember(album, message)
        player["cover"] = album

    async def show(self, bot, chat_id, message_id, note=None):
        """Show the player, with what dj said about the last action until the next one."""
        player = self.messages.setdefault(chat_id, {"cover": None})
        player.update(message=message_id, showing=True, note=note)
        if self.status is None:
            self.status = await current_status()
        await self.draw(bot, chat_id)

    def browsing(self, chat_id, message_id):
        self.messages.setdefault(chat_id, {"cover": None}).update(message=message_id, showing=False, note=None)

    async def follow(self, bot):
        """Update every player showing, whenever the album changes."""
        while True:
            try:
                process = await asyncio.create_subprocess_exec(
                    "dj", "status", "--json", "--follow",
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
                async for line in process.stdout:
                    try:
                        self.status = json.loads(line)
                    except ValueError:
                        continue
                    for chat_id, player in list(self.messages.items()):
                        if player["showing"] and self.may_see(chat_id):
                            await self.draw(bot, chat_id)
                await process.wait()
            except Exception:
                log.exception("could not follow the music")
            log.warning("lost track of the music (is MPD running?); retrying in 10s")
            self.status = None
            await asyncio.sleep(10)


async def edit(bot, chat_id, message_id, text, buttons):
    """Change the player's caption and buttons; its picture stays."""
    try:
        await bot.edit_message_caption(chat_id=chat_id, message_id=message_id, caption=text,
                                       reply_markup=keyboard(buttons))
    except BadRequest as error:
        if "not modified" not in str(error):
            log.warning("could not update a player: %s", error)


async def curator_stats(by):
    """curator stats' numbers in one order, or None when it can't say."""
    output = await command("curator", "stats", "--json", "--by", by)
    lines = [line for line in output.splitlines() if line.startswith("{")]
    if not lines and output.strip():
        log.warning("curator stats: %s", output.strip().splitlines()[-1])
        return None
    return [json.loads(line) for line in lines]


async def album_numbers(context):
    """Every album's numbers, by (artist, album); None when they can't be known."""
    if "numbers" not in context.chat_data:
        played, skipped = await curator_stats("plays"), await curator_stats("skips")
        context.chat_data["numbers"] = None if played is None or skipped is None else {
            (n["artist"], n["album"]): n for n in played + skipped}
    return context.chat_data["numbers"]


async def all_albums():
    return [json.loads(line) for line in (await dj("albums", "--json")).splitlines() if line.startswith("{")]


async def library(context, admin, note=None):
    """The library view, with how many albums there are (and wait, for admins)."""
    context.chat_data["albums"] = await all_albums()
    waiting = len(await pending_albums()) if admin else None
    return library_view(len(context.chat_data["albums"]), waiting, note)


async def new_player(context, chat_id):
    """A fresh player at the bottom of the chat: only one per chat, the newest."""
    players = context.bot_data["players"]
    if chat_id in players.messages:
        try:
            await context.bot.delete_message(chat_id, players.messages[chat_id]["message"])
        except BadRequest:
            pass
    await players.create(context.bot, chat_id)
    return players.messages[chat_id]["message"]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    record(context, update.effective_user, "opened player")
    await new_player(context, update.effective_chat.id)


async def library_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, chat_id = update.effective_user, update.effective_chat.id
    record(context, user, "browsed", what="library")
    message_id = await new_player(context, chat_id)
    context.bot_data["players"].browsing(chat_id, message_id)
    await edit(context.bot, chat_id, message_id, *await library(context, user.id in context.bot_data["admins"]))


async def player_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    players = context.bot_data["players"]
    chat_id, message_id = query.message.chat.id, query.message.message_id
    action, _, argument = query.data.partition(":")

    async def browse(view):
        players.browsing(chat_id, message_id)
        await edit(context.bot, chat_id, message_id, *view)

    user = update.effective_user
    admin = user.id in context.bot_data["admins"]
    if action == "player":
        await players.show(context.bot, chat_id, message_id)
    elif action == "library":
        record(context, user, "browsed", what="library")
        await browse(await library(context, admin))
    elif action == "import":
        players.browsing(chat_id, message_id)  # the player stops following meanwhile
        await edit(context.bot, chat_id, message_id, "Let's see what you brought ...", [])
        summary = await import_music(context, user)
        await browse(await library(context, admin, note=summary))
    elif action == "tidy":
        players.browsing(chat_id, message_id)
        await edit(context.bot, chat_id, message_id, "Tidying up ...", [])
        summary = await tidy_up(context, user)
        await browse(await library(context, admin, note=summary))
    elif action == "waiting":
        record(context, user, "browsed", what="waiting")
        await browse(waiting_view(await pending_albums()))
    elif action == "ask":
        entry = (await pending_albums()).get(argument)
        if entry is None:
            await browse(waiting_view(await pending_albums()))
            return
        await context.bot.send_message(chat_id, question(entry), reply_markup=keyboard(question_buttons(entry)))
    elif action == "star":
        await players.show(context.bot, chat_id, message_id, await highlight(context, user))
    elif action == "level":
        await act(update, context, "volume", "volume", str(players.levels[int(argument)]))
        players.status = None
        await players.show(context.bot, chat_id, message_id)
    elif action == "skip":
        players.status = None  # dj answers before the follower notices
        await players.show(context.bot, chat_id, message_id, await act(update, context, "skip", "skip"))
    elif action == "playlists":
        record(context, user, "browsed", what="playlists")
        buttons = await playlist_buttons("card")
        await browse(("Which playlist?" if buttons else "No playlists found.", buttons + [[BACK_TO_LIBRARY]]))
    elif action == "card":
        record(context, user, "browsed", what="playlist", playlist=argument)
        output = await dj("show", argument, "--json", user=user)  # regenerates it, for them
        try:
            await browse(playlist_card(json.loads(output.splitlines()[-1])))
        except (ValueError, IndexError):
            await browse((output, [[BACK_TO_LIBRARY]]))
    elif action in ("pplay", "pshuffle"):
        players.status = None
        note = await act(update, context, action[1:], "play", argument, *(["--shuffle"] if action == "pshuffle" else []))
        players.started = argument  # the record's label names it, while its albums play
        if any(line.startswith("Playing ") for line in note.splitlines()):  # not when it was empty
            await players.profile(context.bot, argument)
        await players.show(context.bot, chat_id, message_id, note)
    elif action == "order":
        by, _, page = argument.partition(":")
        if page == "0" or "albums" not in context.chat_data:
            context.chat_data["albums"] = await all_albums()
            context.chat_data.pop("numbers", None)
        orders = context.chat_data.setdefault("orders", {})  # by order: its numbers
        if page == "0" or by not in orders:
            orders[by] = await curator_stats(by)
        listed = orders[by]
        record(context, user, "browsed", what="albums", order=by, page=int(page))
        if listed is None:
            await browse(("I can't count the plays right now.", [[{"text": "◀ Back", "callback_data": "artists:0"}]]))
        else:
            await browse(order_view(context.chat_data["albums"], listed, by, int(page)))
    elif action == "artists":
        if argument == "0" or "albums" not in context.chat_data:
            context.chat_data["albums"] = await all_albums()
            context.chat_data.pop("numbers", None)
        record(context, user, "browsed", what="albums", page=int(argument))
        await browse(artists_view(context.chat_data["albums"], int(argument)))
    elif action in ("artist", "album", "now", "next", "check"):
        albums = context.chat_data.get("albums")
        if not albums:  # the bot restarted since this message was sent
            await players.show(context.bot, chat_id, message_id)
            return
        index, _, came_from = argument.partition(":")
        index = int(index)
        if action == "artist":
            record(context, user, "browsed", what="artist", artist=artists_of(albums)[index])
            await browse(artist_view(albums, index))
        elif action == "album":
            record(context, user, "browsed", what="album", album=albums[index])
            numbers = await album_numbers(context)
            known = ... if numbers is None else numbers.get((albums[index]["artist"], albums[index]["album"]))
            await browse(album_view(albums, index, admin=admin, numbers=known, came_from=came_from or None))
        elif action == "check":
            album = albums[index]
            await edit(context.bot, chat_id, message_id, f"Checking {name(album)} ...", [])
            output = await librarian("check", album["album"], "--artist", album["artist"], "--json", user=user)
            record(context, user, "checked", album=album, report=output)
            context.chat_data.pop("albums", None)  # it may be gone from the library now
            players.status = None
            await players.show(context.bot, chat_id, message_id, check_result(album, output))
        else:
            album = albums[index]
            players.status = None
            note = await act(update, context, action, "queue", album["album"], "--artist", album["artist"],
                             *(["--now"] if action == "now" else []))
            await players.show(context.bot, chat_id, message_id, note)


# --- Guests --------------------------------------------------------------------
#
# Admins come from the configuration. Anyone else who writes is asked about:
# every admin gets the question, the first answer decides.

MORNING = 6  # "Tonight" lasts until this hour, local time


def until_morning(now):
    """When a guest let in tonight has to go: the next 6:00, local time."""
    morning = now.replace(hour=MORNING, minute=0, second=0, microsecond=0)
    return morning if now < morning else morning + datetime.timedelta(days=1)


def display_name(user):
    first = getattr(user, "first_name", None) or f"User {user.id}"
    username = getattr(user, "username", None)
    return f"{first} (@{username})" if username else first


def now_here():
    return datetime.datetime.now().astimezone()


class Guests:
    """The guests the admins let in, and the people they refused, kept in a
    file; and the requests the admins haven't answered yet, in memory."""

    def __init__(self, path, now=now_here):
        self.path, self.now = Path(path), now
        self.guests, self.refused = {}, {}  # user id -> {"name", "until": ISO time or None}; -> name
        self.requests = {}  # user id -> {"name", "messages": [(chat id, message id)]}
        if self.path.exists():
            data = json.loads(self.path.read_text())
            self.guests = {int(k): v for k, v in data.get("guests", {}).items()}
            self.refused = {int(k): v for k, v in data.get("refused", {}).items()}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as file:
            json.dump({"guests": self.guests, "refused": self.refused}, file, indent=2)
        temporary.replace(self.path)

    def let_in(self, user_id):
        """Whether they're a guest now; a guest whose night is over no longer is."""
        guest = self.guests.get(user_id)
        if guest is None:
            return False
        if guest["until"] and self.now() >= datetime.datetime.fromisoformat(guest["until"]):
            del self.guests[user_id]
            self.save()
            return False
        return True

    async def ask(self, bot, user, admins):
        """Ask the admins about someone who wrote; what to tell them."""
        unknown = f"Sorry, I don't know you. Your user id is {user.id}."
        if user.id in self.refused or not admins:
            return unknown
        if user.id not in self.requests:
            name = display_name(user)
            request = self.requests[user.id] = {"name": name, "messages": []}
            buttons = [[{"text": "✅ Tonight", "callback_data": f"admit:{user.id}:night"},
                        {"text": "✅ For good", "callback_data": f"admit:{user.id}:good"},
                        {"text": "❌ No", "callback_data": f"admit:{user.id}:no"}]]
            for admin in sorted(admins):
                try:
                    sent = await bot.send_message(admin, f"{name} would like to use the bot.",
                                                  reply_markup=keyboard(buttons))
                    request["messages"].append((admin, sent.message_id))
                except Exception:
                    log.warning("could not ask admin %s", admin)
        return f"I don't know you yet, so I've asked to let you in. Your user id is {user.id}."

    def decide(self, user_id, how):
        """Let them in tonight or for good, or refuse them; None when an admin
        already decided."""
        request = self.requests.pop(user_id, None)
        if request is None:
            return None
        if how == "no":
            self.refused[user_id] = request["name"]
        else:
            until = until_morning(self.now()).isoformat() if how == "night" else None
            self.guests[user_id] = {"name": request["name"], "until": until}
        self.save()
        return request

    def remove(self, user_id):
        removed = self.guests.pop(user_id, None) or self.refused.pop(user_id, None)
        self.save()
        return removed


def guests_view(guests):
    for user_id in list(guests.guests):
        guests.let_in(user_id)  # forgets those whose night is over
    lines, buttons = [], []
    for user_id, guest in sorted(guests.guests.items()):
        until = f"until {datetime.datetime.fromisoformat(guest['until']):%H:%M}" if guest["until"] else "for good"
        lines.append(f"{guest['name']}, {until}")
        buttons.append([{"text": f"❌ {guest['name']}", "callback_data": f"guests:remove:{user_id}"}])
    if guests.refused:
        lines.append("Refused: " + ", ".join(guests.refused[u] for u in sorted(guests.refused)))
        buttons += [[{"text": f"↩ Forget refusing {name}", "callback_data": f"guests:forget:{user_id}"}]
                    for user_id, name in sorted(guests.refused.items())]
    if not guests.guests:
        lines.insert(0, "No guests.")
    else:
        lines.insert(0, "Guests:")
    return "\n".join(lines), buttons


async def admit_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, user_id, how = query.data.split(":")
    request = context.bot_data["guests"].decide(int(user_id), how)
    if request is None:
        await query.edit_message_text("Already decided.")
        return
    by = display_name(query.from_user)
    decided, told = {
        "night": (f"let in until {MORNING}:00 by {by}.", f"You're in until {MORNING}:00 in the morning. "
                                                         "/player shows the player."),
        "good": (f"let in for good by {by}.", "You're in. /player shows the player."),
        "no": (f"refused by {by}.", "Sorry, you can't use this bot."),
    }[how]
    record(context, query.from_user, "turned away" if how == "no" else "let in", guest=int(user_id),
           name=request["name"], **({} if how == "no" else {"until": "tonight" if how == "night" else "for good"}))
    for chat_id, message_id in request["messages"]:
        try:
            await context.bot.edit_message_text(f"{request['name']}: {decided}", chat_id=chat_id,
                                                message_id=message_id)
        except BadRequest as error:
            log.warning("could not update a request: %s", error)
    await context.bot.send_message(int(user_id), told)


async def guests_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text, buttons = guests_view(context.bot_data["guests"])
    await reply(update, text, buttons)


async def guests_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, action, user_id = query.data.split(":")
    user_id = int(user_id)
    guests = context.bot_data["guests"]
    was_guest = user_id in guests.guests
    name = guests.guests.get(user_id, {}).get("name") or guests.refused.get(user_id)
    guests.remove(user_id)
    record(context, query.from_user, "removed guest" if action == "remove" else "forgot refusal",
           guest=user_id, name=name)
    if action == "remove" and was_guest:
        context.bot_data["players"].messages.pop(user_id, None)  # their player stops following
        await context.bot.send_message(user_id, "You're no longer a guest. Thanks for coming over!")
    text, buttons = guests_view(guests)
    await query.edit_message_text(text, reply_markup=keyboard(buttons))


async def highlight(context, user):
    """Mark the track playing as a highlight; what the player says about it."""
    try:
        current = json.loads((await dj("status", "--json")).splitlines()[-1])
    except (ValueError, IndexError):
        current = {}
    album, track = current.get("album"), current.get("track")
    if not album or not track:
        record(context, user, "highlighted", "nothing is playing")
        return "Nothing is playing."
    record(context, user, "highlighted", track=track, album=album)
    return f"⭐ {album['album']}: {track['number']}. {track['title'] or track['file']}"


# --- Handlers ------------------------------------------------------------------


def admin_only(update):
    """Whether the message or button is one only admins may use."""
    if update.callback_query:
        data = update.callback_query.data or ""
        return data in ("import", "tidy", "waiting") or data.startswith(("imp:", "ask:", "check:", "admit:", "guests:"))
    text = (update.message.text or "") if update.message else ""
    if not text.startswith("/") or len(text) < 2:
        return False
    command = text[1:].split()[0].split("@")[0]  # "/guests@the_bot" in a group
    return command == "guests"


def only_for(admins, guests):
    """Runs before every other handler: admins may do anything, guests what
    the player does; anyone else is asked to wait while the admins decide."""

    async def guard(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if user is None:
            raise ApplicationHandlerStop
        if user.id in admins:
            return
        if guests.let_in(user.id):
            if not admin_only(update):
                return
            asked = update.callback_query.data if update.callback_query else update.message.text
            record(context, user, "not allowed", asked=asked)
            if update.callback_query:
                await update.callback_query.answer(ONLY_ADMINS)
            elif update.message:
                await update.message.reply_text(ONLY_ADMINS)
            raise ApplicationHandlerStop
        log.warning("ignored user %s (%s)", user.id, user.username)
        if update.callback_query:
            await update.callback_query.answer()
        elif update.message:
            new = user.id not in guests.requests and user.id not in guests.refused and len(admins) > 0
            await update.message.reply_text(await guests.ask(context.bot, user, admins))
            if new:
                record(context, user, "asked to join")
        raise ApplicationHandlerStop

    return guard


async def reply(update, text, buttons=None):
    await update.effective_message.reply_text(text or "Done.", reply_markup=keyboard(buttons))


async def import_music(context, user):
    """librarian import, for whoever asked; then the albums it can't place are
    asked about, to them. What the library says about it."""
    asker = context.bot_data["asker"]
    asker.importing += 1
    try:
        report = await librarian("import", "--json", user=user)
        record(context, user, "imported", report=report)
        await asker.check(context.bot, only=user.id)
        return import_summary(report)
    finally:
        asker.importing -= 1


async def tidy_up(context, user):
    """librarian tidy, for whoever asked; then the folders no album knows are
    asked about, to them. What the library says about it."""
    asker = context.bot_data["asker"]
    asker.importing += 1  # its questions are for whoever asked, too
    try:
        report = await librarian("tidy", "--json", user=user)
        record(context, user, "tidied", report=report)
        await asker.check(context.bot, only=user.id)
        return tidy_summary(report)
    finally:
        asker.importing -= 1


async def help_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, ADMIN_HELP if update.effective_user.id in context.bot_data["admins"] else HELP)


async def import_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, pending_id, action, *rest = query.data.split(":")
    entry = (await pending_albums()).get(pending_id)
    if entry is None:
        await query.edit_message_text("Already decided.")
        return
    if action == "p":
        await query.edit_message_reply_markup(keyboard(question_buttons(entry, int(rest[0]))))
        return
    if action == "del":  # the files are gone for good: ask once more
        await query.edit_message_text(f"Delete {folder_of(entry)} and its {entry['tracks']} tracks?",
                                      reply_markup=keyboard([[
                                          {"text": "🗑 Yes, delete", "callback_data": f"imp:{pending_id}:delete"},
                                          {"text": "◀ No", "callback_data": f"imp:{pending_id}:back"}]]))
        return
    if action == "back":
        await query.edit_message_text(question(entry), reply_markup=keyboard(question_buttons(entry)))
        return
    meanwhile, arguments = decision(entry, action, *rest)
    if meanwhile:
        await query.edit_message_text(meanwhile)
    answer = await librarian(*arguments, user=update.effective_user) or "Done."
    record(context, update.effective_user, "answered", folder=entry.get("path"), tagged_as=entry.get("tagged_as"),
           decision=arguments[1:], answer=answer)
    await query.edit_message_text(answer)


async def log_errors(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.error("could not handle an update", exc_info=context.error)


# --- Setup ---------------------------------------------------------------------


def read_token():
    if path := os.environ.get("TELEGRAM_BOT_TOKEN_FILE"):
        with open(path) as file:
            return file.read().strip()
    return os.environ.get("TELEGRAM_BOT_TOKEN")


def default_state():
    return os.environ.get("TELEGRAM_STATE") or Path.home() / ".local/share/rotation-fm/telegram-bot"


def read_allowed_users():
    """User ids from TELEGRAM_ALLOWED_USERS and the file in TELEGRAM_ALLOWED_USERS_FILE."""
    ids = os.environ.get("TELEGRAM_ALLOWED_USERS", "")
    if path := os.environ.get("TELEGRAM_ALLOWED_USERS_FILE"):
        with open(path) as file:
            ids += " " + file.read()
    return {int(u) for u in ids.replace(",", " ").split()}


def build(token, admins, api_url="https://api.telegram.org", volume_range=None, state=None):
    asker = Asker(sorted(admins))
    guests = Guests(Path(state or default_state()) / "guests.json")
    players = Players(volume_levels(volume_range), may_see=lambda chat: chat in admins or guests.let_in(chat))

    background = []

    async def post_init(application):
        await application.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS])
        for admin in admins:  # admins see their commands too
            try:
                await application.bot.set_my_commands([BotCommand(c, d) for c, d in ADMIN_COMMANDS],
                                                      scope=BotCommandScopeChat(admin))
            except BadRequest:  # they haven't talked to the bot yet
                pass
        background.append(asyncio.create_task(asker.keep_checking(application.bot)))
        background.append(asyncio.create_task(players.follow(application.bot)))
        log.info("waiting for messages")

    async def post_stop(application):
        for task in background:
            task.cancel()

    application = (
        Application.builder()
        .token(token)
        .base_url(f"{api_url.rstrip('/')}/bot")
        .post_init(post_init)
        .post_stop(post_stop)
        .build()
    )
    application.bot_data["asker"] = asker
    application.bot_data["players"] = players
    application.bot_data["guests"] = guests
    application.bot_data["admins"] = admins
    application.bot_data["events"] = Events("telegram-bot", prefix="TELEGRAM")
    application.add_handler(TypeHandler(Update, only_for(admins, guests)), group=-1)
    application.add_handlers([
        CommandHandler(["player", "start"], start),
        CommandHandler("library", library_command),
        CommandHandler("guests", guests_command),
        CallbackQueryHandler(import_button, pattern=r"^imp:"),
        CallbackQueryHandler(admit_button, pattern=r"^admit:"),
        CallbackQueryHandler(guests_button, pattern=r"^guests:"),
        CallbackQueryHandler(player_button),
        MessageHandler(filters.TEXT, help_text),  # anything else
    ])
    application.add_error_handler(log_errors)
    return application


def shown(record):
    """Info and above, and python-telegram-bot's word that it retries."""
    return record.levelno >= logging.INFO or (record.name == "telegram.ext" and "Retrying" in record.getMessage())


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # httpx logs every request's URL, and the URL holds the bot's token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # python-telegram-bot says it retries only at debug level; show those lines.
    # Its other debug lines can hold the token, so the output keeps them out.
    logging.getLogger("telegram.ext").setLevel(logging.DEBUG)
    for handler in logging.getLogger().handlers:
        handler.addFilter(shown)
    token = read_token()
    if not token:
        sys.exit("telegram-bot: set TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN_FILE (from @BotFather)")
    allowed = read_allowed_users()
    if not allowed:
        log.warning("No admins: the bot only tells people their user id")
    volume_range = os.environ.get("TELEGRAM_VOLUME_RANGE")
    application = build(token, allowed, os.environ.get("TELEGRAM_API_URL", "https://api.telegram.org"),
                        float(volume_range) if volume_range else None)
    # At boot the network may not be up yet: keep trying to reach Telegram.
    application.run_polling(bootstrap_retries=-1, allowed_updates=["message", "callback_query"])
    return 0
