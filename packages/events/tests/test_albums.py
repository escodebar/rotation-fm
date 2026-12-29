"""The tiny albums every component's tests make."""

import shutil
import subprocess

import pytest

from rotation_fm.events.testing import album, png, track

pytestmark = pytest.mark.skipif(not shutil.which("metaflac"), reason="flac is not installed")


def tags(path):
    out = subprocess.run(["metaflac", "--export-tags-to=-", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


def test_an_album_is_tagged_tracks_in_its_folder(tmp_path):
    paths = album(tmp_path, "Metronomy", "Love Letters", 3, total=3)
    assert [p.relative_to(tmp_path).as_posix() for p in paths] == [
        "Metronomy/Love Letters/01 Track 1.flac",
        "Metronomy/Love Letters/02 Track 2.flac",
        "Metronomy/Love Letters/03 Track 3.flac"]
    assert tags(paths[1]) == {"ARTIST": "Metronomy", "ALBUMARTIST": "Metronomy", "ALBUM": "Love Letters",
                              "TITLE": "Track 2", "TRACKNUMBER": "2", "TRACKTOTAL": "3"}


def test_tracks_last_as_long_as_asked(tmp_path):
    path = track(tmp_path / "a.flac", "A", "B", 1, seconds=2)
    samples = subprocess.run(["metaflac", "--show-total-samples", str(path)],
                             capture_output=True, text=True, check=True).stdout
    assert int(samples) == 2 * 8000


def test_noise_fills_the_file_and_silence_does_not(tmp_path):
    def padding(path):
        return subprocess.run(["metaflac", "--list", "--block-type=PADDING", str(path)],
                              capture_output=True, text=True, check=True).stdout
    silent = track(tmp_path / "silent.flac", "A", "B", 1)
    noisy = track(tmp_path / "noisy.flac", "A", "B", 1, noise=True)
    assert padding(silent)  # mostly metadata and padding
    assert not padding(noisy)  # the audio, to the end of the file
    assert noisy.stat().st_size > 2 * 8000  # barely compressed


def test_covers_in_the_folder_or_in_the_files(tmp_path):
    red, blue = png(200, 0, 0), png(0, 0, 200)
    album(tmp_path, "Metronomy", "Love Letters", 1, cover=red)
    [path] = album(tmp_path, "Suede", "Night Thoughts", 1, embedded=blue)
    assert (tmp_path / "Metronomy" / "Love Letters" / "cover.png").read_bytes() == red
    exported = tmp_path / "exported.png"
    subprocess.run(["metaflac", f"--export-picture-to={exported}", str(path)], check=True)
    assert exported.read_bytes() == blue
    assert sorted(p.name for p in path.parent.iterdir()) == ["01 Track 1.flac"]  # nothing left behind
