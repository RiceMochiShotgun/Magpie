import re
import subprocess
from pathlib import Path
from threading import Event
from time import monotonic

import imageio_ffmpeg
import pytest
from yt_dlp import YoutubeDL

from magpie.downloader import (
    Choices,
    Format,
    Media,
    Quality,
    artist_and_title,
    download,
    fetch_thumbnail,
    find_media,
    format_options,
    is_video_in_playlist,
    pick_language,
)
from magpie.work import Cancelled, Failed, Progress

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "saved"


def streams(file: Path) -> str:
    return subprocess.run([FFMPEG, "-i", file], capture_output=True, text=True).stderr


def save(
    link: str, folder: Path, file_format: Format = Format.MP4, subtitles: bool = False
) -> Path:
    [media] = find_media(link)
    return download(
        media, Choices(file_format, subtitles=subtitles), folder, lambda _: None, Event()
    ).path


@pytest.mark.parametrize("page", ["clip.mp4", "clip.mkv", "stream.m3u8", "one.html"])
def test_video_is_saved_as_mp4(site: str, folder: Path, page: str) -> None:
    updates: list[Progress] = []
    link = Media(f"{site}/{page}")
    saved = download(link, Choices(Format.MP4), folder, updates.append, Event()).path

    assert list(folder.iterdir()) == [saved]
    assert saved.suffix == ".mp4"
    assert "Video: h264" in streams(saved)
    assert "Audio:" in streams(saved)
    assert any(update.fraction for update in updates)


@pytest.mark.parametrize(
    ("file_format", "codec"),
    [(Format.MP4, "h264"), (Format.MP3, "mp3"), (Format.M4A, "aac"), (Format.OPUS, "opus")],
)
def test_thumbnail_becomes_the_cover(
    site: str, folder: Path, file_format: Format, codec: str
) -> None:
    saved = save(f"{site}/covered.html", folder, file_format)

    assert list(folder.iterdir()) == [saved]
    assert saved.suffix == f".{file_format.lower()}"
    assert codec in streams(saved)
    assert "attached pic" in streams(saved)


@pytest.mark.parametrize("file_format", list(Format))
def test_broken_cover_does_not_lose_the_download(
    site: str, folder: Path, file_format: Format
) -> None:
    saved = save(f"{site}/broken.html", folder, file_format)
    assert list(folder.iterdir()) == [saved]
    assert "Audio:" in streams(saved)


def test_files_are_named_after_the_title_and_never_overwritten(site: str, folder: Path) -> None:
    names = [save(f"{site}/clip.mp4", folder).name for _ in range(3)]
    assert names == ["clip.mp4", "clip (2).mp4", "clip (3).mp4"]


def test_every_item_on_a_page_can_be_downloaded(site: str, folder: Path) -> None:
    found = find_media(f"{site}/two.html")
    for media in found:
        download(media, Choices(Format.MP4), folder, lambda _: None, Event())
    assert len(found) == len(list(folder.iterdir())) == 2


@pytest.mark.parametrize("stage", ["Downloading", "Finishing"])
def test_cancel_leaves_nothing_behind(site: str, folder: Path, stage: str) -> None:
    cancelled = Event()

    def cancel_at_stage(progress: Progress) -> None:
        if progress.stage == stage:
            cancelled.set()

    link = Media(f"{site}/clip.mp4")
    with pytest.raises(Cancelled):
        download(link, Choices(Format.MP3), folder, cancel_at_stage, cancelled)
    assert not list(folder.iterdir())


@pytest.mark.parametrize(
    ("link", "message"),
    [
        ("", "isn't a web link"),
        ("not a link", "isn't a web link"),
        ("file:///etc/passwd", "isn't a web link"),
        ("http://[broken", "isn't a web link"),
        ("{site}/plain.html", "isn't supported"),
        ("{site}/two.html", "whole playlist"),
        ("{site}/missing.mp4", "removed"),
        ("http://127.0.0.1:1/clip.mp4", "internet connection"),
    ],
)
def test_bad_links_explain_themselves(site: str, folder: Path, link: str, message: str) -> None:
    media = Media(link.format(site=site))
    with pytest.raises(Failed, match=message):
        download(media, Choices(Format.MP4), folder, lambda _: None, Event())
    assert not list(folder.iterdir())


