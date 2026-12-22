import re
import subprocess
from io import BytesIO
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from PIL import Image

from magpie.converter import Kind, kind_of
from magpie.editing import (
    Crop,
    Edit,
    Part,
    read_length,
    save_edit,
    save_frame,
    save_parts,
    save_subtitles,
    target_for_song,
)
from magpie.ffmpeg import ffmpeg, read_details, read_sound
from magpie.marks import Mark, read_words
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


def save(file: Path, edit: Edit, target: str = "") -> Path:
    before = file.read_bytes()
    target = target or ("MP4" if kind_of(file) is Kind.VIDEO else target_for_song(file))
    saved = save_edit(file, edit, target, [], lambda _: None, Event())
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
        save_edit(video, Edit(0, 8), "MP4", [], lambda _: None, cancelled)
    assert list(video.parent.iterdir()) == [video]


@pytest.mark.parametrize("volume", [0, 0.5, 1.25])
def test_volume_changes_without_distorting(tmp_path: Path, volume: float) -> None:
    song = make(tmp_path / "loud.wav", "-af", "volume=17.5dB")

    def peak(file: Path) -> float:
        # The limiter needs a moment to settle.
        return np.abs(np.frombuffer(read_sound(file, 44100, 8), np.float32)[44100:]).max()

    before = peak(song)
    assert 0.8 < before < 1
    after = peak(save(song, Edit(0, 8, volume=volume)))
    assert after == pytest.approx(min(before * volume, 0.97), abs=0.02)


def test_part_of_a_video_becomes_a_gif_or_a_song(video: Path) -> None:
    gif = Image.open(save(video, Edit(1, 3), "GIF"))
    assert gif.n_frames == pytest.approx(24, abs=5)
    assert read_length(save(video, Edit(1, 3), "MP3")) == pytest.approx(2, abs=0.1)


def test_album_becomes_tagged_songs(tmp_path: Path) -> None:
    album = make(tmp_path / "Best of.mp3", "-metadata", "artist=Someone")
    parts = [Part("Guest - First", 0, 3), Part("Second", 3, 5), Part("3", 5, 8)]
    folder = save_parts(album, Edit(0, 8), parts, "MP3", lambda _: None, Event())
    assert folder.name == "Best of parts"
    assert {file.stem for file in folder.iterdir()} == {"Guest - First", "Second", "Best of - 3"}
    second = folder / "Second.mp3"
    assert read_length(second) == pytest.approx(2, abs=0.1)
    tags = read_tags(second, ("artist", "title", "album", "tracknumber"))
    assert list(tags.values()) == [["Someone"], ["Second"], ["Best of"], ["2/3"]]
    assert read_tags(folder / "Guest - First.mp3")["artist"] == ["Guest"]


def test_video_parts_keep_their_order(video: Path) -> None:
    parts = [Part("Intro", 0, 2), Part("Main: part", 2, 6)]
    folder = save_parts(video, Edit(0, 8), parts, "MP4", lambda _: None, Event())
    assert sorted(file.name for file in folder.iterdir()) == ["01 Intro.mp4", "02 Main_ part.mp4"]


def test_frame_is_saved_as_shown(video: Path) -> None:
    edit = Edit(0, 8, crop=Crop(0, 0, 0.5, 1), quarter_turns=1)
    frame = save_frame(video, edit, 2.5, lambda _: None, Event())
    assert frame.name == "clip 0m02.5s.png"
    assert Image.open(frame).size == (180, 160)


def test_subtitles_go_into_a_copy_and_come_back(video: Path) -> None:
    lines = [Mark(1, "Hello"), Mark(2.5, "Second")]
    saved = save_subtitles(video, lines, lambda _: None, Event())
    assert [(mark.seconds, mark.end, mark.text) for mark in read_words(saved)] == [
        (1, 2.5, "Hello"),
        (2.5, 8.5, "Second"),
    ]
    assert "Video: h264" in read_details(saved)
