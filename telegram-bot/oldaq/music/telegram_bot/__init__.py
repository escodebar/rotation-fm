"""Telegram bot: control the music from a phone. Playing runs `dj`; the
library is the librarian's (`librarian`)."""

import asyncio
import datetime
import json
import logging
import math
import os
import struct
import sys
import zlib
from pathlib import Path

from oldaq.music.events import Events
from telegram import BotCommand, BotCommandScopeChat, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, Update
from telegram.error import BadRequest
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

COMMANDS = [  # everyone's
    ("start", "Show the player"),
    ("play", "Regenerate a playlist and play it"),
    ("shuffle", "Same, with the albums in random order"),
    ("skip", "Skip to the next album"),
    ("queue", "Play an album after the current one"),
]
ADMIN_COMMANDS = COMMANDS + [
    ("import", "Look for new music in the incoming folders"),
    ("guests", "Show the guests, to remove them"),
]
HELP = """/play <playlist> regenerates a playlist and plays it.
/shuffle <playlist> does the same with the albums in random order.
Without a playlist name, both show buttons to choose one.
/skip skips to the next album.
/queue <album> plays an album after the current one.
/start shows the player."""
ADMIN_HELP = HELP + """
/import looks for new music; I'll ask about albums I can't place.
/guests shows the guests, to remove them."""
ONLY_ADMINS = "Only admins can do that."
PAGE = 5  # suggestions per page
ARTISTS_PAGE = 10
LISTED = 10  # albums listed on a playlist's card
ASK_EVERY = 10  # seconds between looks for albums waiting for a decision


async def dj(*args):
    """Run dj and return what it printed (act() runs it for someone)."""
    return await command("dj", *args)


def acting(user):
    """dj's environment when it acts for someone: who, for its events."""
    return {**os.environ, "DJ_WHO": f"telegram:{user.id}", "DJ_WHO_NAME": display_name(user), "DJ_VIA": "telegram"}


async def librarian(*args):
    """Run the librarian and return what it printed."""
    return await command("librarian", *args)


async def command(program, *args, env=None):
    return (await run(program, *args, env=env))[1]


async def run(program, *args, env=None):
    """Run a program: whether it worked, and what it printed."""
    try:
        process = await asyncio.create_subprocess_exec(
            program, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env
        )
    except FileNotFoundError:
        return False, f"{program} is not installed where the bot runs."
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=600)
    except asyncio.TimeoutError:
        process.kill()
        return False, f"{program} took too long."
    lines = output.decode().splitlines()
    # Not for the phone: notices meant for whoever maintains the setup.
    hidden = ("deprecated", ": warning: could not record")
    return process.returncode == 0, "\n".join(line for line in lines if not any(h in line for h in hidden)).strip()


async def act(update, context, action, *args):
    """Run dj for someone, and record what they pressed and how dj answered."""
    ok, answer = await run("dj", *args, env=acting(update.effective_user))
    record(context, update.effective_user, "pressed", "done" if ok else (answer or "failed"),
           action=action, asked=list(args), answer=answer)
    return answer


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
    text = f"I can't place this one: {folder_of(entry)}\n({entry['tracks']} tracks, tagged as {entry['tagged_as']})"
    if entry["suggestions"]:
        return text + "\nWhich release is it?"
    return text + "\nI found no matching release."


def question_buttons(entry, page=0):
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
    {"text": "💿 Albums", "callback_data": "artists:0"},
    {"text": "📋 Playlists", "callback_data": "playlists"},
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


def artists_of(albums):
    return list(dict.fromkeys(album["artist"] for album in albums))


def artists_view(albums, page):
    artists = artists_of(albums)
    start = page * ARTISTS_PAGE
    rows = [[{"text": artist, "callback_data": f"artist:{start + i}"}]
            for i, artist in enumerate(artists[start:start + ARTISTS_PAGE])]
    navigation = []
    if page > 0:
        navigation.append({"text": "◀ Previous", "callback_data": f"artists:{page - 1}"})
    if start + ARTISTS_PAGE < len(artists):
        navigation.append({"text": "Next ▶", "callback_data": f"artists:{page + 1}"})
    if navigation:
        rows.append(navigation)
    rows.append([BACK_TO_PLAYER])
    return ("Artists" if artists else "The library is empty."), rows


def artist_view(albums, index):
    artist = artists_of(albums)[index]
    rows = [[{"text": album["album"], "callback_data": f"album:{i}"}]
            for i, album in enumerate(albums) if album["artist"] == artist]
    rows.append([{"text": "◀ Back", "callback_data": f"artists:{index // ARTISTS_PAGE}"}])
    return artist, rows


