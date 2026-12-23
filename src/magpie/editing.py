from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event

import numpy as np

from magpie.converter import GIF_PICTURE, MUSIC_CODECS, Kind, kind_of, output_options
from magpie.ffmpeg import length_in_seconds, read_details, read_sound, run_ffmpeg
from magpie.files import SavedFile, move_to_folder, safe_name, unfinished_folder, unused_name
from magpie.loudness import limit_steps
from magpie.lyrics import retime
from magpie.marks import Mark, as_lyrics, as_srt
from magpie.serato import can_hold_cues, write_cues
from magpie.tags import (
    EDITABLE_TAGS,
    SUFFIXES,
    Tags,
    bpm_text,
    copy_cover,
    read_bpm,
    read_tags,
    split_artist,
    write_tags,
)
from magpie.work import Cancelled, Failed, Progress

VIDEO_TARGETS = ("MP4", "GIF", "MP3", "M4A")
WAVE_SAMPLE_RATE = 2000
SLOWEST_ATEMPO = 0.5
HIGHEST_PEAK = 0.97
TURNS = {1: ["transpose=clock"], 2: ["hflip", "vflip"], 3: ["transpose=cclock"]}

Report = Callable[[Progress], None]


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
    volume: float = 1
    bpm: float | None = None
    crop: Crop = Crop()
    quarter_turns: int = 0

    @property
    def seconds(self) -> float:
        return (self.end - self.start) / self.speed


@dataclass(frozen=True)
class Part:
    name: str
    start: float
    end: float


def save_edit(
    source: Path, edit: Edit, target: str, words: list[Mark], report: Report, cancelled: Event
) -> Path:
    name = f"{source.stem} (edited)"
    tags = source_tags(source)
    if bpm := edit.bpm or read_bpm(tags):
        tags["bpm"] = [bpm_text(bpm * edit.speed)]
    saved = save_piece(source, edit, target, name, tags, source.parent, report, cancelled)
    if words and kind_of(saved) is Kind.MUSIC:
        keep_words(saved, words, edit)
    return saved


def keep_words(saved: Path, words: list[Mark], edit: Edit) -> None:
    """Moves the lines and cue points to where they are in the new song."""
    moved = [
        replace(word, seconds=(word.seconds - edit.start) / edit.speed)
        for word in words
        if word.seconds is not None and edit.start <= word.seconds < edit.end
    ]
    SavedFile(saved).lyrics.write_text(as_lyrics(moved), encoding="utf-8")
    if can_hold_cues(saved):
        write_cues(saved, [word for word in moved if word.is_found])


def save_parts(
    source: Path, edit: Edit, parts: list[Part], target: str, report: Report, cancelled: Event
) -> Path:
    """Saves every part as its own file in a new folder."""
    folder = source.parent / unused_name(source.parent, f"{source.stem} parts", "")
    album = source_tags(source)
    for number, part in enumerate(parts, start=1):

        def report_all(progress: Progress, done: int = number - 1) -> None:
            stage = f"Saving {done + 1} of {len(parts)}"
            report(Progress(stage, (done + (progress.fraction or 0)) / len(parts)))

        is_song = target in MUSIC_CODECS
        name = f"{source.stem} - {part.name}" if part.name.isdigit() else part.name
        if not is_song and not part.name.isdigit():
            name = f"{number:02} {name}"
        tags = part_tags(part, number, len(parts), album, source.stem) if is_song else {}
        piece = replace(edit, start=part.start, end=part.end)
        save_piece(source, piece, target, name, tags, folder, report_all, cancelled)
    return folder


def part_tags(part: Part, number: int, count: int, album: Tags, album_name: str) -> Tags:
    artist, title = split_artist(part.name) or ("", part.name)
    return {
        **album,
        "artist": [artist] if artist else album["artist"],
        "title": [title],
        "album": album["title"] or [album_name],
        "tracknumber": [f"{number}/{count}"],
        # Songs on an album rarely share one tempo.
        "bpm": [],
    }


def source_tags(source: Path) -> Tags:
    has_tags = source.suffix.lower() in SUFFIXES
    return read_tags(source) if has_tags else {name: [] for name in EDITABLE_TAGS}


def save_piece(
    source: Path,
    edit: Edit,
    target: str,
    name: str,
    tags: Tags,
    folder: Path,
    report: Report,
    cancelled: Event,
) -> Path:
    if edit.end <= edit.start:
        raise Failed("The end has to come after the start.")
    details = read_details(source)
    options = output_for(edit, source, target, details)
    with unfinished_folder(folder) as unfinished:
        result = Path(unfinished) / f"{safe_name(name) or source.stem}.{target.lower()}"
        cut = ["-ss", f"{edit.start:.3f}", "-t", f"{edit.end - edit.start:.3f}", "-i", str(source)]
        # The chapters of the original wouldn't fit the new length.
        arguments = [*cut, *options, "-map_chapters", "-1", str(result)]
        run_ffmpeg(arguments, edit.seconds, report, cancelled, "Saving")
        if result.suffix in SUFFIXES:
            write_tags(result, tags)
            if source.suffix.lower() in SUFFIXES:
                copy_cover(source, result)
        if cancelled.is_set():
            raise Cancelled
        saved = move_to_folder(result, folder)
    keep_lyrics(source, saved, edit)
    return saved


