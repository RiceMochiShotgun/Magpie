from collections.abc import Callable

import numpy as np

SEGMENT_SECONDS = 0.06
SEARCH_SECONDS = 0.012
# Comparing fewer samples finds the same place in a fraction of the time.
COMPARE_EVERY = 4

ReadSound = Callable[[int, int], np.ndarray]


class Stretcher:
    """Plays sound faster or slower at the same pitch, and the speed can change at any moment.

    It fades between short overlapping pieces of the sound, each taken from the place near the
    wanted one that continues the piece before it best. At normal speed that is the sound itself.
    """

    def __init__(self, read: ReadSound, sample_rate: int) -> None:
        self.read = read
        self.hop = int(sample_rate * SEGMENT_SECONDS / 2)
        self.search = int(sample_rate * SEARCH_SECONDS)
        rising = 0.5 - 0.5 * np.cos(np.pi * (np.arange(self.hop) + 0.5) / self.hop)
        self.rising = rising[:, None].astype(np.float32)
        self.speed = 1.0
        self.move_to(0)

    def move_to(self, frame: int) -> None:
        self.wanted = float(frame)
        # The part that would follow the last piece, faded out under the next one.
        self.following = self.read(frame, self.hop)
        self.following_start = frame

    def next_piece(self) -> np.ndarray:
        start = self.best_start()
        piece = self.read(start, self.hop)
        mixed = piece * self.rising + self.following * (1 - self.rising)
        self.following_start = start + self.hop
        self.following = self.read(self.following_start, self.hop)
        self.wanted += self.hop * self.speed
        return mixed

    def best_start(self) -> int:
        wanted = round(self.wanted)
        if abs(self.following_start - wanted) <= (self.search if self.speed == 1 else 0):
            return self.following_start
        first = max(wanted - self.search, 0)
        area = self.read(first, self.hop + 2 * self.search).mean(axis=1)
        target = self.following.mean(axis=1)
        rough = best_match(area[::COMPARE_EVERY], target[::COMPARE_EVERY]) * COMPARE_EVERY
        near = max(rough - COMPARE_EVERY, 0)
        exact = best_match(area[near : rough + COMPARE_EVERY + len(target)], target)
        return first + near + exact


def best_match(area: np.ndarray, target: np.ndarray) -> int:
    """How far into the area the sound looks most like the target."""
    likeness = np.correlate(area, target, mode="valid")
    energy = np.concatenate([[0], np.cumsum(area.astype(np.float64) ** 2)])
    loudness = np.sqrt(energy[len(target) :] - energy[: -len(target)])
    return int(np.argmax(likeness / (loudness + 1e-6)))
