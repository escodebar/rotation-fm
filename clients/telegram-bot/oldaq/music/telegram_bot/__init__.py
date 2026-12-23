"""Telegram bot: control the music from a phone. Every action runs `dj`."""

from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import logging
import os
import subprocess
import sys
import time

log = logging.getLogger(__name__)

COMMANDS = [
    ("play", "Regenerate a playlist and play it"),
    ("shuffle", "Same, with the albums in random order"),
    ("skip", "Skip to the next album"),
    ("queue", "Play an album after the current one"),
    ("import", "Look for new music in the incoming folders"),
]
HELP = """/play <playlist> regenerates a playlist and plays it.
/shuffle <playlist> does the same with the albums in random order.
Without a playlist name, both show buttons to choose one.
/skip skips to the next album.
/queue <album> plays an album after the current one.
/import looks for new music; I'll ask about albums I can't place."""
PAGE = 5  # suggestions per page


class Telegram:
    def __init__(self, token, api_url):
        self.base = f"{api_url.rstrip('/')}/bot{token}/"

    def call(self, method, params=None, wait=30):
        request = Request(
            self.base + method,
            data=json.dumps(params or {}).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=wait) as response:
                return json.load(response)["result"]
        except HTTPError as error:
            # Don't let the URL (which holds the token) end up in logs.
            raise RuntimeError(f"Telegram {method} failed: {error.code} {error.read()[:200]!r}") from None

    def send(self, chat_id, text, buttons=None):
        params = {"chat_id": chat_id, "text": text or "Done."}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": buttons}
        self.call("sendMessage", params)

    def edit(self, message, text=None, buttons=None):
        """Replace a message's text (dropping its buttons), or only its buttons."""
        where = {"chat_id": message["chat"]["id"], "message_id": message["message_id"]}
        if text is not None:
            self.call("editMessageText", {**where, "text": text})
        else:
            self.call("editMessageReplyMarkup", {**where, "reply_markup": {"inline_keyboard": buttons}})


