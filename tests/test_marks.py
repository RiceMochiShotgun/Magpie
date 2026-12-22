import subprocess
from pathlib import Path

import numpy as np
import pytest
from test_songs import RATE, write_sound

from magpie.cue_points import SILENCE, find_beats, find_cue_points
from magpie.ffmpeg import ffmpeg
from magpie.marks import (
    Mark,
    as_lyrics,
    as_srt,
    in_order,
    numbered,
    parse_clock,
    parse_lines,
    precise_clock,
    read_chapters,
    read_words,
)
from magpie.work import Failed


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("0:00 Someone - First", Mark(0, "Someone - First")),
        ("2. Second - 03:21", Mark(201, "Second")),
        ("[1:02:03] Third", Mark(3723, "Third")),
        ("[00:12.50]Timed lyrics", Mark(12.5, "Timed lyrics")),
        ("24K Magic (12:30)", Mark(750, "24K Magic")),
        ("Only words", Mark(None, "Only words")),
    ],
)
def test_pasted_lines_are_understood(line: str, expected: Mark) -> None:
    assert parse_lines(f"[ar:Someone]\n\n{line}\n") == [expected]


def test_repeated_lyrics_become_separate_lines() -> None:
    assert [mark.seconds for mark in parse_lines("[00:05.00][01:00.00]Chorus")] == [5, 60]


@pytest.mark.parametrize("seconds", [0, 59.9, 61.5, 3723.4])
def test_clock_can_be_read_back(seconds: float) -> None:
    assert parse_clock(precise_clock(seconds)) == seconds


def test_unnamed_parts_follow_their_order() -> None:
    marks = numbered([Mark(9, "1"), Mark(0, ""), Mark(5, "Chorus")])
    assert [mark.text for mark in marks] == ["1", "Chorus", "3"]


def test_lines_are_written_in_both_formats() -> None:
    marks = [Mark(70, "Last", end=71), Mark(1.5, "First"), Mark(4, "Second")]
    assert as_lyrics(marks) == "[00:01.50]First\n[00:04.00]Second\n[01:10.00]Last\n"
    srt = as_srt(marks)
    assert "00:00:01,500 --> 00:00:04,000\nFirst" in srt
    assert "00:00:04,000 --> 00:00:10,000\nSecond" in srt
    assert "00:01:10,000 --> 00:01:11,000\nLast" in srt


def test_chapters_are_read_from_a_file(tmp_path: Path) -> None:
    details = ";FFMETADATA1\n"
    for start, end, title in (
        (0, 2000, "title=Intro"),
        (2000, 4000, "title=Middle"),
        (4000, 6000, "title=End"),
    ):
        details += f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={start}\nEND={end}\n{title}\n"
    (tmp_path / "chapters.txt").write_text(details)
    video = tmp_path / "video.mp4"
    command = [ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=6:size=64x36"]
    command += ["-i", str(tmp_path / "chapters.txt"), "-map_metadata", "1", str(video)]
    subprocess.run(command, check=True)
    marks = read_chapters(video)
    assert [(mark.seconds, mark.text) for mark in marks] == [
        (0, "Intro"),
        (2, "Middle"),
        (4, "End"),
    ]
    assert read_words(video) == []


def test_cue_points_are_found_on_the_beat(tmp_path: Path) -> None:
    beat = 0.5
    time = np.arange(int(RATE * beat)) / RATE
    kick = np.sin(2 * np.pi * 60 * time) * np.exp(-time * 25)
    bass = 0.5 * np.sign(np.sin(2 * np.pi * 110 * time))
    quiet = np.concatenate([np.zeros(RATE // 5), np.tile(kick, 32)])
    song = np.concatenate([quiet, np.tile(kick + bass, 32), np.tile(kick, 32), np.zeros(RATE)])
    file = write_sound(tmp_path / "song.wav", song / np.abs(song).max())
    marks = in_order(find_cue_points(file).marks)
    assert [mark.seconds for mark in marks] == pytest.approx([16.2, 32.2, 47.95], abs=0.06)
    # The last drum fades out just before its beat is over.
    assert [mark.text for mark in marks] == ["", "", SILENCE]
    # A slower default BPM means fewer beats, still on the drums.
    assert np.diff(find_beats(file, 60)) == pytest.approx(1, abs=0.06)


def test_song_without_changes_has_no_cue_points(tmp_path: Path) -> None:
    noise = np.random.default_rng(1).normal(size=RATE * 40) / 8
    with pytest.raises(Failed, match="No clear changes"):
        find_cue_points(write_sound(tmp_path / "noise.wav", noise))
