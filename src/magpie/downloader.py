import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from threading import Event
from typing import Any
from urllib.parse import parse_qs, urlsplit

import imageio_ffmpeg
from deno import find_deno_bin
from yt_dlp import YoutubeDL
from yt_dlp.postprocessor import (
    EmbedThumbnailPP,
    FFmpegEmbedSubtitlePP,
    FFmpegExtractAudioPP,
    FFmpegMetadataPP,
    FFmpegSubtitlesConvertorPP,
    FFmpegVideoRemuxerPP,
    PostProcessor,
)
from yt_dlp.utils import (
    DownloadCancelled,
    DownloadError,
    PostProcessingError,
    UnsupportedError,
    YoutubeDLError,
)

from magpie.files import LYRICS, SavedFile, unfinished_folder, unused_name
from magpie.tags import split_artist
from magpie.work import Cancelled, Failed, Progress


class Format(StrEnum):
    MP4 = "MP4"
    MP3 = "MP3"
    M4A = "M4A"
    OPUS = "Opus"


class Quality(StrEnum):
    BEST = "Best"
    P1080 = "1080p"
    P720 = "720p"
    P480 = "480p"


@dataclass(frozen=True)
class Media:
    url: str
    title: str | None = None
    seconds: float | None = None
    thumbnail_url: str | None = None
    # Set when several items share one page and have no link of their own.
    position_on_page: int | None = None
    # The site and its own ID, which stay the same when a title changes.
    site_id: str | None = None
    playlist_title: str | None = None

    @property
    def key(self) -> str:
        return self.site_id or f"{self.url} {self.position_on_page or ''}".strip()


@dataclass(frozen=True)
class Choices:
    format: Format
    quality: Quality = Quality.BEST
    subtitles: bool = False


UNSUPPORTED_LINK = "This site or link isn't supported."

# The first pattern that matches yt-dlp's message wins.
READABLE_ERRORS = (
    (r"video subtitles", "The site refused the subtitles."),
    (r"no suitable extractor", UNSUPPORTED_LINK),
    (r"private", "This one is private."),
    (r"not a bot", "The site is refusing automated downloads right now. Try again later."),
    (r"sign in|log ?in|cookies", "This one needs a signed-in account, which isn't supported."),
    (r"your (country|location)|geo.?restrict", "This one isn't available in your country."),
    (r"unavailable|removed|no longer|404|410", "This one was removed or doesn't exist."),
    (
        r"resolve|getaddrinfo|unreachable|connection|timed out",
        "Can't reach the site. Check your internet connection.",
    ),
)


MUSIC_SOURCES = {
    Format.MP3: "ba[acodec^=mp3]/ba/b",
    Format.M4A: "ba[ext=m4a]/ba/b",
    Format.OPUS: "ba[acodec=opus]/ba/b",
}


def find_media(url: str, whole_playlist: bool = False) -> list[Media]:
    options = {"extract_flat": "in_playlist", "noplaylist": not whole_playlist}
    with open_downloader(url, options) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("_type") != "playlist":
        return [describe_media(info, url)]

    found = [
        describe_media(entry, entry["url"])
        if entry.get("_type") in ("url", "url_transparent")
        else describe_media(entry, url, position)
        for position, entry in enumerate(info["entries"], start=1)
        if entry
    ]
    if not found:
        raise Failed("Nothing to download at that link.")
    title = info.get("title") or url
    return [replace(media, playlist_title=title) for media in found]


def describe_media(info: dict[str, Any], url: str, position: int | None = None) -> Media:
    site, item = info.get("extractor_key") or info.get("ie_key"), info.get("id")
    return Media(
        url,
        info.get("title"),
        info.get("duration"),
        pick_thumbnail(info),
        position,
        f"{site.lower()} {item}" if site and item else None,
    )


def pick_thumbnail(info: dict[str, Any]) -> str | None:
    thumbnails = info.get("thumbnails") or []
    big_enough = (image["url"] for image in thumbnails if (image.get("width") or 0) >= 320)
    largest = thumbnails[-1]["url"] if thumbnails else None
    return next(big_enough, info.get("thumbnail") or largest)


