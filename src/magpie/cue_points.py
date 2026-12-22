from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from magpie.ffmpeg import read_sound
from magpie.marks import ALWAYS_KEPT, Mark
from magpie.tags import whole_bpm
from magpie.tempo import HOP, SAMPLE_RATE, WINDOW, find_tempo, listen, onset_strength
from magpie.work import Failed

LONGEST_SONG_SECONDS = 20 * 60
DEFAULT_TEMPO = 120
HIGHEST_KICK_HERTZ = 120
# The beat may drift a little, so its place is checked again after every few beats.
BEATS_TO_FOLLOW = 32
LARGEST_DRIFT = 0.1

DETAILED_SAMPLE_RATE = 22050
DETAILED_WINDOW, DETAILED_HOP = 2048, 512
BANDS = 8
LOWEST_HERTZ = 40

SHORT_BEATS, LONG_BEATS = 4, 16
PHRASE_BEATS = 16
CHANGES_TO_COMPARE = 10
HALF_PHRASE_WEIGHT, OFF_PHRASE_WEIGHT = 0.8, 0.5
SMALLEST_CLEAR_CHANGE, SMALLEST_CHANGE = 4.0, 2.0
CLEAR_SHARE, SMALLEST_SHARE = 0.5, 0.15

SILENCE = "Silence"
SHARE_THAT_IS_SILENT = 10 ** (-50 / 20)
SILENCE_STEP_SECONDS = 0.05
SHORTEST_SILENCE_SECONDS = 0.5


@dataclass(frozen=True)
class CuePoints:
    marks: list[Mark]
    # How many of them are clear enough to show at first.
    clear: int
    beats: np.ndarray


def find_cue_points(file: Path, default_bpm: float | None = None) -> CuePoints:
    """Finds drops, breakdowns and other places where a song clearly changes."""
    samples = np.frombuffer(
        read_sound(file, DETAILED_SAMPLE_RATE, LONGEST_SONG_SECONDS), dtype=np.float32
    )
    end = end_of_sound(samples)
    beats = find_beats(file, default_bpm)
    beats = beats[beats < end]
    changes = rate_changes(levels_per_beat(samples, beats))
    places = strongest_places(changes)
    needed = max(SMALLEST_CLEAR_CHANGE, large_change(changes) * CLEAR_SHARE)
    clear = sum(changes[place] >= needed for place in places)
    if not clear:
        raise Failed("No clear changes were found in this song.")
    marks = [Mark(round(float(beats[p]), 2), "", change=float(changes[p])) for p in places]
    if len(samples) / DETAILED_SAMPLE_RATE - end >= SHORTEST_SILENCE_SECONDS:
        marks.append(Mark(round(end, 2), SILENCE, change=ALWAYS_KEPT))
        clear += 1
    return CuePoints(marks, clear, beats)


