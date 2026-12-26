"""A real beets library of tiny albums, for checking and removing.

The librarian runs the beets command line, flac and ffmpeg: the tests use
them too, so what counts as broken is what those tools say.
"""

import os
import shutil
import subprocess

import pytest

from oldaq.music import librarian
from oldaq.music.events.testing import broker, nats  # noqa: F401

SECONDS = 1


def make_track(path, artist, album, number, total=None, seconds=SECONDS):
    path.parent.mkdir(parents=True, exist_ok=True)
    tags = [f"--tag=ARTIST={artist}", f"--tag=ALBUMARTIST={artist}", f"--tag=ALBUM={album}",
            f"--tag=TITLE=Track {number}", f"--tag=TRACKNUMBER={number}"]
    if total:
        tags.append(f"--tag=TRACKTOTAL={total}")
    # Noise, without padding: like real music, the audio fills the file, so
    # damage and cuts hit the audio (silence would leave mostly metadata).
    subprocess.run(
        ["flac", "--silent", "--no-padding", "--force-raw-format", "--endian=little", "--sign=signed",
         "--channels=1", "--bps=16", "--sample-rate=8000", *tags, "-o", str(path), "-"],
        input=os.urandom(2 * 8000 * seconds), check=True,
    )


@pytest.fixture
def beets(tmp_path, monkeypatch, broker):  # events go to the tests' own NATS
    """An empty library; returns (music folder, add_album)."""
    for tool in ("beet", "flac", "ffmpeg"):
        if not shutil.which(tool):
            pytest.skip(f"{tool} is not installed")
    music = tmp_path / "music"
    music.mkdir()
    config = tmp_path / "beets"
    config.mkdir()
    (config / "config.yaml").write_text(f"directory: {music}\nlibrary: {tmp_path / 'library.db'}\nplugins: []\n")
    monkeypatch.setenv("BEETSDIR", str(config))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("LIBRARIAN_STATE", str(tmp_path / "state"))

    def add_album(artist, album, tracks=2, total=None):
        """Make an album in the music folder and add it to the library as tagged."""
        folder = music / artist / album
        for n in range(1, tracks + 1):
            make_track(folder / f"{n:02} Track {n}.flac", artist, album, n, total)
        subprocess.run(["beet", "import", "-q", "-A", "-C", str(folder)], check=True, capture_output=True)
        return folder

    return music, add_album


def albums():
    return sorted(librarian.name_of(a) for a in librarian.open_library().albums())


def break_file(path):
    """Cut a FLAC file short, as an interrupted download does."""
    data = path.read_bytes()
    path.write_bytes(data[: len(data) * 2 // 3])


def damage_file(path):
    """Overwrite the middle of a file with noise, as a bad disk does."""
    data = bytearray(path.read_bytes())
    middle = len(data) // 2
    data[middle:middle + 64] = os.urandom(64)
    path.write_bytes(bytes(data))