def is_video_in_playlist(url: str) -> bool:
    parts = urlsplit(url)
    is_youtube = (parts.hostname or "").removeprefix("www.").startswith(("youtu", "music.youtu"))
    return is_youtube and "list" in parse_qs(parts.query) and parts.path != "/playlist"


def fetch_thumbnail(url: str) -> bytes | None:
    try:
        with open_downloader(url) as ydl:
            return ydl.urlopen(url).read()
    except (Failed, YoutubeDLError, OSError):
        return None


def download(
    media: Media,
    choices: Choices,
    folder: Path,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
    speed_limit: int | None = None,
) -> SavedFile:
    try:
        return try_download(media, choices, folder, on_progress, cancelled, speed_limit)
    except Failed as error:
        # Sites often refuse subtitles while the download itself still works.
        if choices.subtitles and "subtitles" in str(error):
            without_subtitles = replace(choices, subtitles=False)
            return try_download(
                media, without_subtitles, folder, on_progress, cancelled, speed_limit
            )
        raise
    except DownloadCancelled as error:
        raise Cancelled from error


def try_download(
    media: Media,
    choices: Choices,
    folder: Path,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
    speed_limit: int | None = None,
) -> SavedFile:
    finished_files: list[str] = []

    def stop_if_cancelled() -> None:
        if cancelled.is_set():
            raise DownloadCancelled

    def report_download(status: dict[str, Any]) -> None:
        stop_if_cancelled()
        if status["status"] == "downloading" and "title" in status["info_dict"]:
            on_progress(download_progress(status))

    def report_conversion(status: dict[str, Any]) -> None:
        stop_if_cancelled()
        if status["status"] == "started":
            on_progress(Progress("Finishing"))

    with unfinished_folder(folder) as unfinished:
        options = {
            **format_options(choices),
            **item_options(media),
            "paths": {"home": unfinished},
            "outtmpl": "%(title).150B.%(ext)s",
            "windowsfilenames": True,
            "ratelimit": speed_limit,
            "writethumbnail": True,
            "writesubtitles": choices.subtitles,
            "subtitleslangs": ["all", "-live_chat"],
            "subtitlesformat": "vtt/srt/ttml/best",
            "progress_hooks": [report_download],
            "postprocessor_hooks": [report_conversion],
            "post_hooks": [finished_files.append],
        }
        with open_downloader(media.url, options) as ydl:
            ydl.add_post_processor(PrepareDetails(), when="video")
            for step in finishing_steps(ydl, choices):
                ydl.add_post_processor(step)
            ydl.download([media.url])
        if not finished_files:
            raise Failed("Nothing to download at that link.")
        stop_if_cancelled()
        return keep(Path(finished_files[-1]), folder)


def keep(finished: Path, folder: Path) -> SavedFile:
    lyrics = next(finished.parent.glob(f"*{LYRICS}"), None)
    suffixes = [finished.suffix, *([LYRICS] if lyrics else [])]
    name = unused_name(folder, finished.stem, *suffixes)
    if lyrics:
        lyrics.rename(folder / f"{name}{LYRICS}")
    return SavedFile(finished.rename(folder / f"{name}{finished.suffix}"))


def item_options(media: Media) -> dict[str, Any]:
    if media.position_on_page:
        return {"playlist_items": str(media.position_on_page)}
    # Two items are enough to tell a playlist from a single video.
    return {"playlist_items": "1:2", "match_filter": reject_multiple_items}


def format_options(choices: Choices) -> dict[str, Any]:
    if choices.format is not Format.MP4:
        return {"format": MUSIC_SOURCES[choices.format]}
    best = choices.quality is Quality.BEST
    resolution = "res" if best else f"res:{choices.quality.removesuffix('p')}"
    return {
        # At equal resolution, H.264 with AAC plays in the most apps.
        "format_sort": ["lang", resolution, "fps", "vcodec:h264", "acodec:aac"],
        "merge_output_format": "mp4",
    }


