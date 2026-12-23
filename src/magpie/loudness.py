import re
from pathlib import Path

from magpie.ffmpeg import read_loudness

# What most streaming services use.
TARGET_LUFS = -14.0
HIGHEST_PEAK = -1.0
SILENCE_LUFS = -60
SMALLEST_CHANGE = 0.1


def same_loudness_steps(file: Path) -> list[str]:
    """Filters that bring a whole song to the usual loudness with one change of volume."""
    report = read_loudness(file)
    loudness = re.search(r"I:\s+(-?[\d.]+) LUFS", report)
    peak = re.search(r"Peak:\s+(-?[\d.]+) dBFS", report)
    if not loudness or float(loudness[1]) < SILENCE_LUFS:
        return []
    change = TARGET_LUFS - float(loudness[1])
    if abs(change) < SMALLEST_CHANGE:
        return []
    is_too_high = peak is not None and float(peak[1]) + change > HIGHEST_PEAK
    return [
        f"volume={change:.2f}dB",
        *(limit_steps(10 ** (HIGHEST_PEAK / 20)) if is_too_high else []),
    ]


def limit_steps(highest_peak: float) -> list[str]:
    return [f"alimiter=limit={highest_peak:.3f}:level=disabled"]
