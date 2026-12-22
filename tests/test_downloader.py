import re
import subprocess
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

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


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None: ...


@pytest.fixture(scope="session")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    root = tmp_path_factory.mktemp("site")
    make_media = [FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=3"]
    make_media += ["-f", "lavfi", "-i", "sine=duration=3", "-pix_fmt", "yuv420p"]
    for name in ("clip.mp4", "clip.mkv", "stream.m3u8"):
        subprocess.run([*make_media, str(root / name)], check=True)
    (root / "one.html").write_text('<title>One</title><video src="clip.mp4"></video>')
    (root / "two.html").write_text(
        '<title>Two</title><video src="clip.mp4"></video><video src="clip.mkv"></video>'
    )
    make_cover = [FFMPEG, "-loglevel", "error", "-i", str(root / "clip.mp4"), "-frames:v", "1"]
    for name in ("cover.jpg", "cover.webp"):
        subprocess.run([*make_cover, str(root / name)], check=True)
    (root / "broken.jpg").write_bytes(b"not a picture")
    (root / "covered.html").write_text(
        '<title>Covered</title><video src="clip.mp4" poster="cover.webp"></video>'
    )
    (root / "broken.html").write_text(
        '<title>Broken cover</title><video src="clip.mp4" poster="broken.jpg"></video>'
    )
    (root / "song.vtt").write_text(
        "WEBVTT\n\n00:00.500 --> 00:01.500\nFirst line\n\n00:01.500 --> 00:02.500\nSecond line\n"
    )
    for page, subtitle_file in (("song", "song.vtt"), ("lost", "missing.vtt")):
        (root / f"{page}.html").write_text(
            f'<title>Some Artist - {page}</title><video src="clip.mp4">'
            f'<track kind="subtitles" srclang="en" src="{subtitle_file}"></video>'
        )
    (root / "plain.html").write_text("<title>Nothing here</title>")

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=root))
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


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
