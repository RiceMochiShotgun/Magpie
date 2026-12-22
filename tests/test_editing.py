import re
import subprocess
from io import BytesIO
from pathlib import Path
from threading import Event

import pytest
from PIL import Image

from magpie.editing import Crop, Edit, read_length, save_edit
from magpie.ffmpeg import ffmpeg, read_details
from magpie.tags import read_cover, read_tags, write_cover, write_tags
from magpie.work import Cancelled, Failed


def make(file: Path, *options: str) -> Path:
    command = [ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=8"]
    subprocess.run([*command, *options, str(file)], check=True)
    return file


@pytest.fixture
def video(tmp_path: Path) -> Path:
    pattern = ["-f", "lavfi", "-i", "testsrc=duration=8:size=320x180:rate=10"]
    return make(tmp_path / "clip.mp4", *pattern, "-pix_fmt", "yuv420p")


def save(file: Path, edit: Edit) -> Path:
    before = file.read_bytes()
    saved = save_edit(file, edit, lambda _: None, Event())
    assert file.read_bytes() == before
    return saved


@pytest.mark.parametrize("speed", [0.25, 0.5, 1, 1.75, 3])
def test_video_is_cut_and_played_at_the_new_speed(video: Path, speed: float) -> None:
    saved = save(video, Edit(2, 6, speed))
    assert saved.name == "clip (edited).mp4"
    assert read_length(saved) == pytest.approx(4 / speed, abs=0.25)
    assert "Audio:" in read_details(saved)


@pytest.mark.parametrize(("turns", "size"), [(0, "160x90"), (1, "90x160"), (2, "160x90")])
def test_video_is_cropped_then_turned(video: Path, turns: int, size: str) -> None:
    saved = save(video, Edit(0, 1, crop=Crop(0.25, 0.25, 0.5, 0.5), quarter_turns=turns))
    assert re.search(rf"Video: h264.* {size}[ ,]", read_details(saved))


@pytest.mark.parametrize("extension", ["mp3", "m4a", "opus", "ogg", "flac"])
@pytest.mark.parametrize("tempo", [1, 1.25])
def test_song_keeps_its_details(tmp_path: Path, extension: str, tempo: float) -> None:
    song = make(tmp_path / f"song.{extension}", "-metadata", "artist=Someone")
    cover = BytesIO()
    Image.new("RGB", (50, 50), "red").save(cover, "JPEG")
    write_cover(song, cover.getvalue())
    write_tags(song, {"bpm": ["100"]})
    song.with_suffix(".lrc").write_text("[00:03.00]Words\n")

    saved = save(song, Edit(2, 7, tempo))
    assert read_length(saved) == pytest.approx(5 / tempo, abs=0.2)
    assert read_tags(saved)["artist"] == ["Someone"]
    assert read_tags(saved)["bpm"] == [str(round(100 * tempo))]
    assert read_cover(saved) == cover.getvalue()
    assert f"{1 / tempo:05.2f}]Words" in saved.with_suffix(".lrc").read_text()


def test_wav_and_unusual_songs_work(tmp_path: Path) -> None:
    assert save(make(tmp_path / "a.wav"), Edit(1, 3, 1.1)).suffix == ".wav"
    assert save(make(tmp_path / "b.wma"), Edit(1, 3)).suffix == ".mp3"


def test_impossible_and_cancelled_edits_leave_nothing(video: Path) -> None:
    with pytest.raises(Failed, match="after the start"):
        save(video, Edit(5, 5))
    cancelled = Event()
    cancelled.set()
    with pytest.raises(Cancelled):
        save_edit(video, Edit(0, 8), lambda _: None, cancelled)
    assert list(video.parent.iterdir()) == [video]
