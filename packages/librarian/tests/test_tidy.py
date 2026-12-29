"""librarian tidy: beets' entries and the music directory match one to one."""

import json
import shutil
import socket
import struct
import threading

import pytest
from conftest import albums, make_track

from rotation_fm import librarian


def tidy(capsys):
    assert librarian.main(["tidy", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def second_entry(folder, files=None):
    """Add another album to beets for files already in the library, as an
    import of the same folder again can leave behind."""
    from beets.library import Item
    library = librarian.open_library()
    paths = files or sorted(folder.glob("*.flac"))
    library.add_album([Item.from_path(str(path)) for path in paths])


def stray_folder(music, artist="Suede", album="Night Thoughts", tracks=2):
    """Music files copied into the music directory by hand: no album knows them."""
    folder = music / artist / album
    for n in range(1, tracks + 1):
        make_track(folder / f"{n:02} Track {n}.flac", artist, album, n)
    (folder / "cover.jpg").write_bytes(b"not really a picture")
    return folder


def test_a_tidy_library_stays_as_it_is(beets, capsys):
    _, add_album = beets
    add_album("Metronomy", "Love Letters")

    assert tidy(capsys) == {"albums": 1, "removed": [], "pending": []}
    assert albums() == ["Metronomy - Love Letters"]


def test_it_says_so_when_everything_matches(beets, capsys):
    _, add_album = beets
    add_album("Metronomy", "Love Letters")

    assert librarian.main(["tidy"]) == 0
    assert capsys.readouterr().out == "Tidied up 1 album(s): beets and the music folder match.\n"


def test_an_album_whose_folder_was_deleted_is_forgotten(beets, capsys):
    _, add_album = beets
    gone = add_album("The Maccabees", "Given To The Wild")
    add_album("Metronomy", "Love Letters")
    shutil.rmtree(gone)

    report = tidy(capsys)

    assert report["removed"] == [{"album": "The Maccabees - Given To The Wild",
                                  "problems": ["every file is missing"]}]
    assert albums() == ["Metronomy - Love Letters"]


def test_a_second_entry_for_the_same_files_is_removed_and_the_files_stay(beets, capsys):
    _, add_album = beets
    folder = add_album("The Maccabees", "Given To The Wild")
    second_entry(folder)
    assert albums() == ["The Maccabees - Given To The Wild"] * 2

    report = tidy(capsys)

    assert report["removed"] == [{"album": "The Maccabees - Given To The Wild",
                                  "problems": ["a second entry for the same files"]}]
    assert albums() == ["The Maccabees - Given To The Wild"]
    assert len(list(folder.glob("*.flac"))) == 2
    [album] = librarian.open_library().albums()
    assert album.id == 1  # the older one stays


def test_an_album_with_a_file_gone_is_removed_and_its_other_files_deleted(beets, capsys):
    _, add_album = beets
    folder = add_album("Metronomy", "Love Letters", tracks=3)
    (folder / "02 Track 2.flac").unlink()

    report = tidy(capsys)

    assert report["removed"] == [{"album": "Metronomy - Love Letters",
                                  "problems": ["02 Track 2.flac: the file is missing"]}]
    assert albums() == []
    assert not folder.exists()


def test_files_another_album_uses_are_never_deleted(beets, capsys):
    _, add_album = beets
    folder = add_album("Metronomy", "Love Letters", tracks=3)
    second_entry(folder, [folder / "01 Track 1.flac", folder / "02 Track 2.flac"])
    (folder / "03 Track 3.flac").unlink()

    report = tidy(capsys)

    assert report["removed"] == [{"album": "Metronomy - Love Letters",
                                  "problems": ["03 Track 3.flac: the file is missing"]}]
    assert albums() == ["Metronomy - Love Letters"]  # the second entry, with its files
    assert sorted(p.name for p in folder.glob("*.flac")) == ["01 Track 1.flac", "02 Track 2.flac"]


def test_a_folder_no_album_knows_waits_for_a_decision(beets, capsys):
    music, add_album = beets
    add_album("Metronomy", "Love Letters")
    folder = stray_folder(music)

    [waiting] = tidy(capsys)["pending"]

    assert (waiting["path"], waiting["tracks"], waiting["tagged_as"], waiting["suggestions"],
            waiting["in_library"]) == (str(folder), 2, "Suede - Night Thoughts", [], True)
    assert list(librarian.load_pending()) == [waiting["id"]]
    assert albums() == ["Metronomy - Love Letters"]  # nothing imported yet
    assert tidy(capsys)["pending"] == []  # asked about once


def test_a_folder_no_album_knows_is_imported_as_tagged_where_it_is(beets, capsys):
    music, _ = beets
    folder = stray_folder(music, "Suede", "Night Thoughts")
    [waiting] = tidy(capsys)["pending"]

    assert librarian.main(["resolve", waiting["id"], "--as-is"]) == 0

    assert capsys.readouterr().out == "Imported Suede - Night Thoughts\n"
    [album] = librarian.open_library().albums()
    assert {str(item.filepath) for item in album.items()} == {str(p) for p in folder.glob("*.flac")}
    assert librarian.load_pending() == {}
    assert tidy(capsys) == {"albums": 1, "removed": [], "pending": []}


def test_a_folder_no_album_knows_is_deleted_with_what_else_it_holds(beets, capsys):
    music, add_album = beets
    add_album("Metronomy", "Love Letters")
    folder = stray_folder(music, "Suede", "Night Thoughts")
    [waiting] = tidy(capsys)["pending"]

    assert librarian.main(["resolve", waiting["id"], "--delete"]) == 0

    assert capsys.readouterr().out == "Deleted Night Thoughts (2 tracks)\n"
    assert not folder.exists()
    assert not folder.parent.exists()  # the artist's folder was left empty
    assert librarian.load_pending() == {}
    assert albums() == ["Metronomy - Love Letters"]


def test_deleting_keeps_the_music_an_album_knows(beets, capsys):
    music, add_album = beets
    folder = add_album("Metronomy", "Love Letters")
    make_track(folder / "Bonus.flac", "Metronomy", "Love Letters", 3)
    [waiting] = tidy(capsys)["pending"]

    assert librarian.main(["resolve", waiting["id"], "--delete"]) == 0

    assert capsys.readouterr().out == "Deleted Love Letters (1 track)\n"
    assert sorted(p.name for p in folder.glob("*.flac")) == ["01 Track 1.flac", "02 Track 2.flac"]
    assert tidy(capsys) == {"albums": 1, "removed": [], "pending": []}


def test_incoming_folders_are_never_deleted(beets, capsys, tmp_path):
    folder = tmp_path / "incoming" / "Night Thoughts"
    make_track(folder / "01 Track 1.flac", "Suede", "Night Thoughts", 1)
    entry = librarian.Pending(librarian.Pending.id_for(str(folder)), str(folder), 1, "Suede - Night Thoughts")
    librarian.save_pending({entry.id: entry})

    assert librarian.main(["resolve", entry.id, "--delete"]) == 1

    assert "only for folders in the music directory" in capsys.readouterr().err
    assert folder.exists()
    assert list(librarian.load_pending()) == [entry.id]


class FakeMPD:
    """Answers like MPD and remembers the commands it was sent.

    Each connection is served on its own: beets connects once per change it
    made, one after the other, without a timeout, and hangs up after
    "close". A client hanging up mustn't stop the others from being answered.
    """

    def __init__(self):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.commands = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            connection, _ = self.server.accept()
            threading.Thread(target=self.answer, args=(connection,), daemon=True).start()

    def answer(self, connection):
        try:
            with connection, connection.makefile("rwb") as stream:
                stream.write(b"OK MPD 0.23.0\n")
                stream.flush()
                for line in stream:
                    command = line.decode().strip()
                    self.commands.append(command)
                    if command == "close":  # MPD hangs up without a word
                        return
                    stream.write(b"updating_db: 1\nOK\n")
                    stream.flush()
        except OSError:  # the client hung up first
            pass


@pytest.fixture
def mpd(beets, tmp_path):
    fake = FakeMPD()
    config = tmp_path / "beets" / "config.yaml"
    config.write_text(config.read_text().replace("plugins: []", "plugins: [mpdupdate]")
                      + f"mpd:\n  host: 127.0.0.1\n  port: {fake.port}\n")
    return fake


def test_the_stand_in_mpd_answers_after_a_client_hung_up_abruptly():
    fake = FakeMPD()
    rude = socket.create_connection(("127.0.0.1", fake.port), timeout=5)
    rude.recv(100)  # the greeting
    rude.sendall(b"update\n")
    rude.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    rude.close()  # a reset, before the answer is read

    polite = socket.create_connection(("127.0.0.1", fake.port), timeout=5)
    assert polite.recv(100).startswith(b"OK MPD")
    polite.close()


def test_mpd_rescans_after_a_folder_is_deleted(beets, mpd, capsys):
    music, _ = beets
    stray_folder(music)
    [waiting] = tidy(capsys)["pending"]

    librarian.main(["resolve", waiting["id"], "--delete"])

    assert "update" in mpd.commands


def test_mpd_rescans_after_an_album_is_forgotten(beets, mpd, capsys):
    _, add_album = beets
    shutil.rmtree(add_album("The Maccabees", "Given To The Wild"))
    mpd.commands.clear()

    tidy(capsys)

    assert "update" in mpd.commands


# --- What it records ----------------------------------------------------------------


def test_tidying_up_records_what_it_removed_put_on_hold_and_deleted(beets, capsys, broker):
    music, add_album = beets
    shutil.rmtree(add_album("The Maccabees", "Given To The Wild"))
    folder = stray_folder(music)
    [waiting] = tidy(capsys)["pending"]
    librarian.main(["resolve", waiting["id"], "--delete"])

    removed, on_hold, deleted = broker.read("librarian")

    assert removed["kind"] == "removed"
    assert (removed["details"]["album"]["album"], removed["details"]["problems"], removed["details"]["when"]) == (
        "Given To The Wild", ["every file is missing"], "tidying up")
    assert on_hold["kind"] == "put on hold"
    assert on_hold["details"] == {"folder": str(folder), "tracks": 2, "tagged_as": "Suede - Night Thoughts",
                                  "suggestions": 0, "in_library": True}
    assert (deleted["kind"], deleted["details"]) == ("deleted", {"folder": str(folder), "tracks": 2})
