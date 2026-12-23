import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from threading import Event

import imageio_ffmpeg

from magpie.work import Cancelled, Failed, Progress

HIDE_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(
    arguments: list[str],
    seconds: float | None,
    on_progress: Callable[[Progress], None],
    cancelled: Event,
    stage: str,
) -> None:
    command = [ffmpeg(), "-nostdin", "-loglevel", "error", "-progress", "pipe:1", "-nostats"]
    last_message = ""
    with subprocess.Popen(
        [*command, *arguments],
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
                on_progress(Progress(stage, min(int(value) / 1_000_000 / seconds, 1)))
            elif not re.fullmatch(r"\w+=.*", line.strip()):
                last_message = line.strip()
    if process.returncode:
        raise Failed(last_message or "This file can't be read.")


def read_sound(file: Path, sample_rate: int, seconds: float) -> bytes:
    """The start of the file as 32-bit mono samples."""
    command = [ffmpeg(), "-nostdin", "-loglevel", "error", "-i", str(file), "-map", "0:a:0"]
    command += ["-t", str(seconds), "-ac", "1", "-ar", str(sample_rate), "-f", "f32le", "-"]
    return subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, creationflags=HIDE_CONSOLE
    ).stdout


def start_reading_sound(file: Path, sample_rate: int, channels: int) -> subprocess.Popen:
    """The whole sound as 16-bit samples, which arrive on stdout while it is being read."""
    command = [ffmpeg(), "-nostdin", "-loglevel", "error", "-i", str(file), "-map", "0:a:0"]
    command += ["-ac", str(channels), "-ar", str(sample_rate), "-f", "s16le", "-"]
    return subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=HIDE_CONSOLE,
    )


def read_loudness(file: Path) -> str:
    """The loudness and highest peak of the first sound, as ffmpeg describes them."""
    command = [ffmpeg(), "-hide_banner", "-nostats", "-nostdin", "-i", str(file), "-map", "0:a:0"]
    described = subprocess.run(
        [*command, "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        creationflags=HIDE_CONSOLE,
    ).stderr
    return described.rpartition("Summary:")[2]


def read_subtitles(file: Path) -> str:
    """The first subtitles in the file as SRT, or nothing when it has none."""
    command = [ffmpeg(), "-nostdin", "-loglevel", "error", "-i", str(file)]
    return subprocess.run(
        [*command, "-map", "0:s:0", "-f", "srt", "-"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        creationflags=HIDE_CONSOLE,
    ).stdout


def read_metadata(file: Path) -> str:
    """The tags as lines of name=value, followed by those of chapters and streams."""
    return subprocess.run(
        [ffmpeg(), "-nostdin", "-loglevel", "error", "-i", str(file), "-f", "ffmetadata", "-"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        creationflags=HIDE_CONSOLE,
    ).stdout


def read_details(file: Path) -> str:
    return subprocess.run(
        [ffmpeg(), "-hide_banner", "-i", str(file)],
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
