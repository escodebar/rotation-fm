"""Telegram bot: control the music from a phone. Every action runs `dj`."""

import asyncio
import json
import logging
import os
import sys

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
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
ASK_EVERY = 10  # seconds between looks for albums waiting for a decision


async def dj(*args):
    """Run dj and return what it printed."""
    try:
        process = await asyncio.create_subprocess_exec(
            "dj", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
    except FileNotFoundError:
        return "dj is not installed where the bot runs."
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=600)
    except asyncio.TimeoutError:
        process.kill()
        return "dj took too long."
    lines = output.decode().splitlines()
    return "\n".join(line for line in lines if "deprecated" not in line).strip()


async def pending_albums():
    try:
        return {entry["id"]: entry for entry in json.loads(await dj("pending", "--json") or "[]")}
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
    """What an answer to a question does: (message meanwhile, dj's arguments)."""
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
    lines += [f"Problem: {error}" for error in report["errors"]]
    return "\n".join(lines)


class Asker:
    """Asks the allowed users about albums the import couldn't place, also
    when the import was started from the terminal."""

    def __init__(self, users):
        self.users, self.asked = users, set()

    async def check(self, bot):
        pending = await pending_albums()
        for pending_id, entry in pending.items():
            if pending_id not in self.asked:
                for user in self.users:  # a private chat's id is the user's id
                    await bot.send_message(user, question(entry), reply_markup=keyboard(question_buttons(entry)))
                self.asked.add(pending_id)
        self.asked &= set(pending)  # forget the ones decided elsewhere

    async def keep_checking(self, bot):
        while True:
            try:
                await self.check(bot)
            except Exception:
                log.exception("could not check pending albums")
            await asyncio.sleep(ASK_EVERY)


# --- Handlers ------------------------------------------------------------------


def only_for(allowed):
    """Runs before every other handler: strangers only learn their user id."""

    async def guard(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if user is None or user.id in allowed:
            return
        log.warning("ignored user %s (%s)", user.id, user.username)
        if update.message:
            await update.message.reply_text(f"Sorry, I don't know you. Your user id is {user.id}.")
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
        await reply(update, await dj("play", name, *(["--shuffle"] if shuffle else [])))

    return handler


async def skip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, await dj("skip"))


async def queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    album = " ".join(context.args)
    if not album:
        await reply(update, "Which album? For example: /queue OK Computer")
        return
    await reply(update, await dj("queue", album))


async def import_music(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, "Let's see what you brought ...")
    await reply(update, import_summary(await dj("import", "--json")))
    await context.bot_data["asker"].check(context.bot)


async def help_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply(update, HELP)


async def playlist_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    action, _, name = query.data.partition(":")
    await reply(update, await dj("play", name, *(["--shuffle"] if action == "shuffle" else [])))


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
    await query.edit_message_text(await dj(*arguments) or "Done.")


async def log_errors(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.error("could not handle an update", exc_info=context.error)


# --- Setup ---------------------------------------------------------------------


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


def build(token, allowed, api_url="https://api.telegram.org"):
    asker = Asker(sorted(allowed))

    async def post_init(application):
        await application.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS])
        application.create_task(asker.keep_checking(application.bot))
        log.info("waiting for messages")

    application = (
        Application.builder()
        .token(token)
        .base_url(f"{api_url.rstrip('/')}/bot")
        .post_init(post_init)
        .build()
    )
    application.bot_data["asker"] = asker
    application.add_handler(TypeHandler(Update, only_for(allowed)), group=-1)
    application.add_handlers([
        CommandHandler("play", play(shuffle=False)),
        CommandHandler("shuffle", play(shuffle=True)),
        CommandHandler("skip", skip),
        CommandHandler("queue", queue),
        CommandHandler("import", import_music),
        CallbackQueryHandler(import_button, pattern=r"^imp:"),
        CallbackQueryHandler(playlist_button, pattern=r"^(play|shuffle):"),
        MessageHandler(filters.TEXT, help_text),  # anything else, /start included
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
        log.warning("No allowed users: the bot only tells people their user id")
    application = build(token, allowed, os.environ.get("TELEGRAM_API_URL", "https://api.telegram.org"))
    # At boot the network may not be up yet: keep trying to reach Telegram.
    application.run_polling(bootstrap_retries=-1, allowed_updates=["message", "callback_query"])
    return 0
