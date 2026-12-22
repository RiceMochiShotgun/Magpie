import re
import subprocess
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from threading import Event

import imageio_ffmpeg
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter

from magpie.files import move_to_folder, unfinished_folder
from magpie.work import Cancelled, Failed, Progress


class Kind(StrEnum):
    VIDEO = "Videos"
    MUSIC = "Music"
    PICTURE = "Pictures"
    SUBTITLES = "Subtitles"


MUSIC_TARGETS = ("MP3", "M4A", "Opus", "OGG", "FLAC", "WAV")
TARGETS = {
    Kind.VIDEO: ("MP4", "MKV", "MOV", "WebM", "GIF", *MUSIC_TARGETS),
    Kind.MUSIC: MUSIC_TARGETS,
    Kind.PICTURE: ("JPG", "PNG", "WebP", "BMP", "TIFF"),
    Kind.SUBTITLES: ("SRT", "VTT", "LRC"),
}
SOURCES = {
    Kind.VIDEO: "mp4 mkv mov webm avi wmv flv m4v mpg mpeg ts mts m2ts 3gp ogv gif",
    Kind.MUSIC: "mp3 m4a opus ogg oga flac wav aac wma aiff aif alac ac3 mka",
    Kind.PICTURE: "jpg jpeg png webp bmp tif tiff ico svg",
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
FORMATS_WITH_COVERS = ("MP3", "M4A", "FLAC")
PICTURE_QUALITY = 92
HIDE_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def kind_of(file: Path) -> Kind | None:
    extension = file.suffix.lower().removeprefix(".")
    return next((kind for kind, known in SOURCES.items() if extension in known.split()), None)


def convert(
    source: Path, target: str, on_progress: Callable[[Progress], None], cancelled: Event
) -> Path:
    with unfinished_folder(source.parent) as unfinished:
        result = Path(unfinished) / f"{source.stem}.{target.lower()}"
        if kind_of(source) is Kind.PICTURE:
            convert_picture(source, result)
        else:
            convert_media(source, target, result, on_progress, cancelled)
        if cancelled.is_set():
            raise Cancelled
        return move_to_folder(result, source.parent)


def convert_picture(source: Path, result: Path) -> None:
    reader = QImageReader(str(source))
    reader.setAutoTransform(True)
    picture = reader.read()
    if picture.isNull():
        raise Failed("This picture can't be read.")
    if result.suffix in (".jpg", ".bmp"):
        picture = on_white(picture)
    if not picture.save(str(result), quality=PICTURE_QUALITY if result.suffix != ".png" else -1):
        raise Failed("This picture can't be saved in that format.")


def on_white(picture: QImage) -> QImage:
    filled = QImage(picture.size(), QImage.Format.Format_RGB32)
    filled.fill(QColor("white"))
    painter = QPainter(filled)
    painter.drawImage(0, 0, picture)
    painter.end()
    return filled


def convert_media(
    source: Path,
    target: str,
    result: Path,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
) -> None:
    details = read_details(source)
    seconds = length_in_seconds(details)
    command = [ffmpeg(), "-nostdin", "-loglevel", "error", "-progress", "pipe:1", "-nostats"]
    command += ["-i", str(source), *output_options(source, target, details), str(result)]
    last_message = ""
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        creationflags=HIDE_CONSOLE,
    ) as process:
        for line in process.stdout:
            if cancelled.is_set():
                process.kill()
                raise Cancelled
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and value.isdigit() and seconds:
                on_progress(Progress("Converting", min(int(value) / 1_000_000 / seconds, 1)))
            elif not re.fullmatch(r"\w+=.*", line.strip()):
                last_message = line.strip()
    if process.returncode:
        raise Failed(last_message or "This file can't be converted.")


def output_options(source: Path, target: str, details: str) -> list[str]:
    if target in MUSIC_CODECS:
        options = ["-map", "0:a:0", "-c:a", *MUSIC_CODECS[target]]
        if "attached pic" in details and target in FORMATS_WITH_COVERS:
            options += ["-map", "0:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
        return options
    if target == "GIF":
        smooth_colours = "split[a][b];[a]palettegen[p];[b][p]paletteuse"
        return ["-an", "-vf", f"fps=12,scale='min(480,iw)':-2:flags=lanczos,{smooth_colours}"]
    if target == "WebM":
        fast_vp9 = ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1"]
        fast_vp9 += ["-deadline", "realtime", "-cpu-used", "5"]
        return [*first_streams(), *fast_vp9, "-c:a", "libopus"]
    if target in TARGETS[Kind.SUBTITLES]:
        return []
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


def read_details(source: Path) -> str:
    return subprocess.run(
        [ffmpeg(), "-hide_banner", "-i", str(source)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        creationflags=HIDE_CONSOLE,
    ).stderr


def length_in_seconds(details: str) -> float | None:
    found = re.search(r"Duration: (\d+):(\d+):([\d.]+)", details)
    if not found:
        return None
    hours, minutes, seconds = map(float, found.groups())
    return hours * 3600 + minutes * 60 + seconds


def ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()