def album_view(albums, index, admin=True):
    """An album's card; checking it (which can remove it) is for admins."""
    album = albums[index]
    artist = artists_of(albums).index(album["artist"])
    back = {"text": "◀ Back", "callback_data": f"artist:{artist}"}
    return name(album), [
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


def square(gray=48, size=320):
    """A plain PNG square: the player's picture when there is no cover."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes([gray]) * 3 * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


NO_COVER = square()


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
        self.uploaded = {}  # album -> Telegram's file id for its cover (or the square)
        self.drawing = {}  # chat id -> lock: one redraw at a time

    async def picture(self):
        """(album, photo): the cover for what plays, as a file id once uploaded."""
        album = name(self.status["album"]) if self.status and self.status["album"] else None
        if album in self.uploaded:
            return album, self.uploaded[album]
        return album, (await cover_image() if album else None) or NO_COVER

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
        album, photo = await self.picture()
        text = player_text(self.status, player["note"])  # the latest, after waiting
        if album != (name(self.status["album"]) if self.status and self.status["album"] else None):
            album, photo = await self.picture()  # the music moved on meanwhile
            text = player_text(self.status, player["note"])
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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    record(context, update.effective_user, "opened player")
    players = context.bot_data["players"]
    chat_id = update.effective_chat.id
    if chat_id in players.messages:  # only one player per chat: the newest
        try:
            await context.bot.delete_message(chat_id, players.messages[chat_id]["message"])
        except BadRequest:
            pass
    await players.create(context.bot, chat_id)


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
    if action == "player":
        await players.show(context.bot, chat_id, message_id)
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
        await browse(("Which playlist?" if buttons else "No playlists found.", buttons + [[BACK_TO_PLAYER]]))
    elif action == "card":
        record(context, user, "browsed", what="playlist", playlist=argument)
        output = await dj("show", argument, "--json")
        try:
            await browse(playlist_card(json.loads(output.splitlines()[-1])))
        except (ValueError, IndexError):
            await browse((output, [[BACK_TO_PLAYER]]))
    elif action in ("pplay", "pshuffle"):
        players.status = None
        note = await act(update, context, action[1:], "play", argument, *(["--shuffle"] if action == "pshuffle" else []))
        await players.show(context.bot, chat_id, message_id, note)
    elif action == "artists":
        if argument == "0" or "albums" not in context.chat_data:
            context.chat_data["albums"] = [json.loads(line) for line in (await dj("albums", "--json")).splitlines()
                                           if line.startswith("{")]
        record(context, user, "browsed", what="albums", page=int(argument))
        await browse(artists_view(context.chat_data["albums"], int(argument)))
    elif action in ("artist", "album", "now", "next", "check"):
        albums = context.chat_data.get("albums")
        if not albums:  # the bot restarted since this message was sent
            await players.show(context.bot, chat_id, message_id)
            return
        index = int(argument)
        if action == "artist":
            record(context, user, "browsed", what="artist", artist=artists_of(albums)[index])
            await browse(artist_view(albums, index))
        elif action == "album":
            record(context, user, "browsed", what="album", album=albums[index])
            await browse(album_view(albums, index, admin=update.effective_user.id in context.bot_data["admins"]))
        elif action == "check":
            album = albums[index]
            await edit(context.bot, chat_id, message_id, f"Checking {name(album)} ...", [])
            output = await librarian("check", album["album"], "--artist", album["artist"], "--json")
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
                                                         "/start shows the player."),
        "good": (f"let in for good by {by}.", "You're in. /start shows the player."),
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
        return (update.callback_query.data or "").startswith(("imp:", "check:", "admit:", "guests:"))
    text = (update.message.text or "") if update.message else ""
    if not text.startswith("/") or len(text) < 2:
        return False
    command = text[1:].split()[0].split("@")[0]  # "/import@the_bot" in a group
    return command in ("import", "guests")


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


def play(shuffle):
    action = "shuffle" if shuffle else "play"

    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
        name = " ".join(context.args)
        if not name:
            buttons = await playlist_buttons(action)
            await reply(update, "Which playlist?" if buttons else "No playlists found.", buttons)
            return
        await reply(update, await act(update, context, action, "play", name, *(["--shuffle"] if shuffle else [])))

    return handler


async def skip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, await act(update, context, "skip", "skip"))


async def queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    album = " ".join(context.args)
    if not album:
        await reply(update, "Which album? For example: /queue OK Computer")
        return
    await reply(update, await act(update, context, "queue", "queue", album))


async def import_music(update: Update, context: ContextTypes.DEFAULT_TYPE):
    asker = context.bot_data["asker"]
    await reply(update, "Let's see what you brought ...")
    asker.importing += 1
    try:
        report = await librarian("import", "--json")
        record(context, update.effective_user, "imported", report=report)
        await reply(update, import_summary(report))
        await asker.check(context.bot, only=update.effective_user.id)
    finally:
        asker.importing -= 1


async def help_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, ADMIN_HELP if update.effective_user.id in context.bot_data["admins"] else HELP)


async def playlist_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    action, _, name = query.data.partition(":")
    await reply(update, await act(update, context, action, "play", name, *(["--shuffle"] if action == "shuffle" else [])))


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
    meanwhile, arguments = decision(entry, action, *rest)
    if meanwhile:
        await query.edit_message_text(meanwhile)
    answer = await librarian(*arguments) or "Done."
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
        CommandHandler("play", play(shuffle=False)),
        CommandHandler("shuffle", play(shuffle=True)),
        CommandHandler("skip", skip),
        CommandHandler("queue", queue),
        CommandHandler("import", import_music),
        CommandHandler("guests", guests_command),
        CommandHandler("start", start),
        CallbackQueryHandler(import_button, pattern=r"^imp:"),
        CallbackQueryHandler(admit_button, pattern=r"^admit:"),
        CallbackQueryHandler(guests_button, pattern=r"^guests:"),
        CallbackQueryHandler(playlist_button, pattern=r"^(play|shuffle):"),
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
