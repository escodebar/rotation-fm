"""Librarian: keeps the music library: imports new music, removes broken albums,
keeps beets and the music folder matching.

Albums beets matches confidently are imported. The others are skipped and kept
as *pending*, with beets' suggestions, until someone decides what to do.
Every album imported is checked: one with a track that doesn't play to the end,
or a track missing, is removed and its files deleted.

Everything that changes the library runs the beets command line, so the
user's beets configuration and plugins (e.g. mpdupdate) apply as usual. The
beets Python API is only used to collect suggestions, which writes nothing.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile

from rotation_fm.events import Events


# --- Configuration ------------------------------------------------------------


@dataclass
class Incoming:
    path: Path
    move: bool  # move files into the library, or copy them


def incoming_folders():
    """LIBRARIAN_INCOMING: folders separated by ':'; append '=move' to move
    instead of copy, e.g. '/home/me/Incoming=move:/mnt/stick'."""
    folders = []
    for entry in os.environ.get("LIBRARIAN_INCOMING", "").split(":"):
        if not entry:
            continue
        path, _, mode = entry.partition("=")
        folders.append(Incoming(Path(path).expanduser(), mode == "move"))
    return folders


def state_dir():
    if path := os.environ.get("LIBRARIAN_STATE"):
        return Path(path)
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / "rotation-fm" / "librarian"


# --- Pending albums -------------------------------------------------------------


@dataclass
class Suggestion:
    id: str  # the release id in its metadata source (e.g. MusicBrainz)
    source: str
    artist: str
    album: str
    year: int | None
    country: str | None
    media: str | None
    label: str | None
    tracks: int
    match: int  # beets' similarity, in percent

    def describe(self):
        details = ", ".join(
            str(d) for d in (self.year, self.country, self.media, f"{self.tracks} tracks") if d
        )
        return f"{self.artist} - {self.album} ({details}) {self.match}%"


@dataclass
class Pending:
    id: str
    path: str
    tracks: int
    tagged_as: str  # what the files' own tags say
    suggestions: list = field(default_factory=list)
    in_library: bool = False  # a folder in the music directory no album knows, found tidying up

    @staticmethod
    def id_for(path):
        return hashlib.sha1(os.fsencode(path)).hexdigest()[:8]


def load_pending():
    path = state_dir() / "pending.json"
    if not path.exists():
        return {}
    entries = json.loads(path.read_text())
    return {
        e["id"]: Pending(**{**e, "suggestions": [Suggestion(**s) for s in e["suggestions"]]})
        for e in entries
    }


def save_pending(pending):
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / "pending.json.tmp"
    temporary.write_text(json.dumps([asdict(p) for p in pending.values()], indent=2))
    temporary.replace(directory / "pending.json")


# --- beets ----------------------------------------------------------------------


def beet_import(*args, accept_any_match=False):
    """Run `beet import` (the package puts its own beets on PATH).

    Albums already in the library are always skipped. With accept_any_match,
    quiet mode applies the best candidate whatever its score: used when the
    candidates are limited to the release the user chose.
    """
    settings = "import:\n  duplicate_action: skip\n"
    if accept_any_match:
        settings += "match:\n  strong_rec_thresh: 1.0\n"
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as overlay:
        overlay.write(settings)
        overlay.flush()
        return subprocess.run(
            ["beet", "-c", overlay.name, "import", *args], capture_output=True, text=True
        )


def open_library():
    from beets import config, ui

    config.clear()  # beets keeps its configuration for the whole process
    config.read()
    _, library = ui._setup()  # loads the configured plugins, opens the library
    return library


def album_ids(library):
    return {album.id for album in library.albums()}


def album_names(library, ids):
    return sorted(f"{a.albumartist} - {a.album}" for a in library.albums() if a.id in ids)


def suggestions_for(library, folders):
    """Ask beets for suggestions for each folder, without importing anything."""
    from beets import config
    from beets.importer import Action, ImportSession

    found = {}

    class Suggestions(ImportSession):
        def should_resume(self, path):
            return False

        def choose_match(self, task):
            items = task.items
            first = items[0] if items else None
            found[os.fsdecode(task.paths[0])] = (
                len(items),
                f"{first.albumartist or first.artist} - {first.album}" if first else "",
                [
                    Suggestion(
                        id=m.info.album_id,
                        source=m.info.data_source,
                        artist=m.info.artist,
                        album=m.info.album,
                        year=m.info.year,
                        country=m.info.country,
                        media=m.info.media,
                        label=m.info.label,
                        tracks=len(m.info.tracks),
                        match=round((1 - float(m.distance)) * 100),
                    )
                    for m in task.candidates
                ],
            )
            return Action.SKIP

        def choose_item(self, task):
            return Action.SKIP

    config["import"]["incremental"] = False
    config["import"]["quiet"] = False
    Suggestions(library, None, [os.fsencode(f) for f in folders]).run()
    return found


# --- Checking -------------------------------------------------------------------


def plays_through(path):
    """None if the file decodes from start to end, else why not."""
    if not path.exists():
        return "the file is missing"
    if path.suffix.lower() == ".flac":  # also verifies the checksum FLAC files carry
        command = ["flac", "--test", "--silent", str(path)]
    else:
        command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "null", "-"]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0 or (command[0] == "ffmpeg" and result.stderr.strip()):
        return "doesn't play to the end"  # the decoders' details mean nothing to a listener
    return None


def problems(album):
    """What makes an album useless for counting plays: tracks that don't play
    to the end, or missing ones."""
    items = sorted(album.items(), key=lambda i: (i.disc, i.track))
    found = []
    for item in items:
        path = Path(os.fsdecode(item.path))
        if why := plays_through(path):
            found.append(f"{path.name}: {why}")
    # beets numbers tracks across the whole album, so the track total counts
    # every disc. Without one in the tags, the album isn't judged incomplete.
    total = max((item.tracktotal or 0 for item in items), default=0)
    if total > len(items):
        found.append(f"{total - len(items)} of {total} tracks missing")
    return found


def name_of(album):
    return f"{album.albumartist} - {album.album}"


# --- What it records ------------------------------------------------------------

_events = {}


def record(kind, result="done", **details):
    """Publish one of the librarian's events (never in the way)."""
    names = ("LIBRARIAN_EVENTS", "LIBRARIAN_WHO", "LIBRARIAN_WHO_NAME", "LIBRARIAN_VIA",
             "ROTATION_FM_MQTT", "ROTATION_FM_EVENTS_USER", "ROTATION_FM_EVENTS_PASSWORD_FILE")
    key = (str(state_dir()), *(os.environ.get(n) for n in names))
    if key not in _events:  # one per setting, so it warns once
        _events[key] = Events("librarian", environ={**os.environ, "LIBRARIAN_STATE": str(state_dir())})
    _events[key].record(kind, result, **details)


