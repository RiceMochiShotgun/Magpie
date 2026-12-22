from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import numpy as np

from magpie.converter import MUSIC_CODECS, Kind, kind_of
from magpie.ffmpeg import length_in_seconds, read_details, read_sound, run_ffmpeg
from magpie.files import SavedFile, move_to_folder, unfinished_folder
from magpie.lyrics import retime
from magpie.tags import SUFFIXES, bpm_text, read_bpm, read_cover, read_tags, write_cover, write_tags
from magpie.work import Cancelled, Failed, Progress

WAVE_SAMPLE_RATE = 2000
SLOWEST_ATEMPO = 0.5
TURNS = {1: ["transpose=clock"], 2: ["hflip", "vflip"], 3: ["transpose=cclock"]}


@dataclass(frozen=True)
class Crop:
    """The part to keep, as fractions of the whole picture."""

    left: float = 0
    top: float = 0
    width: float = 1
    height: float = 1


@dataclass(frozen=True)
class Edit:
    start: float
    end: float
    speed: float = 1
    crop: Crop = Crop()
    quarter_turns: int = 0

    @property
    def seconds(self) -> float:
        return (self.end - self.start) / self.speed


def save_edit(
    source: Path, edit: Edit, on_progress: Callable[[Progress], None], cancelled: Event
) -> Path:
    if edit.end <= edit.start:
        raise Failed("The end has to come after the start.")
    details = read_details(source)
    is_video = kind_of(source) is Kind.VIDEO
    suffix = ".mp4" if is_video else song_suffix(source)
    options = video_options(edit, details) if is_video else song_options(edit, source, details)
    with unfinished_folder(source.parent) as unfinished:
        result = Path(unfinished) / f"{source.stem} (edited){suffix}"
        cut = ["-ss", f"{edit.start:.3f}", "-t", f"{edit.end - edit.start:.3f}", "-i", str(source)]
        run_ffmpeg([*cut, *options, str(result)], edit.seconds, on_progress, cancelled, "Saving")
        if not is_video:
            keep_song_details(source, result, edit.speed)
        if cancelled.is_set():
            raise Cancelled
        saved = move_to_folder(result, source.parent)
    lyrics, new_lyrics = SavedFile(source).lyrics, SavedFile(saved).lyrics
    if not is_video and lyrics.exists() and not new_lyrics.exists():
        words = lyrics.read_text(encoding="utf-8", errors="replace")
        fitted = retime(words, edit.start, edit.end, edit.speed)
        new_lyrics.write_text(fitted, encoding="utf-8")
    return saved


def song_suffix(source: Path) -> str:
    known = [f".{name.lower()}" for name in MUSIC_CODECS]
    return source.suffix.lower() if source.suffix.lower() in known else ".mp3"


def song_options(edit: Edit, source: Path, details: str) -> list[str]:
    options = ["-map", "0:a:0", "-map_metadata", "0"]
    suffix = song_suffix(source)
    if edit.speed == 1 and suffix == source.suffix.lower() and suffix != ".flac":
        # Copying is instant and loses no quality.
        return [*options, "-c:a", "copy"]
    codec = next(codec for name, codec in MUSIC_CODECS.items() if f".{name.lower()}" == suffix)
    tempo = [] if edit.speed == 1 else ["-af", f"rubberband=tempo={edit.speed}:pitchq=quality"]
    return [*options, *tempo, "-c:a", *codec]


def keep_song_details(source: Path, result: Path, speed: float) -> None:
    if source.suffix.lower() not in SUFFIXES or result.suffix not in SUFFIXES:
        return
    tags = read_tags(source)
    if bpm := read_bpm(tags):
        tags["bpm"] = [bpm_text(bpm * speed)]
    write_tags(result, tags)
    if cover := read_cover(source):
        write_cover(result, cover)


def video_options(edit: Edit, details: str) -> list[str]:
    crop = edit.crop
    picture = [
        # Players need even sizes.
        f"crop=trunc(iw*{crop.width:.5f}/2)*2:trunc(ih*{crop.height:.5f}/2)*2"
        f":iw*{crop.left:.5f}:ih*{crop.top:.5f}",
        *TURNS.get(edit.quarter_turns % 4, []),
        f"setpts=PTS/{edit.speed}",
    ]
    options = ["-map", "0:v:0", "-map", "0:a:0?", "-vf", ",".join(picture)]
    options += ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
    options += ["-c:a", "aac", "-b:a", "192k"]
    if edit.speed != 1:
        options += ["-af", ",".join(tempo_steps(edit.speed))]
    elif "Subtitle: mov_text" in details:
        options += ["-map", "0:s", "-c:s", "mov_text"]
    return options


def tempo_steps(speed: float) -> list[str]:
    if speed >= SLOWEST_ATEMPO:
        return [f"atempo={speed}"]
    return [f"atempo={SLOWEST_ATEMPO}", *tempo_steps(speed / SLOWEST_ATEMPO)]


def read_length(file: Path) -> float:
    seconds = length_in_seconds(read_details(file))
    if not seconds:
        raise Failed("This file can't be read.")
    return seconds


def read_wave(file: Path, seconds: float, columns: int) -> np.ndarray:
    """How loud each part of the file is, from 0 to 1."""
    samples = np.frombuffer(read_sound(file, WAVE_SAMPLE_RATE, seconds), dtype=np.float32)
    per_column = len(samples) // columns
    if not per_column:
        return np.zeros(columns)
    peaks = np.abs(samples[: per_column * columns]).reshape(columns, per_column).max(axis=1)
    return peaks / max(peaks.max(), 1e-6)