def keep_lyrics(source: Path, saved: Path, edit: Edit) -> None:
    lyrics, new_lyrics = SavedFile(source).lyrics, SavedFile(saved).lyrics
    is_song = kind_of(saved) is Kind.MUSIC
    if is_song and lyrics.exists() and not new_lyrics.exists():
        words = lyrics.read_text(encoding="utf-8", errors="replace")
        fitted = retime(words, edit.start, edit.end, edit.speed)
        new_lyrics.write_text(fitted, encoding="utf-8")


def target_for_song(source: Path) -> str:
    known = {name.lower(): name for name in MUSIC_CODECS}
    return known.get(source.suffix.lower().removeprefix("."), "MP3")


def output_for(edit: Edit, source: Path, target: str, details: str) -> list[str]:
    if target in MUSIC_CODECS:
        return song_options(edit, source, target)
    if target == "GIF":
        return ["-an", "-vf", ",".join([*picture_steps(edit), GIF_PICTURE])]
    return video_options(edit, details)


def song_options(edit: Edit, source: Path, target: str) -> list[str]:
    options = ["-map", "0:a:0", "-map_metadata", "0"]
    keeps_format = source.suffix.lower() == f".{target.lower()}" and target != "FLAC"
    steps = volume_steps(edit.volume)
    if edit.speed != 1:
        steps.insert(0, f"rubberband=tempo={edit.speed}:pitchq=quality")
    if keeps_format and not steps:
        # Copying is instant and loses no quality.
        return [*options, "-c:a", "copy"]
    return [*options, *sound_filter(steps), "-c:a", *MUSIC_CODECS[target]]


def video_options(edit: Edit, details: str) -> list[str]:
    options = ["-map", "0:v:0", "-map", "0:a:0?", "-vf", ",".join(picture_steps(edit))]
    options += ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
    options += ["-c:a", "aac", "-b:a", "192k"]
    tempo = [] if edit.speed == 1 else tempo_steps(edit.speed)
    options += sound_filter([*tempo, *volume_steps(edit.volume)])
    if edit.speed == 1 and "Subtitle: mov_text" in details:
        options += ["-map", "0:s:0", "-c:s", "mov_text"]
    return options


def picture_steps(edit: Edit) -> list[str]:
    crop = edit.crop
    return [
        # Players need even sizes.
        f"crop=trunc(iw*{crop.width:.5f}/2)*2:trunc(ih*{crop.height:.5f}/2)*2"
        f":iw*{crop.left:.5f}:ih*{crop.top:.5f}",
        *TURNS.get(edit.quarter_turns % 4, []),
        f"setpts=PTS/{edit.speed}",
    ]


def sound_filter(steps: list[str]) -> list[str]:
    return ["-af", ",".join(steps)] if steps else []


def volume_steps(volume: float) -> list[str]:
    if volume == 1:
        return []
    # Loud songs would distort above their original volume without a limit.
    return [f"volume={volume}", *(limit_steps(HIGHEST_PEAK) if volume > 1 else [])]


def tempo_steps(speed: float) -> list[str]:
    if speed >= SLOWEST_ATEMPO:
        return [f"atempo={speed}"]
    return [f"atempo={SLOWEST_ATEMPO}", *tempo_steps(speed / SLOWEST_ATEMPO)]


def save_frame(source: Path, edit: Edit, seconds: float, report: Report, cancelled: Event) -> Path:
    moment = f"{int(seconds // 60)}m{seconds % 60:04.1f}s"
    with unfinished_folder(source.parent) as unfinished:
        result = Path(unfinished) / f"{source.stem} {moment}.png"
        options = ["-ss", f"{seconds:.3f}", "-i", str(source), "-map", "0:v:0", "-frames:v", "1"]
        options += ["-vf", ",".join(picture_steps(replace(edit, speed=1)))]
        run_ffmpeg([*options, str(result)], None, report, cancelled, "Saving")
        if not result.exists():
            raise Failed("There is no picture at this moment.")
        return move_to_folder(result, source.parent)


def save_subtitles(source: Path, marks: list[Mark], report: Report, cancelled: Event) -> Path:
    """Copies a video with these lines as its subtitles."""
    details = read_details(source)
    with unfinished_folder(source.parent) as unfinished:
        subtitles = Path(unfinished) / "subtitles.srt"
        subtitles.write_text(as_srt(marks), encoding="utf-8")
        result = Path(unfinished) / f"{source.stem} (subtitles).mp4"
        options = ["-i", str(source), "-i", str(subtitles)]
        options += [*output_options(source, "MP4", details), "-map", "1:s:0", "-c:s", "mov_text"]
        seconds = length_in_seconds(details)
        run_ffmpeg([*options, str(result)], seconds, report, cancelled, "Saving")
        if source.suffix.lower() in SUFFIXES:
            copy_cover(source, result)
        if cancelled.is_set():
            raise Cancelled
        return move_to_folder(result, source.parent)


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