def identity(album):
    """An album, for the events: matched across databases later."""
    return {"artist": album.albumartist, "album": album.album,
            "musicbrainz_albumid": album.mb_albumid or None, "folder": os.fsdecode(album.path)}


def record_imported(library, ids, source, how, **more):
    for album in library.albums():
        if album.id in ids:
            record("imported", album=identity(album), source=str(source), how=how, **more)


def check(library, albums, when="after import"):
    """Check albums; remove the broken ones and delete their files. Returns
    [{"album", "problems"}] for those removed."""
    removed = []
    for album in albums:
        found = problems(album)
        about = identity(album)
        if when == "on request":
            record("checked", album=about, found=found or "sound")
        if found:
            subprocess.run(["beet", "remove", "--delete", "--force", "--album", f"id:{album.id}"],
                           capture_output=True, text=True, check=True)
            removed.append({"album": name_of(album), "problems": found})
            record("removed", album=about, problems=found, when=when)
    return removed


def simple(name):
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def find_albums(library, title=None, artist=None):
    """All albums, or the one a title (or part of it) names."""
    albums = list(library.albums())
    if title is None:
        return albums
    if artist:
        albums = [a for a in albums if simple(a.albumartist) == simple(artist)]
    exact = [a for a in albums if simple(a.album) == simple(title)]
    found = exact or [a for a in albums if simple(title) in simple(a.album)]
    if not found:
        raise LookupError(f"no album matches {title!r}")
    if len(found) > 1:
        raise LookupError(f"{title!r} matches several albums:\n  " + "\n  ".join(sorted(map(name_of, found))))
    return found


