import re
from collections.abc import Callable
from pathlib import Path
from threading import Event

from magpie.converter import MUSIC_CODECS, Kind, kind_of
from magpie.ffmpeg import length_in_seconds, read_details, run_ffmpeg
from magpie.files import move_to_folder, unfinished_folder
from magpie.work import Cancelled, Failed, Progress

SOUND = "aresample=48000,aformat=channel_layouts=stereo"
FASTEST_FRAMES = 60


def join(
    files: list[Path], target: str, report: Callable[[Progress], None], cancelled: Event
) -> Path:
    """Puts songs or videos behind each other, with a chapter for each."""
    details = [read_details(file) for file in files]
    lengths = [length_in_seconds(text) or 0 for text in details]
    is_video = kind_of(files[0]) is Kind.VIDEO
    if not all(lengths):
        raise Failed(f"{files[lengths.index(0)].name} can't be read.")
    steps = video_steps(details, lengths) if is_video else song_steps(len(files))
    with unfinished_folder(files[0].parent) as unfinished:
        chapters = Path(unfinished) / "chapters.txt"
        chapters.write_text(as_chapters([file.stem for file in files], lengths), encoding="utf-8")
        result = Path(unfinished) / f"{files[0].stem} (joined).{target.lower()}"
        arguments = [part for file in files for part in ("-i", str(file))]
        arguments += ["-i", str(chapters), "-filter_complex", steps]
        arguments += ["-map_metadata", str(len(files)), "-map_chapters", str(len(files))]
        if is_video:
            arguments += ["-map", "[picture]", "-c:v", "libx264", "-crf", "20"]
            arguments += ["-preset", "veryfast", "-c:a", "aac", "-b:a", "192k"]
        else:
            arguments += ["-c:a", *MUSIC_CODECS[target]]
        arguments += ["-map", "[sound]", str(result)]
        run_ffmpeg(arguments, sum(lengths), report, cancelled, "Joining")
        if cancelled.is_set():
            raise Cancelled
        return move_to_folder(result, files[0].parent)


def song_steps(count: int) -> str:
    fitted = [f"[{number}:a:0]{SOUND}[s{number}]" for number in range(count)]
    inputs = "".join(f"[s{number}]" for number in range(count))
    return ";".join([*fitted, f"{inputs}concat=n={count}:v=0:a=1[sound]"])


def video_steps(details: list[str], lengths: list[float]) -> str:
    """Fits every video in the largest picture among them, with black bars where needed."""
    width, height = max(map(picture_size, details), key=lambda size: size[0] * size[1])
    rates = [float(rate) for text in details for rate in re.findall(r"([\d.]+) fps", text)[:1]]
    frames = min(max(rates, default=30), FASTEST_FRAMES)
    fit = f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    fit += f",pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={frames},format=yuv420p"
    steps, inputs = [], ""
    for number, (text, seconds) in enumerate(zip(details, lengths, strict=True)):
        silence = f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds}"
        sound = f"[{number}:a:0]{SOUND}" if "Audio: " in text else silence
        steps += [f"[{number}:v:0]{fit}[p{number}]", f"{sound}[s{number}]"]
        inputs += f"[p{number}][s{number}]"
    return ";".join([*steps, f"{inputs}concat=n={len(lengths)}:v=1:a=1[picture][sound]"])


def picture_size(details: str) -> tuple[int, int]:
    found = re.search(r"Video: .*?[ ,](\d{2,5})x(\d{2,5})", details)
    if not found:
        raise Failed("One of these videos has no picture.")
    width, height = (int(side) // 2 * 2 for side in found.groups())
    is_turned = re.search(r"rotation of -?(90|270)", details)
    return (height, width) if is_turned else (width, height)


def as_chapters(names: list[str], lengths: list[float]) -> str:
    lines, start = [";FFMETADATA1"], 0.0
    for name, seconds in zip(names, lengths, strict=True):
        title = re.sub(r"([=;#\\\n])", r"\\\1", name)
        times = f"START={round(start * 1000)}\nEND={round((start + seconds) * 1000)}"
        lines.append(f"[CHAPTER]\nTIMEBASE=1/1000\n{times}\ntitle={title}")
        start += seconds
    return "\n".join(lines)
