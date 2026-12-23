import re
import shutil
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from threading import Event, local
from typing import Any
from urllib.parse import parse_qs, urlsplit

import imageio_ffmpeg
from deno import find_deno_bin
from yt_dlp import YoutubeDL
from yt_dlp.downloader import external
from yt_dlp.postprocessor import (
    EmbedThumbnailPP,
    FFmpegEmbedSubtitlePP,
    FFmpegExtractAudioPP,
    FFmpegMetadataPP,
    FFmpegPostProcessor,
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
    download_range_func,
)

from magpie.converter import MUSIC_CODECS
from magpie.ffmpeg import read_subtitles
from magpie.files import LYRICS, SavedFile, delete_unfinished, safe_name, unused_name
from magpie.loudness import same_loudness_steps
from magpie.marks import as_srt, cut_marks, parse_srt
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


class Sorting(StrEnum):
    NONE = "One folder"
    ARTIST = "By artist"
    PLAYLIST = "By playlist"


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
    # The seconds where the wanted part starts and ends.
    part: tuple[float, float] | None = None

    @classmethod
    def from_saved(cls, saved: dict[str, Any]) -> "Choices":
        part = saved.get("part")
        return cls(
            Format(saved["format"]),
            Quality(saved["quality"]),
            saved["subtitles"],
            tuple(part) if part else None,
        )


@dataclass(frozen=True)
class Saving:
    """Where and how a download is saved. The unfinished folder stays while it is paused."""

    folder: Path
    unfinished: Path
    sorting: Sorting = Sorting.NONE
    speed_limit: int | None = None
    same_loudness: bool = False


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
    saving: Saving,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
) -> SavedFile:
    saving.unfinished.mkdir(parents=True, exist_ok=True)
    try:
        try:
            saved = try_download(media, choices, saving, on_progress, cancelled)
        except Failed as error:
            # Sites often refuse subtitles while the download itself still works.
            if not choices.subtitles or "subtitles" not in str(error):
                raise
            choices = replace(choices, subtitles=False)
            saved = try_download(media, choices, saving, on_progress, cancelled)
    except DownloadCancelled as error:
        raise Cancelled from error
    except Failed:
        # A download that broke off can still continue later.
        if not any(saving.unfinished.glob("*.part*")):
            delete_unfinished(saving.unfinished)
        raise
    delete_unfinished(saving.unfinished)
    return saved