def removed_text(removed):
    return [f"Removed {entry['album']}: " + "; ".join(entry["problems"]) for entry in removed]


# --- Tidying up ------------------------------------------------------------------

MUSIC = {".flac", ".mp3", ".m4a", ".mp4", ".aac", ".alac", ".ogg", ".oga", ".opus", ".wav", ".aif",
         ".aiff", ".ape", ".wv", ".mpc", ".wma", ".dsf", ".dff"}


def is_music(path):
    return path.suffix.lower() in MUSIC


def music_directory(library):
    return Path(os.fsdecode(library.directory))


def known_files(library):
    return {Path(os.fsdecode(item.path)) for item in library.items()}


def remove_entry(album, delete):
    """Remove an album from beets (through its command line, so plugins such as
    mpdupdate apply), deleting its files or not."""
    subprocess.run(["beet", "remove", "--force", *(["--delete"] if delete else []), "--album", f"id:{album.id}"],
                   capture_output=True, text=True, check=True)


def prune(folder, top):
    """Remove empty folders from folder up to (not including) top."""
    while folder != top and folder.is_relative_to(top):
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def tidy_entries(library):
    """Remove the albums that don't match their files; [{"album", "problems"}]."""
    top = music_directory(library)
    albums = sorted(library.albums(), key=lambda a: a.id)
    files = {a.id: [Path(os.fsdecode(i.path)) for i in a.items()] for a in albums}
    users = defaultdict(set)  # file -> the albums still in beets that use it
    for album_id, paths in files.items():
        for path in paths:
            users[path].add(album_id)
    removed = []
    for album in albums:
        paths = files[album.id]
        others = {path: users[path] - {album.id} for path in paths}
        there = [path for path in paths if path.exists()]
        about, album_name = identity(album), name_of(album)  # beets can't say once it's removed
        if not there:
            found = ["every file is missing"]
            remove_entry(album, delete=False)
        elif all(any(o < album.id for o in others[path]) for path in paths):
            found = ["a second entry for the same files"]
            remove_entry(album, delete=False)
        elif len(there) < len(paths):
            found = [f"{path.name}: the file is missing" for path in paths if not path.exists()]
            if not any(others[path] for path in there):
                remove_entry(album, delete=True)
            else:  # never delete what another album still uses
                remove_entry(album, delete=False)
                for path in there:
                    if not others[path]:
                        path.unlink()
                for folder in {path.parent for path in there}:
                    prune(folder, top)
        else:
            continue
        for path in paths:
            users[path].discard(album.id)
        removed.append({"album": album_name, "problems": found})
        record("removed", album=about, problems=found, when="tidying up")
    return removed


def tagged_as(path):
    from mediafile import MediaFile
    try:
        tags = MediaFile(str(path))
        return f"{tags.albumartist or tags.artist} - {tags.album}"
    except Exception:
        return ""


def unknown_folders(library):
    """{folder: [its music files no album knows]} in the music directory."""
    top, known = music_directory(library), known_files(library)
    incoming = [i.path.resolve() for i in incoming_folders()]
    found = {}
    for root, folders, names in os.walk(top):
        root = Path(root)
        folders[:] = sorted(f for f in folders if not f.startswith(".") and (root / f).resolve() not in incoming)
        unknown = sorted(root / n for n in names if is_music(root / n) and root / n not in known)
        if unknown:
            found[root] = unknown
    return found


