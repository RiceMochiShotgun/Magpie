import subprocess
from pathlib import Path

import imageio_ffmpeg
import pytest

from magpie.tags import read_name_tags, tags_from_name, write_name_tags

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
    before, streams = read_name_tags(tagged_file), contents(tagged_file)
    assert before == {"title": ["Old"]}

    write_name_tags(tagged_file, tags_from_name("Björk - Jóga - Live"))
    assert read_name_tags(tagged_file) == {"artist": ["Björk"], "title": ["Jóga - Live"]}
    details = subprocess.run([FFMPEG, "-i", tagged_file], capture_output=True).stderr.decode()
    assert "Björk" in details
    assert "Kept" in details
    assert contents(tagged_file) == streams

    write_name_tags(tagged_file, before)
    assert read_name_tags(tagged_file) == before
    assert contents(tagged_file) == streams


@pytest.mark.parametrize("name", ["Song", "Non-stop", " - Song", "Artist - "])
def test_other_names_do_not_fill_in_tags(name: str) -> None:
    assert tags_from_name(name) is None
