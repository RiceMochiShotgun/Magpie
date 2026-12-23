import re
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from threading import Event

from magpie.ffmpeg import length_in_seconds, read_details, run_ffmpeg
from magpie.files import move_to_folder, unfinished_folder
from magpie.loudness import same_loudness_steps
from magpie.pictures import ORIGINAL_SIZE, PictureSize, save_picture
from magpie.shrinking import MEGABYTE, shrink
from magpie.work import Cancelled, Failed, Progress


class Kind(StrEnum):
    VIDEO = "Videos"
    MUSIC = "Music"
    PICTURE = "Pictures"
    SUBTITLES = "Subtitles"


MUSIC_TARGETS = ("MP3", "M4A", "Opus", "OGG", "FLAC", "WAV")
TARGETS = {
    Kind.VIDEO: ("MP4", "GIF", "MKV", "MOV", "WebM", *MUSIC_TARGETS, "SRT", "LRC"),
    Kind.MUSIC: MUSIC_TARGETS,
    Kind.PICTURE: ("JPG", "PNG", "WebP", "HEIC", "AVIF", "TIFF", "BMP"),
    Kind.SUBTITLES: ("SRT", "VTT", "LRC"),
}
SOURCES = {
    Kind.VIDEO: "mp4 mkv mov webm avi wmv flv m4v mpg mpeg ts mts m2ts 3gp ogv gif",
    Kind.MUSIC: "mp3 m4a opus ogg oga flac wav aac wma aiff aif alac ac3 mka",
    Kind.PICTURE: "jpg jpeg heic heif avif png webp bmp tif tiff ico svg",
    Kind.SUBTITLES: "srt vtt lrc ass ssa",
}
MUSIC_CODECS = {
    "MP3": ["libmp3lame", "-q:a", "0"],
    "M4A": ["aac", "-b:a", "256k"],
    "Opus": ["libopus", "-b:a", "160k"],
    "OGG": ["libvorbis", "-q:a", "6"],
    "FLAC": ["flac"],
    "WAV": ["pcm_s16le"],
}
GIF_PICTURE = (
    "fps=12,scale='min(480,iw)':-2:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse"
)
SHRINKABLE = ("MP4", "MKV", "MOV")
FORMATS_WITH_COVERS = ("MP3", "M4A", "FLAC")


def kind_of(file: Path) -> Kind | None:
    extension = file.suffix.lower().removeprefix(".")
    return next((kind for kind, known in SOURCES.items() if extension in known.split()), None)


def convert(
    source: Path,
    target: str,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
    picture_size: PictureSize = ORIGINAL_SIZE,
    same_loudness: bool = False,
    megabytes: float | None = None,
) -> Path:
    with unfinished_folder(source.parent) as unfinished:
        result = Path(unfinished) / f"{source.stem}.{target.lower()}"
        if kind_of(source) is Kind.PICTURE:
            save_picture(source, result, picture_size)
        else:
            convert_media(source, target, result, on_progress, cancelled, same_loudness, megabytes)
        if cancelled.is_set():
            raise Cancelled
        return move_to_folder(result, source.parent)


def convert_media(
    source: Path,
    target: str,
    result: Path,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
    same_loudness: bool,
    megabytes: float | None,
) -> None:
    details = read_details(source)
    if megabytes and needs_shrinking(source, details, megabytes):
        shrink(source, result, details, megabytes, on_progress, cancelled)
        return
    options = output_options(source, target, details)
    if same_loudness and (steps := same_loudness_steps(source)):
        options += ["-af", ",".join(steps)]
    arguments = ["-i", str(source), *options, str(result)]
    run_ffmpeg(arguments, length_in_seconds(details), on_progress, cancelled, "Converting")


def needs_shrinking(source: Path, details: str, megabytes: float) -> bool:
    can_be_copied = "Video: h264" in details
    return not can_be_copied or source.stat().st_size > megabytes * MEGABYTE


def output_options(source: Path, target: str, details: str) -> list[str]:
    if target in MUSIC_CODECS:
        options = ["-map", "0:a:0", "-c:a", *MUSIC_CODECS[target]]
        if "attached pic" in details and target in FORMATS_WITH_COVERS:
            options += ["-map", "0:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
        return options
    if target == "GIF":
        return ["-an", "-vf", GIF_PICTURE]
    if target == "WebM":
        fast_vp9 = ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1"]
        fast_vp9 += ["-deadline", "realtime", "-cpu-used", "5"]
        return [*first_streams(), *fast_vp9, "-c:a", "libopus"]
    if target in TARGETS[Kind.SUBTITLES]:
        if "Subtitle: " not in details:
            raise Failed("This video has no subtitles.")
        return ["-map", "0:s:0"]
    # Copying streams that already fit is instant and loses no quality.
    video = (
        ["copy"] if "Video: h264" in details else ["libx264", "-crf", "20", "-preset", "veryfast"]
    )
    video += (
        []
        if video == ["copy"]
        else ["-pix_fmt", "yuv420p", "-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2"]
    )
    audio = ["copy"] if re.search(r"Audio: (aac|mp3)", details) else ["aac", "-b:a", "192k"]
    return [*first_streams(), "-c:v", *video, "-c:a", *audio]


def first_streams() -> list[str]:
    return ["-map", "0:v:0", "-map", "0:a:0?"]