def end_of_sound(samples: np.ndarray) -> float:
    step = int(DETAILED_SAMPLE_RATE * SILENCE_STEP_SECONDS)
    loudness = np.abs(samples[: len(samples) // step * step]).reshape(-1, step).max(axis=1)
    loud = np.flatnonzero(loudness > loudness.max(initial=0) * SHARE_THAT_IS_SILENT)
    return float(loud[-1] + 1) * SILENCE_STEP_SECONDS if len(loud) else 0.0


def find_beats(file: Path, default_bpm: float | None = None) -> np.ndarray:
    """The seconds of every beat, placed on as many low drums as possible."""
    beat = 60 / exact_tempo(file, default_bpm)
    onsets = onset_strength(listen(file, LONGEST_SONG_SECONDS), HIGHEST_KICK_HERTZ)
    seconds = len(onsets) * HOP / SAMPLE_RATE
    beats = np.arange(int(seconds / beat)) * beat
    beats += best_shift(onsets, beats, np.arange(0, beat, HOP / SAMPLE_RATE))
    small_shifts = np.arange(-LARGEST_DRIFT, LARGEST_DRIFT, 0.02) * beat
    for start in range(0, len(beats), BEATS_TO_FOLLOW):
        beats[start:] += best_shift(onsets, beats[start : start + BEATS_TO_FOLLOW], small_shifts)
    # A sound is noticed as soon as it enters the measured window.
    beats += WINDOW / 2 / SAMPLE_RATE
    return beats[(beats >= 0) & (beats < seconds)]


def exact_tempo(file: Path, default_bpm: float | None) -> float:
    """The default BPM, with the decimals it lost when it was rounded down."""
    try:
        heard = find_tempo(file)
    except Failed:
        return default_bpm or DEFAULT_TEMPO
    return heard if not default_bpm or whole_bpm(heard) == default_bpm else default_bpm


def best_shift(onsets: np.ndarray, beats: np.ndarray, shifts: np.ndarray) -> float:
    places = ((beats + shifts[:, None]) * SAMPLE_RATE / HOP).round().astype(int)
    strengths = onsets[places.clip(0, len(onsets) - 1)].sum(axis=1)
    # Without drums every place is as good, and then the beat shouldn't move.
    strengths = strengths * (1 - 0.1 * np.abs(shifts) / np.abs(shifts).max())
    return float(shifts[int(np.argmax(strengths))])


def levels_per_beat(samples: np.ndarray, beats: np.ndarray) -> np.ndarray:
    """The loudness in decibels of each pitch range, for every beat."""
    edges = np.geomspace(LOWEST_HERTZ, DETAILED_SAMPLE_RATE / 2, BANDS + 1)
    pitches = np.fft.rfftfreq(DETAILED_WINDOW, 1 / DETAILED_SAMPLE_RATE)
    bands = [
        (pitches >= low) & (pitches < high) for low, high in zip(edges, edges[1:], strict=False)
    ]
    places = (beats * DETAILED_SAMPLE_RATE).astype(int)
    levels = []
    for start, end in zip(places, places[1:], strict=False):
        sound = samples[start : max(end, start + DETAILED_WINDOW)]
        if len(sound) < DETAILED_WINDOW:
            break
        frames = np.lib.stride_tricks.sliding_window_view(sound, DETAILED_WINDOW)[::DETAILED_HOP]
        power = (np.abs(np.fft.rfft(frames * np.hanning(DETAILED_WINDOW))) ** 2).mean(axis=0)
        levels.append([power[band].sum() for band in bands])
    levels = np.array(levels).reshape(-1, BANDS)
    # Sounds far below the loudest ones don't count as a change.
    return 10 * np.log10(levels + levels.max(initial=0) * 1e-5 + 1e-12)


def rate_changes(levels: np.ndarray) -> np.ndarray:
    """How much the song changes at every beat, mostly counting the ones that start a phrase."""
    changes = np.zeros(len(levels))
    for place in range(SHORT_BEATS, len(levels) - SHORT_BEATS):
        # The short comparison finds the exact beat, the long one ignores passing fills.
        lasting = levels_apart(levels, place, LONG_BEATS, np.median)
        sudden = levels_apart(levels, place, SHORT_BEATS, np.mean)
        changes[place] = lasting + sudden
    beats_into_phrase = (np.arange(len(changes)) - first_phrase(changes)) % PHRASE_BEATS
    weights = np.full(PHRASE_BEATS, OFF_PHRASE_WEIGHT)
    weights[[0, PHRASE_BEATS // 2]] = 1, HALF_PHRASE_WEIGHT
    return changes * weights[beats_into_phrase]


def levels_apart(levels: np.ndarray, place: int, beats: int, typical: Callable) -> float:
    before, after = levels[max(place - beats, 0) : place], levels[place : place + beats]
    return float(np.abs(typical(before, axis=0) - typical(after, axis=0)).mean())


def first_phrase(changes: np.ndarray) -> int:
    """The beat on which phrases start, because music mostly changes there."""
    around = np.lib.stride_tricks.sliding_window_view(np.pad(changes, 3), 7).max(axis=1)
    peaks = np.where(changes == around, changes, 0)
    totals = [
        np.sort(peaks[start::PHRASE_BEATS])[-CHANGES_TO_COMPARE:].sum()
        for start in range(PHRASE_BEATS)
    ]
    return int(np.argmax(totals))


def large_change(changes: np.ndarray) -> float:
    """What a large change is in this song, ignoring extreme ones such as a sudden ending."""
    phrases = [
        changes[start : start + PHRASE_BEATS].max()
        for start in range(0, len(changes), PHRASE_BEATS)
    ]
    return float(sorted(phrases)[-3:][0]) if phrases else 0.0


def strongest_places(changes: np.ndarray) -> list[int]:
    """The largest changes first, at least a phrase apart."""
    needed = max(SMALLEST_CHANGE, large_change(changes) * SMALLEST_SHARE)
    chosen: list[int] = []
    for place in np.argsort(-changes):
        if changes[place] < needed:
            break
        if all(abs(place - other) >= PHRASE_BEATS for other in chosen):
            chosen.append(int(place))
    return chosen