def tidy():
    """Make beets and the music directory match; returns (albums in beets,
    removed, the folders newly waiting)."""
    removed = tidy_entries(open_library())
    library = open_library()
    pending = load_pending()
    folders = unknown_folders(library)
    found_ids = set()
    new = []
    for folder, unknown in folders.items():
        entry = Pending(Pending.id_for(str(folder)), str(folder), len(unknown), tagged_as(unknown[0]),
                        in_library=True)
        found_ids.add(entry.id)
        if entry.id not in pending:
            new.append(entry)
            record("put on hold", folder=entry.path, tracks=entry.tracks, tagged_as=entry.tagged_as,
                   suggestions=0, in_library=True)
        pending[entry.id] = entry
    for pending_id, entry in list(pending.items()):  # sorted out by hand meanwhile
        if entry.in_library and pending_id not in found_ids:
            del pending[pending_id]
    save_pending(pending)
    if removed:
        tell_mpd()  # beets' mpdupdate does too; once more costs nothing
    return len(library.albums()), removed, new


def delete_folder(entry):
    """Delete a folder's music files no album knows; the folder with whatever
    else it holds, when no music is left in it. Returns how many were deleted."""
    library = open_library()
    top, known = music_directory(library), known_files(library)
    folder = Path(entry.path)
    unknown = [path for path in folder.iterdir() if is_music(path) and path not in known] if folder.is_dir() else []
    for path in unknown:
        path.unlink()
    if folder.is_dir() and not any(is_music(path) for path in folder.rglob("*")):
        shutil.rmtree(folder)
    prune(folder.parent if not folder.exists() else folder, top)
    tell_mpd()
    record("deleted", folder=entry.path, tracks=len(unknown))
    return len(unknown)


def tell_mpd():
    """Have MPD rescan, as beets' mpdupdate does, when the beets configuration
    uses it (beets runs it only when its own database changes)."""
    from beets import config
    try:
        if "mpdupdate" not in config["plugins"].as_str_seq():
            return
        settings = config["mpd"]
        host = settings["host"].as_str() if settings["host"].exists() else os.environ.get("MPD_HOST", "localhost")
        port = settings["port"].get(int) if settings["port"].exists() else int(os.environ.get("MPD_PORT", 6600))
        password = settings["password"].as_str() if settings["password"].exists() else ""
        if host.startswith(("/", "~")):
            connection = socket.socket(socket.AF_UNIX)
            connection.connect(os.path.expanduser(host))
        else:
            connection = socket.create_connection((host, port), timeout=5)
        with connection, connection.makefile("rwb") as stream:
            stream.readline()  # OK MPD <version>
            for command in ([f"password {password}"] if password else []) + ["update", "close"]:
                stream.write(command.encode() + b"\n")
                stream.flush()
                if command != "close":
                    while (line := stream.readline()) and not line.startswith((b"OK", b"ACK")):
                        pass
    except Exception as error:  # the library is tidy anyway; MPD catches up on its next scan
        print(f"librarian: couldn't tell MPD to rescan: {error}", file=sys.stderr)


# --- Commands -------------------------------------------------------------------


