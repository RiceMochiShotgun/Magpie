from collections.abc import Callable, Collection
from enum import StrEnum
from pathlib import Path
from threading import Event

from magpie.cue_points import find_cue_points
from magpie.files import SavedFile
from magpie.lyrics import find_lyrics, retime
from magpie.marks import as_lyrics, read_word_file, with_numbered_cue_points
from magpie.serato import can_hold_cues, write_cues
from magpie.tags import (
    NAME_TAGS,
    bpm_text,
    read_default_bpm,
    read_seconds,
    read_tags,
    whole_bpm,
    write_tags,
)
from magpie.tempo import find_tempo
from magpie.work import Progress


class Step(StrEnum):
    LOUDNESS = "Same loudness"
    BPM = "Find BPM"
    LYRICS = "Find lyrics"
    CUE_POINTS = "Find cue points"


def finish_song(
    song: SavedFile,
    steps: Collection[Step],
    whole_seconds: float | None,
    part: tuple[float, float] | None,
    report: Callable[[Progress], None],
    cancelled: Event,
) -> list[str]:
    """Adds what can be found to a new song, and describes it."""
    added = []
    # Cue points are placed on beats, so the BPM has to come first.
    for step, stage, add in (
        (Step.BPM, "Finding the BPM", lambda: add_bpm(song.path)),
        (Step.LYRICS, "Finding lyrics", lambda: add_lyrics(song, whole_seconds, part)),
        (Step.CUE_POINTS, "Finding cue points", lambda: add_cue_points(song)),
    ):
        if step in steps and not cancelled.is_set():
            report(Progress(stage))
            try:
                added.append(add())
            except Exception:
                # The song itself is saved and fine, so none of these may fail the download.
                continue
    return added


def add_bpm(song: Path) -> str:
    bpm = bpm_text(whole_bpm(find_tempo(song)))
    write_tags(song, {"bpm": [bpm]})
    return f"{bpm} BPM"


def add_lyrics(
    song: SavedFile, whole_seconds: float | None, part: tuple[float, float] | None
) -> str:
    if not song.lyrics.exists():
        artist, title = (" ".join(value) for value in read_tags(song.path, NAME_TAGS).values())
        lyrics = find_lyrics(artist, title, whole_seconds or read_seconds(song.path))
        if part:
            lyrics = retime(lyrics, *part, speed=1)
        song.lyrics.write_text(lyrics, encoding="utf-8")
    return "lyrics"


def add_cue_points(song: SavedFile) -> str:
    found = find_cue_points(song.path, read_default_bpm(song.path))
    cues = sorted(found.marks, key=lambda cue: -cue.change)[: found.clear]
    lines = read_word_file(song.lyrics) if song.lyrics.exists() else []
    timed = [line for line in lines if line.seconds is not None]
    marks = with_numbered_cue_points([*timed, *cues])
    song.lyrics.write_text(as_lyrics(marks), encoding="utf-8")
    if can_hold_cues(song.path):
        write_cues(song.path, [mark for mark in marks if mark.is_found])
    return "1 cue point" if len(cues) == 1 else f"{len(cues)} cue points"
