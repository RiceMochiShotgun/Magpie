from pathlib import Path

import numpy as np

from magpie.ffmpeg import read_sound
from magpie.work import Failed

SAMPLE_RATE = 11025
HOP = 64
WINDOW = 512
# Fine enough to tell tempos apart by a hundredth.
SPECTRUM_SIZE = 2**21
SECONDS_TO_LISTEN = 150
SHORTEST_SECONDS = 5
SLOWEST, FASTEST = 60, 200
FEWEST_TAPS = 4
LONGEST_PAUSE_SECONDS = 2
TYPICAL_TEMPO = 105
TEMPO_SPREAD = 0.7


def find_tempo(file: Path) -> float:
    pulses = np.abs(np.fft.rfft(onset_strength(listen(file)), SPECTRUM_SIZE))
    rough = np.arange(SLOWEST, FASTEST, 0.25)
    best = rough[int(np.argmax(score(pulses, rough) * preference(rough)))]
    fine = np.arange(best - 0.5, best + 0.5, 0.01)
    precise = fine[int(np.argmax(score(pulses, fine)))]
    # Most music is made at a whole tempo, so tiny differences are measuring errors.
    return float(round(precise) if abs(precise - round(precise)) < 0.08 else round(precise, 1))


def listen(file: Path, seconds: float = SECONDS_TO_LISTEN) -> np.ndarray:
    samples = np.frombuffer(read_sound(file, SAMPLE_RATE, seconds), dtype=np.float32)
    if len(samples) < SHORTEST_SECONDS * SAMPLE_RATE or not np.any(samples):
        raise Failed("There isn't enough sound in this file.")
    return samples


def onset_strength(samples: np.ndarray, highest_hertz: float = SAMPLE_RATE / 2) -> np.ndarray:
    """How much louder each moment is than the one before, summed over the pitches."""
    pitches = 1 + int(highest_hertz * WINDOW / SAMPLE_RATE)
    frames = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    spectrum = np.fft.rfft(frames * np.hanning(WINDOW), axis=1)[:, :pitches]
    rises = np.maximum(np.diff(np.log1p(100 * np.abs(spectrum)), axis=0), 0).sum(axis=1)
    half_second = SAMPLE_RATE // HOP // 2
    average = np.convolve(rises, np.ones(half_second) / half_second, mode="same")
    return np.maximum(rises - average, 0)


def score(pulses: np.ndarray, tempos: np.ndarray) -> np.ndarray:
    def strength(tempos: np.ndarray) -> np.ndarray:
        beats_per_sample = tempos / 60 * HOP / SAMPLE_RATE
        return pulses[np.round(beats_per_sample * SPECTRUM_SIZE).astype(int)]

    # Real beats usually show up at double and half speed too.
    return strength(tempos) + 0.5 * (strength(tempos * 2) + strength(tempos / 2))


def preference(tempos: np.ndarray) -> np.ndarray:
    return np.exp(-0.5 * (np.log2(tempos / TYPICAL_TEMPO) / TEMPO_SPREAD) ** 2)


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
