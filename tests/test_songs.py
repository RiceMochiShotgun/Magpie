import wave
from pathlib import Path

import numpy as np
import pytest

from magpie import lyrics
from magpie.lyrics import find_lyrics, retime
from magpie.tempo import find_tempo
from magpie.work import Failed

RATE = 22050


def drum_loop(file: Path, tempo: float) -> Path:
    sound = np.zeros(RATE * 40)
    time = np.arange(RATE // 8) / RATE
    kick = np.sin(2 * np.pi * 60 * time) * np.exp(-time * 25)
    hat = np.random.default_rng(1).normal(size=len(time)) * np.exp(-time * 90) * 0.2
    for half_beat in range(int(38 * tempo / 60 * 2)):
        start = int(half_beat * 30 / tempo * RATE)
        sound[start : start + len(time)] += hat if half_beat % 2 else kick
    with wave.open(str(file), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes((sound * 20000).astype("<i2").tobytes())
    return file


@pytest.mark.parametrize("tempo", [90, 104.5, 128, 140])
def test_tempo_is_found(tmp_path: Path, tempo: float) -> None:
    assert find_tempo(drum_loop(tmp_path / "loop.wav", tempo)) == tempo


def test_silence_has_no_tempo(tmp_path: Path) -> None:
    file = tmp_path / "silence.wav"
    with wave.open(str(file), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(bytes(RATE * 20))
    with pytest.raises(Failed, match="enough sound"):
        find_tempo(file)


@pytest.fixture
def lyrics_site(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    answers, asked = [], []

    class Response:
        def raise_for_status(self) -> None: ...

        def json(self) -> list[dict]:
            return answers

    def answer(_: str, params: dict, timeout: float) -> Response:
        asked.append(params)
        return Response()

    monkeypatch.setattr(lyrics.requests, "get", answer)
    answers.append({"duration": 200, "syncedLyrics": None, "plainLyrics": "No times"})
    answers.append({"duration": 240, "syncedLyrics": "[00:01.00]Long version"})
    answers.append({"duration": 201, "syncedLyrics": "[00:01.00]Right version"})
    return asked


def test_lyrics_match_the_length_of_the_song(lyrics_site: list[dict]) -> None:
    assert "Right" in find_lyrics("A", "Song (Official Video) [4K]", 200)
    assert lyrics_site == [{"artist_name": "A", "track_name": "Song"}]
    with pytest.raises(Failed, match="longer or shorter"):
        find_lyrics("A", "Song", 100)


def test_lyrics_need_an_artist(lyrics_site: list[dict]) -> None:
    with pytest.raises(Failed, match="artist"):
        find_lyrics("", "Song", 200)
    assert not lyrics_site


def test_lyrics_follow_a_cut_and_a_new_tempo() -> None:
    words = "[ar:A]\n[00:05.00]Cut\n[00:10.00][01:10.00]Kept\n[02:00.00]Cut\n"
    assert retime(words, start=8, end=100, speed=2) == "[ar:A]\n[00:01.00][00:31.00]Kept\n"
