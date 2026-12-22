import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from mutagen.id3 import ID3

from magpie.cues import FRAME, Entry, as_frame, read_entries, read_own_cues, write_cues
from magpie.ffmpeg import ffmpeg
from magpie.marks import Mark
from magpie.work import Failed


@pytest.fixture
def song(tmp_path: Path) -> Path:
    file = tmp_path / "song.mp3"
    command = [ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=2"]
    subprocess.run([*command, "-metadata", "title=Song", str(file)], check=True)
    return file


def test_cues_from_other_programs_stay(song: Path) -> None:
    others = [
        Entry(b"COLOR", b"\0\xff\xff\xff"),
        Entry(b"CUE", bytes.fromhex("00020000 03e8 00 cc0000 0000") + b"Mine\0"),
        Entry(b"BPMLOCK", b"\1"),
    ]
    tags = ID3(song)
    tags.add(as_frame(others))
    tags.save(song)

    moments = [Mark(number, str(number), change=number) for number in range(1, 11)]
    assert write_cues(song, moments) == 7
    entries = read_entries(ID3(song))
    assert entries[:3] == others
    assert [entry.slot for entry in entries[3:]] == [0, 1, 3, 4, 5, 6, 7]
    assert read_own_cues(song) == [4, 5, 6, 7, 8, 9, 10]
    assert ID3(song)["TIT2"].text == ["Song"]

    assert write_cues(song, []) == 0
    assert read_entries(ID3(song)) == others


def test_cue_follows_the_documented_layout(song: Path) -> None:
    write_cues(song, [Mark(12.345, "Drop", change=1)])
    data = ID3(song)[f"GEOB:{FRAME}"].data
    assert data.startswith(b"\1\1AQFDVUUA")
    assert len(data) == 470
    [entry] = read_entries(ID3(song))
    assert entry.data[:6] == struct.pack(">xBI", 0, 12345)
    assert entry.data[7:10] == bytes.fromhex("e58b8b")
    assert entry.data[12:] == b"Drop\0"


def test_unreadable_cues_are_left_alone(song: Path) -> None:
    tags = ID3(song)
    frame = as_frame([])
    frame.data = b"\1\1AQFDVUUAAAAAAA"
    tags.add(frame)
    tags.save(song)
    before = song.read_bytes()
    with pytest.raises(Failed, match="left alone"):
        write_cues(song, [Mark(1, "1", change=1)])
    assert song.read_bytes() == before


def test_song_without_any_tags_can_hold_cues(song: Path) -> None:
    bare = song.with_name("bare.mp3")
    shutil.copy(song, bare)
    ID3(bare).delete(bare)
    write_cues(bare, [Mark(1.5, "1", change=1)])
    assert read_own_cues(bare) == [1.5]