def test_found_media_has_a_title_and_thumbnail(site: str) -> None:
    [media] = find_media(f"{site}/covered.html")
    assert media.title.startswith("Covered")
    assert fetch_thumbnail(media.thumbnail_url)


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        ("https://www.youtube.com/watch?v=abc&list=PL1", True),
        ("https://youtu.be/abc?list=PL1", True),
        ("https://www.youtube.com/playlist?list=PL1", False),
        ("https://www.youtube.com/watch?v=abc", False),
        ("https://example.com/watch?list=PL1", False),
    ],
)
def test_video_in_playlist_is_recognised(link: str, expected: bool) -> None:
    assert is_video_in_playlist(link) is expected


@pytest.mark.parametrize(
    ("quality", "available", "chosen"),
    [
        (Quality.BEST, [360, 1080, 2160], 2160),
        (Quality.P1080, [360, 1080, 2160], 1080),
        (Quality.P720, [360, 480, 1080], 480),
        (Quality.P480, [720, 1080], 720),
    ],
)
def test_quality_falls_back_to_the_closest(
    quality: Quality, available: list[int], chosen: int
) -> None:
    formats = [
        {"format_id": str(height), "height": height, "url": "http://x/v.mp4", "ext": "mp4"}
        for height in available
    ]
    info = {"id": "x", "title": "x", "extractor": "x", "formats": formats}
    with YoutubeDL({**format_options(Choices(Format.MP4, quality)), "quiet": True}) as ydl:
        assert ydl.process_video_result(info, download=False)["height"] == chosen


def test_song_subtitles_become_lyrics_with_the_same_name(site: str, folder: Path) -> None:
    saved = save(f"{site}/song.html", folder, Format.MP3, subtitles=True)
    lyrics = saved.with_suffix(".lrc")
    assert set(folder.iterdir()) == {saved, lyrics}
    assert "[00:01.50]Second line" in lyrics.read_text()


def test_video_subtitles_are_kept_inside_the_file(site: str, folder: Path) -> None:
    saved = save(f"{site}/song.html", folder, Format.MP4, subtitles=True)
    assert list(folder.iterdir()) == [saved]
    assert "Subtitle: mov_text" in streams(saved)


def test_refused_subtitles_do_not_lose_the_download(site: str, folder: Path) -> None:
    saved = save(f"{site}/lost.html", folder, Format.MP3, subtitles=True)
    assert list(folder.iterdir()) == [saved]


@pytest.mark.parametrize("file_format", list(Format))
def test_artist_and_title_are_tagged(site: str, folder: Path, file_format: Format) -> None:
    details = streams(save(f"{site}/song.html", folder, file_format))
    assert re.search(r"artist +: Some Artist\n", details, re.IGNORECASE)
    assert re.search(r"title +: song", details, re.IGNORECASE)
    assert "http" not in details.replace(str(folder), "")


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        ({"title": "x", "artists": ["A", "B"], "track": "Song"}, ("A, B", "Song")),
        ({"title": "A - Song - Live", "uploader": "Label"}, ("A", "Song - Live")),
        ({"title": "Song", "uploader": "A - Topic"}, ("A", "Song")),
        ({"title": "Song"}, ("", "Song")),
    ],
)
def test_artist_and_title_are_worked_out(info: dict, expected: tuple[str, str]) -> None:
    assert artist_and_title(info) == expected


@pytest.mark.parametrize(
    ("original", "chosen"), [("es", "es-419"), ("ja", "en-GB"), (None, "en-GB")]
)
def test_subtitle_language(original: str | None, chosen: str) -> None:
    assert pick_language(["fr", "es-419", "en-GB"], original) == chosen


def test_speed_limit_is_kept(site: str, folder: Path) -> None:
    [media] = find_media(f"{site}/large.mkv")
    started = monotonic()
    download(media, Choices(Format.MP4), folder, lambda _: None, Event(), speed_limit=500_000)
    assert monotonic() - started > 1.5


def test_items_are_recognised_by_their_site_and_id(site: str) -> None:
    first, second = find_media(f"{site}/two.html")
    assert first.key != second.key
    assert first.playlist_title == "Two"
    assert [media.key for media in find_media(f"{site}/two.html")] == [first.key, second.key]