def dj(*args):
    """Run dj and return what it printed."""
    try:
        result = subprocess.run(["dj", *args], capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
        return "dj is not installed where the bot runs."
    except subprocess.TimeoutExpired:
        return "dj took too long."
    lines = (result.stdout + result.stderr).splitlines()
    return "\n".join(line for line in lines if "deprecated" not in line).strip()


def pending_albums():
    try:
        return {entry["id"]: entry for entry in json.loads(dj("pending", "--json") or "[]")}
    except ValueError:
        log.warning("could not read pending albums")
        return {}


# --- Playlists ---------------------------------------------------------------


def playlist_buttons(action):
    names = [n for n in dj("playlists").splitlines() if n and not n.startswith("dj:")]
    return [[{"text": name, "callback_data": f"{action}:{name}"[:64]}] for name in names]


# --- Pending albums ----------------------------------------------------------


def describe(suggestion):
    details = ", ".join(
        str(d) for d in (suggestion["year"], suggestion["country"], suggestion["media"],
                         f"{suggestion['tracks']} tracks") if d
    )
    return f"{suggestion['artist']} - {suggestion['album']} ({details}) {suggestion['match']}%"


def question(entry):
    folder = entry["path"].rstrip("/").rsplit("/", 1)[-1]
    text = f"I can't place this one: {folder}\n({entry['tracks']} tracks, tagged as {entry['tagged_as']})"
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


class Asker:
    """Asks the allowed users about albums the import couldn't place."""

    def __init__(self, bot, users):
        self.bot, self.users, self.asked = bot, users, set()

    def check(self):
        pending = pending_albums()
        for pending_id, entry in pending.items():
            if pending_id not in self.asked:
                for user in self.users:  # a private chat's id is the user's id
                    self.bot.send(user, question(entry), question_buttons(entry))
                self.asked.add(pending_id)
        self.asked &= set(pending)  # forget the ones decided elsewhere


def handle_import_button(bot, query, data):
    _, pending_id, action, *rest = data.split(":")
    message = query["message"]
    entry = pending_albums().get(pending_id)
    if entry is None:
        bot.edit(message, text="Already decided.")
        return
    if action == "p":
        bot.edit(message, buttons=question_buttons(entry, int(rest[0])))
        return
    folder = entry["path"].rstrip("/").rsplit("/", 1)[-1]
    if action == "s":
        suggestion = entry["suggestions"][int(rest[0])]
        bot.edit(message, text=f"Importing {folder} as {describe(suggestion)} ...")
        bot.edit(message, text=dj("resolve", pending_id, "--release", suggestion["id"]))
    elif action == "asis":
        bot.edit(message, text=f"Importing {folder} as tagged ...")
        bot.edit(message, text=dj("resolve", pending_id, "--as-is"))
    elif action == "skip":
        bot.edit(message, text=dj("resolve", pending_id, "--skip"))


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
    lines += [f"Problem: {error}" for error in report["errors"]]
    return "\n".join(lines)


# --- Messages ----------------------------------------------------------------


def handle_text(bot, asker, chat_id, text):
    command, _, argument = text.strip().partition(" ")
    command = command.split("@")[0].lstrip("/").lower()  # "/play@MyBot" -> "play"
    argument = argument.strip()
    if command in ("play", "shuffle"):
        if not argument:
            buttons = playlist_buttons(command)
            bot.send(chat_id, "Which playlist?" if buttons else "No playlists found.", buttons)
            return
        extra = ["--shuffle"] if command == "shuffle" else []
        bot.send(chat_id, dj("play", argument, *extra))
    elif command == "skip":
        bot.send(chat_id, dj("skip"))
    elif command == "queue":
        if not argument:
            bot.send(chat_id, "Which album? For example: /queue OK Computer")
            return
        bot.send(chat_id, dj("queue", argument))
    elif command == "import":
        bot.send(chat_id, "Let's see what you brought ...")
        bot.send(chat_id, import_summary(dj("import", "--json")))
        asker.check()
    else:
        bot.send(chat_id, HELP)


def handle_button(bot, query):
    bot.call("answerCallbackQuery", {"callback_query_id": query["id"]})
    data = query.get("data", "")
    if data.startswith("imp:"):
        handle_import_button(bot, query, data)
        return
    action, _, name = data.partition(":")
    chat_id = query["message"]["chat"]["id"]
    if action in ("play", "shuffle") and name:
        extra = ["--shuffle"] if action == "shuffle" else []
        bot.send(chat_id, dj("play", name, *extra))


def handle(bot, asker, update, allowed):
    if "callback_query" in update:
        sender, chat_id = update["callback_query"]["from"], None
    elif "message" in update and "text" in update["message"]:
        sender, chat_id = update["message"]["from"], update["message"]["chat"]["id"]
    else:
        return
    if sender["id"] not in allowed:
        log.warning("ignored user %s (%s)", sender["id"], sender.get("username"))
        if chat_id is not None:
            bot.send(chat_id, f"Sorry, I don't know you. Your user id is {sender['id']}.")
        return
    if "callback_query" in update:
        handle_button(bot, update["callback_query"])
    else:
        handle_text(bot, asker, chat_id, update["message"]["text"])


def read_token():
    if path := os.environ.get("TELEGRAM_BOT_TOKEN_FILE"):
        with open(path) as file:
            return file.read().strip()
    return os.environ.get("TELEGRAM_BOT_TOKEN")


def read_allowed_users():
    """User ids from TELEGRAM_ALLOWED_USERS and the file in TELEGRAM_ALLOWED_USERS_FILE."""
    ids = os.environ.get("TELEGRAM_ALLOWED_USERS", "")
    if path := os.environ.get("TELEGRAM_ALLOWED_USERS_FILE"):
        with open(path) as file:
            ids += " " + file.read()
    return {int(u) for u in ids.replace(",", " ").split()}


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    token = read_token()
    if not token:
        sys.exit("telegram-bot: set TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN_FILE (from @BotFather)")
    allowed = read_allowed_users()
    if not allowed:
        log.warning("No allowed users: the bot only tells people their user id")
    bot = Telegram(token, os.environ.get("TELEGRAM_API_URL", "https://api.telegram.org"))
    asker = Asker(bot, sorted(allowed))
    # At boot the network may not be up yet: wait for Telegram instead of failing.
    while True:
        try:
            bot.call("setMyCommands", {"commands": [{"command": c, "description": d} for c, d in COMMANDS]})
            break
        except OSError as error:
            log.warning("can't reach Telegram yet (%s), retrying in 10s", error)
            time.sleep(10)
    log.info("waiting for messages")
    offset = None
    while True:
        try:
            # Long polling: Telegram holds the request up to 50s until there is news.
            params = {"timeout": 50, "allowed_updates": ["message", "callback_query"]}
            if offset:
                params["offset"] = offset
            updates = bot.call("getUpdates", params, wait=60)
        except (OSError, RuntimeError) as error:
            log.warning("%s; retrying in 10s", error)
            time.sleep(10)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            try:
                handle(bot, asker, update, allowed)
            except Exception:
                log.exception("could not handle update %s", update.get("update_id"))
        try:
            asker.check()  # also catches imports started from the terminal
        except Exception:
            log.exception("could not check pending albums")
