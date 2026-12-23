"""Music Library: import new music from the incoming folders into beets.

Albums beets matches confidently are imported. The others are skipped and kept
as *pending*, with beets' suggestions, until someone decides what to do.

Everything that changes the library runs the beets command line, so the
user's beets configuration and plugins (e.g. mpdupdate) apply as usual. The
beets Python API is only used to collect suggestions, which writes nothing.
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile


# --- Configuration ------------------------------------------------------------


@dataclass
class Incoming:
    path: Path
    move: bool  # move files into the library, or copy them


def incoming_folders():
    """MUSIC_LIBRARY_INCOMING: folders separated by ':'; append '=move' to move
    instead of copy, e.g. '/home/me/Incoming=move:/mnt/stick'."""
    folders = []
    for entry in os.environ.get("MUSIC_LIBRARY_INCOMING", "").split(":"):
        if not entry:
            continue
        path, _, mode = entry.partition("=")
        folders.append(Incoming(Path(path).expanduser(), mode == "move"))
    return folders


def state_dir():
    if path := os.environ.get("MUSIC_LIBRARY_STATE"):
        return Path(path)
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / "oldaq-music" / "music-library"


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
            continue
        with tempfile.NamedTemporaryFile("r", suffix=".log") as log:
            mode = ["-m"] if incoming.move else ["-c", "-M"]
            result = beet_import("-q", "-i", "-l", log.name, *mode, str(incoming.path))
            if result.returncode != 0:
                errors.append(result.stderr.strip() or f"beet import failed for {incoming.path}")
            for line in log.read().splitlines():
                action, _, paths = line.partition(" ")
                # One line per album; several paths are separated by "; ".
                if action == "skip" and paths:
                    skipped.append(paths.split("; ")[0])
                elif action.startswith("duplicate") and paths:
                    duplicates.append(paths.split("; ")[0])

    library = open_library()
    imported = album_names(library, album_ids(library) - before)
    pending = load_pending()
    new = []
    if skipped:
        for path, (tracks, tagged_as, suggestions) in suggestions_for(library, skipped).items():
            entry = Pending(Pending.id_for(path), path, tracks, tagged_as, suggestions)
            if entry.id not in pending:
                new.append(entry)
            pending[entry.id] = entry
        save_pending(pending)
    return imported, new, duplicates, errors


def resolve(pending_id, release=None, as_is=False):
    """Import a pending album with the chosen release, or as tagged; or drop it
    from the pending list (neither given). Returns a message."""
    pending = load_pending()
    entry = pending.get(pending_id)
    if entry is None:
        raise KeyError(pending_id)
    if release or as_is:
        library = open_library()
        before = album_ids(library)
        move = any(
            Path(entry.path).is_relative_to(i.path) and i.move for i in incoming_folders()
        )
        mode = ["-m"] if move else ["-c", "-M"]
        choice = ["-A"] if as_is else ["-S", release]
        with tempfile.NamedTemporaryFile("r", suffix=".log") as log:
            result = beet_import("-q", "-I", "-l", log.name, *mode, *choice, entry.path,
                                 accept_any_match=True)
            duplicate = any(line.startswith("duplicate") for line in log.read().splitlines())
        library = open_library()
        imported = album_names(library, album_ids(library) - before)
        if not imported and duplicate:
            del pending[pending_id]
            save_pending(pending)
            return False, f"{entry.path} is already in the library; it stays in the incoming folder."
        if not imported:
            output = (result.stderr + result.stdout).splitlines()
            detail = [line for line in output if line.strip() and "deprecated" not in line][-1:]
            return False, f"Could not import {entry.path}" + (f": {detail[0]}" if detail else ".")
        message = f"Imported {', '.join(imported)}"
    else:
        message = f"Skipped {entry.path}; it stays in the incoming folder."
    del pending[pending_id]
    save_pending(pending)
    return True, message


def main(argv=None):
    parser = argparse.ArgumentParser(prog="music-library", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("import", "import new music from the incoming folders"),
                       ("pending", "list albums waiting for a decision")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--json", action="store_true", help="machine-readable output")
    sub = commands.add_parser("resolve", help="decide about a pending album")
    sub.add_argument("id")
    choice = sub.add_mutually_exclusive_group(required=True)
    choice.add_argument("--release", help="import as this release (id of a suggestion)")
    choice.add_argument("--as-is", action="store_true", help="import with the files' own tags")
    choice.add_argument("--skip", action="store_true", help="leave it, forget the question")
    args = parser.parse_args(argv)

    if args.command == "import":
        imported, new, duplicates, errors = import_new()
        if args.json:
            print(json.dumps({"imported": imported, "pending": [asdict(p) for p in new],
                              "duplicates": duplicates, "errors": errors}))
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
        ok, message = resolve(args.id, args.release, args.as_is)
    except KeyError:
        print(f"music-library: no pending album {args.id!r}", file=sys.stderr)
        return 1
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
