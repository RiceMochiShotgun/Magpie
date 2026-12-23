import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from math import ceil
from pathlib import Path
from threading import Event

from magpie.ffmpeg import length_in_seconds, run_ffmpeg
from magpie.work import Failed, Progress

MEGABYTE = 1_000_000
# The file itself needs a little space around the picture and sound.
USABLE_SHARE = 0.97
HEIGHTS = (1080, 720, 480, 360, 240)
# Kilobits a second of sound, for videos with at least this much in total.
SOUND_FOR_TOTAL = {800: 128, 400: 96, 0: 48}
SMALLEST_PICTURE = 100
# Bits for each pixel of each frame. Less looks blocky, and more adds nothing visible.
FEWEST_BITS, MOST_BITS = 0.05, 0.15


@dataclass(frozen=True)
class Plan:
    picture: float
    sound: int
    # The shorter side of the picture, or nothing when it can stay as it is.
    height: int | None = None


def plan_for(details: str, megabytes: float) -> Plan:
    """How to fit a video in a size. Fails when it would look too bad."""
    seconds = length_in_seconds(details)
    size = re.search(r"Video: .*?[ ,](\d{2,5})x(\d{2,5})", details)
    if not seconds or not size:
        raise Failed("The length of this video can't be read.")
    total = megabytes * MEGABYTE * 8 / 1000 / seconds * USABLE_SHARE
    sound = next(sound for least, sound in SOUND_FOR_TOTAL.items() if total >= least)
    picture = total - sound
    if picture < SMALLEST_PICTURE:
        least = (SMALLEST_PICTURE + sound) * seconds * 1000 / 8 / MEGABYTE / USABLE_SHARE
        raise Failed(f"Too long for {megabytes:g} MB, it needs at least {ceil(least)} MB")
    longer, shorter = sorted(map(int, size.groups()), reverse=True)
    rate = re.search(r"([\d.]+) fps", details)
    pixels_per_height = longer / shorter * float(rate[1] if rate else 30)
    heights = [shorter, *(height for height in HEIGHTS if height < shorter)]
    fitting = (h for h in heights if picture * 1000 >= FEWEST_BITS * h * h * pixels_per_height)
    height = next(fitting, heights[-1])
    enough = MOST_BITS * height * height * pixels_per_height / 1000
    return Plan(min(picture, enough), sound, height if height < shorter else None)


def shrink(
    source: Path,
    result: Path,
    details: str,
    megabytes: float,
    report: Callable[[Progress], None],
    cancelled: Event,
) -> None:
    plan = plan_for(details, megabytes)
    while True:
        encode_twice(source, result, details, plan, report, cancelled)
        share = result.stat().st_size / (megabytes * MEGABYTE)
        if share <= 1:
            return
        # Very short videos can end up a little larger than asked.
        plan = replace(plan, picture=plan.picture / share * 0.95)


def encode_twice(
    source: Path,
    result: Path,
    details: str,
    plan: Plan,
    report: Callable[[Progress], None],
    cancelled: Event,
) -> None:
    """The first time only measures, so that the second can spread the size over the video."""
    size = "trunc(iw/2)*2:trunc(ih/2)*2"
    if plan.height:
        size = f"'if(gt(iw,ih),-2,{plan.height})':'if(gt(iw,ih),{plan.height},-2)'"
    video = ["-c:v", "libx264", "-preset", "fast", "-b:v", f"{plan.picture:.0f}k"]
    video += ["-vf", f"scale={size}", "-pix_fmt", "yuv420p"]
    video += ["-passlogfile", str(result.with_name("measured"))]
    sound = ["-map", "0:a:0?", "-c:a", "aac", "-b:a", f"{plan.sound}k", "-ac", "2"]
    first = ["-pass", "1", "-an", "-f", "null", "-"]
    for number, options in enumerate((first, [*sound, "-pass", "2", str(result)])):

        def report_half(progress: Progress, done: int = number) -> None:
            report(replace(progress, fraction=(done + (progress.fraction or 0)) / 2))

        arguments = ["-y", "-i", str(source), "-map", "0:v:0", *video, *options]
        run_ffmpeg(arguments, length_in_seconds(details), report_half, cancelled, "Shrinking")