def try_download(
    media: Media,
    choices: Choices,
    saving: Saving,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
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

    options = {
        **format_options(choices),
        **item_options(media),
        **part_options(choices, saving, on_progress, cancelled),
        "paths": {"home": str(saving.unfinished)},
        "outtmpl": "%(title).150B.%(ext)s",
        "windowsfilenames": True,
        "ratelimit": saving.speed_limit,
        "writethumbnail": True,
        "writesubtitles": choices.subtitles,
        "subtitleslangs": ["all", "-live_chat"],
        "subtitlesformat": "vtt/srt/ttml/best",
        "progress_hooks": [report_download],
        "postprocessor_hooks": [report_conversion],
        "post_hooks": [finished_files.append],
    }
    details = PrepareDetails()
    with open_downloader(media.url, options) as ydl:
        ydl.add_post_processor(details, when="video")
        for step in finishing_steps(ydl, choices, saving.same_loudness):
            ydl.add_post_processor(step)
        ydl.download([media.url])
    if not finished_files:
        raise Failed("Nothing to download at that link.")
    stop_if_cancelled()
    group = {Sorting.ARTIST: details.main_artist, Sorting.PLAYLIST: media.playlist_title}
    subfolder = safe_name(group.get(saving.sorting) or "")
    return keep(Path(finished_files[-1]), saving.folder / subfolder)


def keep(finished: Path, folder: Path) -> SavedFile:
    folder.mkdir(parents=True, exist_ok=True)
    lyrics = next(finished.parent.glob(f"*{LYRICS}"), None)
    suffixes = [finished.suffix, *([LYRICS] if lyrics else [])]
    name = unused_name(folder, finished.stem, *suffixes)
    # A paused download may have started on another disk, so renaming isn't enough.
    if lyrics:
        shutil.move(lyrics, folder / f"{name}{LYRICS}")
    return SavedFile(Path(shutil.move(finished, folder / f"{name}{finished.suffix}")))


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


def part_options(
    choices: Choices, saving: Saving, on_progress: Callable[[Progress], None], cancelled: Event
) -> dict[str, Any]:
    if not choices.part:
        return {}
    start, end = choices.part
    progress_file = saving.unfinished / "progress.txt"
    progress_file.unlink(missing_ok=True)

    def watch() -> None:
        if cancelled.is_set():
            raise DownloadCancelled
        if progress_file.exists():
            times = re.findall(r"out_time_us=(\d+)", progress_file.read_text())
            done = int(times[-1]) / 1_000_000 if times else 0
            on_progress(Progress("Downloading", min(done / (end - start), 1)))

    PatientPopen.running.watch = watch
    return {
        "download_ranges": download_range_func(None, [(start, end)]),
        "external_downloader_args": {
            "ffmpeg_o": ["-loglevel", "error", "-progress", str(progress_file)]
        },
    }


class PatientPopen(external.Popen):
    """Lets a download of only a part, which ffmpeg does, report its progress and be cancelled."""

    running = local()

    def wait(self, timeout: float | None = None) -> int:
        watch = getattr(self.running, "watch", None)
        while watch and timeout is None:
            try:
                return super().wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                watch()
        return super().wait(timeout=timeout)


external.Popen = PatientPopen


def finishing_steps(
    ydl: YoutubeDL, choices: Choices, same_loudness: bool = False
) -> list[PostProcessor]:
    if choices.format is Format.MP4:
        convert = FFmpegVideoRemuxerPP(ydl, "mp4")
        subtitles = optional(FFmpegEmbedSubtitlePP)(ydl)
    else:
        extract = SameLoudness if same_loudness else FFmpegExtractAudioPP
        convert = extract(ydl, choices.format.lower(), "0")
        # Virtual DJ shows lyrics from an .lrc file that has the same name as the song.
        subtitles = optional(FFmpegSubtitlesConvertorPP)(ydl, LYRICS.removeprefix("."))
    cut = [optional(CutSubtitles)(ydl, choices.part)] if choices.part else []
    # The chapters belong to the whole video.
    tags = optional(FFmpegMetadataPP)(ydl, add_chapters=not choices.part)
    cover = optional(EmbedThumbnailPP)(ydl)
    return [convert, *([*cut, subtitles] if choices.subtitles else []), tags, cover]


class SameLoudness(FFmpegExtractAudioPP):
    """Changes the volume while converting, so that quality is lost only once."""

    def get_audio_codec(self, path: str) -> str:
        # Another volume always needs a conversion, even when the format already fits.
        return "unknown"

    def run_ffmpeg(self, path: str, out_path: str, codec: str, more_opts: list[str]) -> None:
        steps = same_loudness_steps(Path(path))
        encoder, *options = next(
            codec for name, codec in MUSIC_CODECS.items() if out_path.endswith(name.lower())
        )
        volume = ["-af", ",".join(steps)] if steps else []
        super().run_ffmpeg(path, out_path, encoder, [*volume, *options])


class CutSubtitles(PostProcessor):
    """Fits the subtitles of a whole video to the part that was downloaded."""

    def __init__(self, ydl: YoutubeDL, part: tuple[float, float]) -> None:
        super().__init__(ydl)
        self.part = part

    def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        whole, info["requested_subtitles"] = info.get("requested_subtitles") or {}, {}
        for language, subtitles in whole.items():
            lines = parse_srt(read_subtitles(Path(subtitles.get("filepath") or "")))
            if kept := cut_marks(lines, *self.part):
                cut = Path(self.get_param("paths")["home"]) / f"{language}.srt"
                cut.write_text(as_srt(kept), encoding="utf-8")
                info["__files_to_move"][str(cut)] = str(cut)
                info["requested_subtitles"][language] = {"filepath": str(cut), "ext": "srt"}
        return [], info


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
    main_artist = ""

    def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        artist, title = artist_and_title(info)
        self.main_artist = (info.get("artists") or [artist])[0]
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
    # yt-dlp looks here when it checks whether only a part can be downloaded.
    FFmpegPostProcessor._ffmpeg_location.set(shared_options["ffmpeg_location"])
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
