from collections.abc import Callable
from pathlib import Path

import numpy as np

from magpie.marks import Mark
from magpie.tempo import HOP, SAMPLE_RATE, WINDOW, find_tempo, listen, onset_strength
from magpie.work import Failed

LONGEST_SONG_SECONDS = 20 * 60
BANDS = 7
LOWEST_HERTZ = 40
HIGHEST_KICK_HERTZ = 120
SHORT_BEATS, LONG_BEATS = 4, 16
BEATS_BETWEEN_MOMENTS = 16
SMALLEST_CHANGE = 4.0
SMALLEST_SHARE_OF_LARGEST = 0.25
DEFAULT_TEMPO = 120


def find_moments(file: Path) -> list[Mark]:
    """Finds drops, breakdowns and other places where a song clearly changes."""
    try:
        beat = 60 / find_tempo(file)
    except Failed:
        beat = 60 / DEFAULT_TEMPO
    samples = listen(file, LONGEST_SONG_SECONDS)
    first = first_beat(samples, beat)
    levels = levels_per_beat(samples, first, beat)
    changes = largest_changes(levels)
    if not changes:
        raise Failed("No clear changes were found in this song.")
    return [
        Mark(round(first + place * beat, 2), str(number), change=change)
        for number, (place, change) in enumerate(changes, start=1)
    ]


def first_beat(samples: np.ndarray, beat: float) -> float:
    """Shifts a grid of beats until it lands on as many low drums as possible."""
    onsets = onset_strength(samples, HIGHEST_KICK_HERTZ)
    beats = np.arange(int(len(samples) / SAMPLE_RATE / beat) - 1) * beat
    offsets = np.arange(0, beat, HOP / SAMPLE_RATE)
    places = ((beats + offsets[:, None]) * SAMPLE_RATE / HOP).astype(int)
    strongest = offsets[int(np.argmax(onsets[places].sum(axis=1)))]
    # A sound is noticed as soon as it enters the measured window.
    return float(strongest + WINDOW / 2 / SAMPLE_RATE)


def levels_per_beat(samples: np.ndarray, first: float, beat: float) -> np.ndarray:
    """The loudness in decibels of each pitch range, for every beat."""
    edges = np.geomspace(LOWEST_HERTZ, SAMPLE_RATE / 2, BANDS + 1)
    pitches = np.fft.rfftfreq(WINDOW * 2, 1 / SAMPLE_RATE)
    bands = [
        (pitches >= low) & (pitches < high) for low, high in zip(edges, edges[1:], strict=False)
    ]
    size = int(beat * SAMPLE_RATE)
    starts = (
        first + np.arange(int((len(samples) / SAMPLE_RATE - first) / beat)) * beat
    ) * SAMPLE_RATE
    levels = []
    for start in starts.astype(int):
        sound = samples[start : start + size]
        frames = np.lib.stride_tricks.sliding_window_view(sound, WINDOW * 2)[::WINDOW]
        power = (np.abs(np.fft.rfft(frames * np.hanning(WINDOW * 2))) ** 2).mean(axis=0)
        levels.append([power[band].sum() for band in bands])
    levels = np.array(levels)
    # Sounds far below the loudest ones don't count as a change.
    return 10 * np.log10(levels + levels.max() * 1e-5)


def largest_changes(levels: np.ndarray) -> list[tuple[int, float]]:
    changes = np.zeros(len(levels))
    for place in range(SHORT_BEATS, len(levels) - SHORT_BEATS):
        # The short comparison finds the exact beat, the long one ignores passing fills.
        lasting = levels_apart(levels, place, LONG_BEATS, np.median)
        sudden = levels_apart(levels, place, SHORT_BEATS, np.mean)
        changes[place] = lasting + sudden
    needed = max(SMALLEST_CHANGE, changes.max(initial=0) * SMALLEST_SHARE_OF_LARGEST)
    chosen: list[int] = []
    for place in np.argsort(-changes):
        if changes[place] < needed:
            break
        if all(abs(place - other) >= BEATS_BETWEEN_MOMENTS for other in chosen):
            chosen.append(int(place))
    return [(place, float(changes[place])) for place in sorted(chosen)]


def levels_apart(levels: np.ndarray, place: int, beats: int, typical: Callable) -> float:
    before, after = levels[max(place - beats, 0) : place], levels[place : place + beats]
    return float(np.abs(typical(before, axis=0) - typical(after, axis=0)).mean())
