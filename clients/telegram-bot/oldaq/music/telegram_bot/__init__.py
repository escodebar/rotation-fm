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
]
HELP = """/play <playlist> regenerates a playlist and plays it.
/shuffle <playlist> does the same with the albums in random order.
Without a playlist name, both show buttons to choose one.
/skip skips to the next album.
/queue <album> plays an album after the current one."""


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


def dj(*args):
    """Run dj and return what it printed."""
    try:
        result = subprocess.run(["dj", *args], capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        return "dj is not installed where the bot runs."
    except subprocess.TimeoutExpired:
        return "dj took too long."
    return (result.stdout + result.stderr).strip()


def playlist_buttons(action):
    names = [n for n in dj("playlists").splitlines() if n and not n.startswith("dj:")]
    return [[{"text": name, "callback_data": f"{action}:{name}"[:64]}] for name in names]


def handle_text(bot, chat_id, text):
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
    else:
        bot.send(chat_id, HELP)


def handle_button(bot, query):
    bot.call("answerCallbackQuery", {"callback_query_id": query["id"]})
    action, _, name = query.get("data", "").partition(":")
    chat_id = query["message"]["chat"]["id"]
    if action in ("play", "shuffle") and name:
        extra = ["--shuffle"] if action == "shuffle" else []
        bot.send(chat_id, dj("play", name, *extra))


def handle(bot, update, allowed):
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
        handle_text(bot, chat_id, update["message"]["text"])


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("telegram-bot: set TELEGRAM_BOT_TOKEN (from @BotFather)")
    allowed = {int(u) for u in os.environ.get("TELEGRAM_ALLOWED_USERS", "").replace(",", " ").split()}
    if not allowed:
        log.warning("TELEGRAM_ALLOWED_USERS is empty: the bot only tells people their user id")
    bot = Telegram(token, os.environ.get("TELEGRAM_API_URL", "https://api.telegram.org"))
    bot.call("setMyCommands", {"commands": [{"command": c, "description": d} for c, d in COMMANDS]})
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
                handle(bot, update, allowed)
            except Exception:
                log.exception("could not handle update %s", update.get("update_id"))
