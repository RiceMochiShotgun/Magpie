from pathlib import Path

import numpy as np

from magpie.ffmpeg import read_sound
from magpie.work import Failed

SAMPLE_RATE = 11025
HOP = 64
WINDOW = 512
SECONDS_TO_LISTEN = 150
SHORTEST_SECONDS = 5
SLOWEST, FASTEST = 60, 200
FEWEST_TAPS = 4
LONGEST_PAUSE_SECONDS = 2
TYPICAL_TEMPO = 105
TEMPO_SPREAD = 0.7


def find_tempo(file: Path) -> float:
    onsets = onset_strength(listen(file))
    rate = SAMPLE_RATE / HOP
    rough = np.arange(SLOWEST, FASTEST, 0.25)
    scores = [score(onsets, rate, tempo) * preference(tempo) for tempo in rough]
    best = rough[int(np.argmax(scores))]
    fine = np.arange(best - 0.5, best + 0.5, 0.01)
    precise = fine[int(np.argmax([score(onsets, rate, tempo) for tempo in fine]))]
    # Most music is made at a whole tempo, so tiny differences are measuring errors.
    return float(round(precise) if abs(precise - round(precise)) < 0.08 else round(precise, 1))


def listen(file: Path) -> np.ndarray:
    samples = np.frombuffer(read_sound(file, SAMPLE_RATE, SECONDS_TO_LISTEN), dtype=np.float32)
    if len(samples) < SHORTEST_SECONDS * SAMPLE_RATE or not np.any(samples):
        raise Failed("There isn't enough sound to find the BPM.")
    return samples


def onset_strength(samples: np.ndarray) -> np.ndarray:
    """How much louder each moment is than the one before, summed over all pitches."""
    frames = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    loudness = np.log1p(100 * np.abs(np.fft.rfft(frames * np.hanning(WINDOW), axis=1)))
    rises = np.maximum(np.diff(loudness, axis=0), 0).sum(axis=1)
    half_second = SAMPLE_RATE // HOP // 2
    average = np.convolve(rises, np.ones(half_second) / half_second, mode="same")
    return np.maximum(rises - average, 0)


# Real beats usually show up at double and half speed too.
def score(onsets: np.ndarray, rate: float, tempo: float) -> float:
    return pulse(onsets, rate, tempo) + 0.5 * (
        pulse(onsets, rate, tempo * 2) + pulse(onsets, rate, tempo / 2)
    )


def pulse(onsets: np.ndarray, rate: float, tempo: float) -> float:
    turns = np.arange(len(onsets)) * (tempo / 60 / rate)
    return float(abs(np.dot(onsets, np.exp(-2j * np.pi * turns))))


def preference(tempo: float) -> float:
    return float(np.exp(-0.5 * (np.log2(tempo / TYPICAL_TEMPO) / TEMPO_SPREAD) ** 2))


class TapTempo:
    """Works out a tempo from someone tapping along."""

    def __init__(self) -> None:
        self.taps: list[float] = []

    def tap(self, now: float) -> int | None:
        if self.taps and now - self.taps[-1] > LONGEST_PAUSE_SECONDS:
            self.taps = []
        self.taps.append(now)
        if len(self.taps) < FEWEST_TAPS:
            return None
        return round(60 * (len(self.taps) - 1) / (self.taps[-1] - self.taps[0]))