def import_new():
    """Import confident matches from all incoming folders; return the names of
    imported albums and the newly pending ones."""
    library = open_library()
    before = album_ids(library)
    skipped, duplicates, errors = [], [], []
    for incoming in incoming_folders():
        if not incoming.path.is_dir():
            errors.append(f"{incoming.path} does not exist")
            record("import failed", errors[-1], folder=str(incoming.path))
            continue
        before_this = album_ids(open_library())
        with tempfile.NamedTemporaryFile("r", suffix=".log") as log:
            mode = ["-m"] if incoming.move else ["-c", "-M"]
            result = beet_import("-q", "-i", "-l", log.name, *mode, str(incoming.path))
            if result.returncode != 0:
                errors.append(result.stderr.strip() or f"beet import failed for {incoming.path}")
                record("import failed", errors[-1], folder=str(incoming.path))
            for line in log.read().splitlines():
                action, _, paths = line.partition(" ")
                # One line per album; several paths are separated by "; ".
                if action == "skip" and paths:
                    skipped.append(paths.split("; ")[0])
                elif action.startswith("duplicate") and paths:
                    duplicates.append(paths.split("; ")[0])
                    record("already there", folder=duplicates[-1])
        now_there = open_library()
        record_imported(now_there, album_ids(now_there) - before_this, incoming.path, "matched")

    library = open_library()
    new_ids = album_ids(library) - before
    removed = check(library, [a for a in library.albums() if a.id in new_ids])
    library = open_library()
    imported = album_names(library, album_ids(library) & new_ids)
    pending = load_pending()
    new = []
    if skipped:
        for path, (tracks, tagged_as, suggestions) in suggestions_for(library, skipped).items():
            entry = Pending(Pending.id_for(path), path, tracks, tagged_as, suggestions)
            if entry.id not in pending:
                new.append(entry)
                record("put on hold", folder=path, tracks=tracks, tagged_as=tagged_as,
                       suggestions=len(suggestions))
            pending[entry.id] = entry
        save_pending(pending)
    return imported, new, duplicates, errors, removed


def resolve(pending_id, release=None, as_is=False, delete=False):
    """Import a pending album with the chosen release, or as tagged; delete a
    folder no album knows; or drop it from the pending list (none given).
    Returns (whether it worked, a message)."""
    pending = load_pending()
    entry = pending.get(pending_id)
    if entry is None:
        raise KeyError(pending_id)
    if delete:
        if not entry.in_library:
            return False, f"--delete is only for folders in the music directory that no album knows; {entry.path} isn't one."
        count = delete_folder(entry)
        message = f"Deleted {Path(entry.path).name} ({count} track{'' if count == 1 else 's'})"
    elif release or as_is:
        library = open_library()
        before = album_ids(library)
        move = any(
            Path(entry.path).is_relative_to(i.path) and i.move for i in incoming_folders()
        )
        mode = ["-C"] if entry.in_library else ["-m"] if move else ["-c", "-M"]  # in the library: stays where it is
        choice = ["-A"] if as_is else ["-S", release]
        with tempfile.NamedTemporaryFile("r", suffix=".log") as log:
            result = beet_import("-q", "-I", "-l", log.name, *mode, *choice, entry.path,
                                 accept_any_match=True)
            duplicate = any(line.startswith("duplicate") for line in log.read().splitlines())
        library = open_library()
        new_ids = album_ids(library) - before
        record_imported(library, new_ids, entry.path, "as tagged" if as_is else "chosen release",
                        **({} if as_is else {"release": release}))
        removed = check(library, [a for a in library.albums() if a.id in new_ids])
        imported = album_names(library, new_ids)
        if removed:
            del pending[pending_id]
            save_pending(pending)
            return False, "\n".join(removed_text(removed))
        if not imported and duplicate:
            del pending[pending_id]
            save_pending(pending)
            record("already there", folder=entry.path)
            return False, f"{entry.path} is already in the library; it stays in the incoming folder."
        if not imported:
            output = (result.stderr + result.stdout).splitlines()
            detail = [line for line in output if line.strip() and "deprecated" not in line][-1:]
            message = f"Could not import {entry.path}" + (f": {detail[0]}" if detail else ".")
            record("import failed", message, folder=entry.path)
            return False, message
        message = f"Imported {', '.join(imported)}"
    else:
        message = f"Skipped {entry.path}; " + ("the next tidy asks again." if entry.in_library
                                                else "it stays in the incoming folder.")
        record("left out", folder=entry.path)
    del pending[pending_id]
    save_pending(pending)
    return True, message


