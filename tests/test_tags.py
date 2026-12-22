import subprocess
from io import BytesIO
from pathlib import Path

import imageio_ffmpeg
import pytest
from mutagen.mp4 import MP4
from PIL import Image

from magpie.pictures import as_cover
from magpie.tags import (
    NAME_TAGS,
    open_file,
    read_cover,
    read_default_bpm,
    read_tags,
    tags_from_name,
    write_cover,
    write_tags,
)

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(*arguments: object) -> bytes:
    command = [FFMPEG, "-loglevel", "error", *map(str, arguments)]
    return subprocess.run(command, capture_output=True, check=True).stdout


def contents(file: Path) -> bytes:
    """Every stream, including the cover and subtitles, without the tags."""
    return run_ffmpeg("-i", file, "-map", "0", "-c", "copy", "-f", "streamhash", "-")


@pytest.fixture(params=["mp3", "m4a", "opus", "mp4"])
def tagged_file(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    file, words = tmp_path / f"song.{request.param}", tmp_path / "words.srt"
    words.write_text("1\n00:00:00,100 --> 00:00:00,900\nHello\n")
    inputs = ["-f", "lavfi", "-i", "sine=duration=1", "-f", "lavfi", "-i", "testsrc=duration=1"]
    streams = ["-map", "0"]
    if request.param == "mp4":
        inputs += ["-i", words]
        streams += ["-map", "1", "-map", "2", "-c:s", "mov_text", "-pix_fmt", "yuv420p"]
    elif request.param != "opus":
        streams += [
            "-map",
            "1",
            "-frames:v",
            "1",
            "-c:v",
            "mjpeg",
            "-disposition:v",
            "attached_pic",
        ]
    tags = ["-metadata", "title=Old", "-metadata", "album=Kept"]
    run_ffmpeg(*inputs, *streams, *tags, file)
    return file


def test_tags_change_and_come_back_without_touching_the_rest(tagged_file: Path) -> None:
    before, streams = read_tags(tagged_file, NAME_TAGS), contents(tagged_file)
    assert before == {"artist": [], "title": ["Old"]}

    write_tags(tagged_file, tags_from_name("Björk - Jóga - Live"))
    assert read_tags(tagged_file, NAME_TAGS) == {"artist": ["Björk"], "title": ["Jóga - Live"]}
    details = subprocess.run([FFMPEG, "-i", tagged_file], capture_output=True).stderr.decode()
    assert "Björk" in details
    assert "Kept" in details
    assert contents(tagged_file) == streams

    write_tags(tagged_file, before)
    assert read_tags(tagged_file, NAME_TAGS) == before
    assert contents(tagged_file) == streams


def test_every_tag_and_cover_can_be_edited(tagged_file: Path, tmp_path: Path) -> None:
    picture = tmp_path / "cover.png"
    Image.new("RGBA", (1600, 900), "red").save(picture)
    changes = {"album": ["Best of"], "date": ["1999"], "genre": ["House"], "bpm": ["128"]}
    write_tags(tagged_file, changes)
    write_cover(tagged_file, as_cover(picture))

    assert read_tags(tagged_file) == {"artist": [], "title": ["Old"], **changes}
    assert Image.open(BytesIO(read_cover(tagged_file))).size == (1200, 675)
    write_tags(tagged_file, {"genre": []})
    assert read_tags(tagged_file)["genre"] == []


@pytest.mark.parametrize(("bpm", "default"), [("127.6", 127), ("127.95", 128), ("90", 90)])
def test_a_bpm_from_elsewhere_becomes_whole(tagged_file: Path, bpm: str, default: int) -> None:
    song = open_file(tagged_file, easy=True)
    # MP4 files can only hold a whole BPM.
    song["bpm"] = [str(default)] if isinstance(song, MP4) else [bpm]
    song.save()
    assert read_default_bpm(tagged_file) == default


def test_a_chosen_bpm_keeps_its_decimals(tagged_file: Path) -> None:
    write_tags(tagged_file, {"bpm": ["104.5"]})
    assert read_default_bpm(tagged_file) == 104.5
    write_tags(tagged_file, {"bpm": ["99"]})
    assert read_default_bpm(tagged_file) == 99


@pytest.mark.parametrize("name", ["Song", "Non-stop", " - Song", "Artist - "])
def test_other_names_do_not_fill_in_tags(name: str) -> None:
    assert tags_from_name(name) is None
