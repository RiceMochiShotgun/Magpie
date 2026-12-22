import subprocess
from pathlib import Path

import numpy as np
import pytest

from magpie.ffmpeg import ffmpeg
from magpie.song_player import SoundFile
from magpie.stretch import Stretcher

RATE = 48000


def reader(sound: np.ndarray) -> object:
    def read(start: int, count: int) -> np.ndarray:
        found = sound[start : start + count]
        return np.pad(found, ((0, count - len(found)), (0, 0)))

    return read


def tone(seconds: float) -> np.ndarray:
    wave = np.sin(2 * np.pi * 440 * np.arange(int(RATE * seconds)) / RATE)
    return np.stack([wave, wave], axis=1).astype(np.float32)


def test_normal_speed_is_the_sound_itself() -> None:
    sound = np.random.default_rng(1).normal(size=(RATE, 2)).astype(np.float32)
    stretcher = Stretcher(reader(sound), RATE)
    played = np.concatenate([stretcher.next_piece() for _ in range(20)])
    assert np.allclose(played, sound[: len(played)], atol=1e-5)


def test_speed_changes_without_a_gap_or_another_pitch() -> None:
    stretcher = Stretcher(reader(tone(20)), RATE)
    played = []
    for step in range(100):
        stretcher.speed = 1 + step / 200
        played.append(stretcher.next_piece())
    played = np.concatenate(played)[:, 0]
    loudness = [np.abs(part).max() for part in np.array_split(played, len(played) // 480)]
    assert min(loudness) > 0.9
    pitches = np.abs(np.fft.rfft(played * np.hanning(len(played))))
    assert np.argmax(pitches) * RATE / len(played) == pytest.approx(440, abs=3)
    assert stretcher.wanted / len(played) == pytest.approx(1.2475, abs=0.01)


def test_song_is_unpacked_completely(tmp_path: Path) -> None:
    song = tmp_path / "song.flac"
    make = [ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=2", str(song)]
    subprocess.run(make, check=True)
    sound = SoundFile(song, RATE)
    sound.wait_until_read()
    assert sound.frames == 2 * RATE
    assert np.abs(sound.read(RATE, 1000)).max() > 0.05
    assert not sound.read(2 * RATE, 1000).any()
    sound.close()