def main(argv=None):
    parser = argparse.ArgumentParser(prog="librarian", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("import", "import new music from the incoming folders"),
                       ("pending", "list albums waiting for a decision")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--json", action="store_true", help="machine-readable output")
    sub = commands.add_parser("check", help="remove albums with a track that doesn't play or is missing")
    sub.add_argument("album", nargs="?", help="album title (or part of it); default: every album")
    sub.add_argument("--artist", help="only this artist's albums")
    sub.add_argument("--json", action="store_true", help="machine-readable output")
    sub = commands.add_parser("tidy", help="make beets and the music folder match one to one")
    sub.add_argument("--json", action="store_true", help="machine-readable output")
    sub = commands.add_parser("resolve", help="decide about a pending album")
    sub.add_argument("id")
    choice = sub.add_mutually_exclusive_group(required=True)
    choice.add_argument("--release", help="import as this release (id of a suggestion)")
    choice.add_argument("--as-is", action="store_true", help="import with the files' own tags")
    choice.add_argument("--delete", action="store_true", help="delete a folder no album knows, found by tidy")
    choice.add_argument("--skip", action="store_true", help="leave it, forget the question")
    args = parser.parse_args(argv)

    if args.command == "tidy":
        count, removed, new = tidy()
        if args.json:
            print(json.dumps({"albums": count, "removed": removed, "pending": [asdict(p) for p in new]}))
            return 0
        if not removed and not new:
            print(f"Tidied up {count} album(s): beets and the music folder match.")
        for line in removed_text(removed):
            print(line)
        if new:
            print(f"{len(new)} folder(s) no album knows, waiting for a decision:")
            for entry in new:
                print(f"  {entry.id}  {entry.path}")
        return 0

    if args.command == "check":
        library = open_library()
        try:
            albums = find_albums(library, args.album, args.artist)
        except LookupError as error:
            print(f"librarian: {error}", file=sys.stderr)
            record("checked", str(error), asked=args.album, artist=args.artist)
            return 1
        removed = check(library, albums, when="on request")
        if args.json:
            print(json.dumps({"checked": len(albums), "removed": removed}))
        elif removed:
            print("\n".join(removed_text(removed)))
        else:
            print(f"Checked {len(albums)} album(s): every track plays to the end.")
        return 0

    if args.command == "import":
        imported, new, duplicates, errors, removed = import_new()
        if args.json:
            print(json.dumps({"imported": imported, "pending": [asdict(p) for p in new],
                              "duplicates": duplicates, "errors": errors, "removed": removed}))
        else:
            print(f"Imported {len(imported)} album(s)" + (":" if imported else "."))
            for name in imported:
                print(f"  {name}")
            if new:
                print(f"{len(new)} album(s) need a decision (no confident match):")
                for entry in new:
                    print(f"  {entry.id}  {entry.path}")
            if duplicates:
                print(f"{len(duplicates)} already in the library (left in the incoming folder):")
                for path in duplicates:
                    print(f"  {path}")
            for line in removed_text(removed):
                print(line)
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
        return 1 if errors else 0

    if args.command == "pending":
        pending = load_pending()
        if args.json:
            print(json.dumps([asdict(p) for p in pending.values()]))
        else:
            for entry in pending.values():
                print(f"{entry.id}  {entry.path}  (tagged as {entry.tagged_as})")
                for number, suggestion in enumerate(entry.suggestions, 1):
                    print(f"    {number}. {suggestion.describe()}  [{suggestion.id}]")
        return 0

    try:
        ok, message = resolve(args.id, args.release, args.as_is, args.delete)
    except KeyError:
        print(f"librarian: no pending album {args.id!r}", file=sys.stderr)
        return 1
    print(message, file=sys.stdout if ok or not args.delete else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