def finishing_steps(ydl: YoutubeDL, choices: Choices) -> list[PostProcessor]:
    if choices.format is Format.MP4:
        convert = FFmpegVideoRemuxerPP(ydl, "mp4")
        subtitles = optional(FFmpegEmbedSubtitlePP)(ydl)
    else:
        convert = FFmpegExtractAudioPP(ydl, choices.format.lower(), "0")
        # Virtual DJ shows lyrics from an .lrc file that has the same name as the song.
        subtitles = optional(FFmpegSubtitlesConvertorPP)(ydl, LYRICS.removeprefix("."))
    tags = optional(FFmpegMetadataPP)(ydl)
    cover = optional(EmbedThumbnailPP)(ydl)
    return [convert, *([subtitles] if choices.subtitles else []), tags, cover]


def optional(step: type[PostProcessor]) -> type[PostProcessor]:
    class OptionalStep(step):
        def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
            try:
                return super().run(info)
            except PostProcessingError:
                # An extra that can't be added is no reason to lose the download.
                return [], info

    return OptionalStep


class PrepareDetails(PostProcessor):
    def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        artist, title = artist_and_title(info)
        info |= {"meta_artist": artist, "meta_title": title}
        # yt-dlp would fill these with the page's link and full description.
        info |= {"meta_comment": "", "meta_purl": "", "meta_description": "", "meta_synopsis": ""}
        subtitles = info.get("requested_subtitles")
        if subtitles:
            language = pick_language(list(subtitles), info.get("language"))
            info["requested_subtitles"] = {language: subtitles[language]}
        return [], info


def artist_and_title(info: dict[str, Any]) -> tuple[str, str]:
    artist = info.get("artist") or ", ".join(info.get("artists") or [])
    title = info.get("track") or info["title"]
    if artist:
        return artist, title
    return split_artist(title) or ((info.get("uploader") or "").removesuffix(" - Topic"), title)


def pick_language(available: list[str], original: str | None) -> str:
    for wanted in (original, "en"):
        for language in available:
            if wanted and language.split("-")[0] == wanted.split("-")[0]:
                return language
    return available[0]


@contextmanager
def open_downloader(url: str, options: dict[str, Any] | None = None) -> Iterator[YoutubeDL]:
    if not is_web_link(url):
        raise Failed("That isn't a web link. Paste one that starts with http.")
    shared_options = {
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "js_runtimes": {"deno": {"path": find_deno_bin()}},
        "noplaylist": True,
        "logger": SilentLogger(),
        "color": "never",
    }
    try:
        with YoutubeDL({**shared_options, **(options or {})}) as ydl:
            yield ydl
    except DownloadError as error:
        raise Failed(readable_message(error)) from error


def is_web_link(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def reject_multiple_items(info: dict[str, Any], *, incomplete: bool) -> None:
    if (info.get("n_entries") or 1) > 1:
        raise Failed("This is a whole playlist. Paste its link to add every item.")


def download_progress(status: dict[str, Any]) -> Progress:
    info = status["info_dict"]
    total = status.get("total_bytes") or status.get("total_bytes_estimate")
    return Progress(
        stage="Downloading audio" if info.get("vcodec") == "none" else "Downloading",
        fraction=min(status["downloaded_bytes"] / total, 1) if total else None,
        bytes_per_second=status.get("speed"),
        seconds_left=status.get("eta"),
    )


def readable_message(error: DownloadError) -> str:
    cause = error.exc_info[1] if error.exc_info else None
    if isinstance(cause, UnsupportedError):
        return UNSUPPORTED_LINK
    for pattern, message in READABLE_ERRORS:
        if re.search(pattern, str(error), re.IGNORECASE):
            return message
    return str(error).removeprefix("ERROR: ").split("; please report this issue")[0]


class SilentLogger:
    """Keeps yt-dlp off the console, which does not exist in a windowed app on Windows."""

    def debug(self, message: str) -> None: ...

    def warning(self, message: str) -> None: ...

    def error(self, message: str) -> None: ...
