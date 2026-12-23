import math
import re
from dataclasses import dataclass, replace
from pathlib import Path

from magpie.ffmpeg import read_details, read_subtitles
from magpie.files import SavedFile
from magpie.lyrics import TIME, timestamp

# A line stays on screen until the next one, but not through a long pause.
LONGEST_LINE_SECONDS = 6
CLOCK = re.compile(r"[\[(]?\b(?:(\d+):)?(\d{1,3}):(\d{2}(?:[.,]\d+)?)\b[\])]?")
SRT_TIMES = re.compile(r"(\S+) --> (\S+)")
STYLING = re.compile(r"<[^>]*>|\{\\[^}]*\}")
CHAPTER = re.compile(
    r"Chapter #\S+ start ([\d.]+), end [\d.]+(?:\s+Metadata:\s+title\s+: ([^\n]*))?"
)
NUMBERING = re.compile(r"^\d{1,3}[.)]\s+")


# Cue points with this change are never hidden.
ALWAYS_KEPT = math.inf


@dataclass(frozen=True)
class Mark:
    """A moment in a file with its text, or a line that still needs its moment."""

    seconds: float | None
    text: str
    end: float | None = None
    # How clearly the song changes here, for cue points that Magpie found itself.
    change: float = 0

    @property
    def is_found(self) -> bool:
        return self.change > 0

    def kept(self) -> "Mark":
        """The same mark, but a cue point is never hidden again, because someone changed it."""
        return replace(self, change=ALWAYS_KEPT) if self.is_found else self


def in_order(marks: list[Mark]) -> list[Mark]:
    return sorted(marks, key=lambda mark: (mark.seconds is None, mark.seconds or 0))


def numbered(marks: list[Mark]) -> list[Mark]:
    """Names every unnamed part after its place."""
    return [
        replace(mark, text=str(place)) if not mark.text or mark.text.isdigit() else mark
        for place, mark in enumerate(in_order(marks), start=1)
    ]


def with_numbered_cue_points(marks: list[Mark]) -> list[Mark]:
    cue_points = numbered([mark for mark in marks if mark.is_found])
    return in_order([*(mark for mark in marks if not mark.is_found), *cue_points])


def cut_marks(marks: list[Mark], start: float, end: float) -> list[Mark]:
    """The lines that are still there after cutting, at their new times."""
    kept = [m for m in marks if (m.end or m.seconds + 0.01) > start and m.seconds < end]
    return [
        replace(m, seconds=max(m.seconds - start, 0), end=m.end and min(m.end, end) - start)
        for m in kept
    ]


def parse_clock(text: str) -> float | None:
    found = CLOCK.search(text)
    if not found:
        return None
    hours, minutes, seconds = found.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds.replace(",", "."))


def parse_lines(text: str) -> list[Mark]:
    """Reads a tracklist, timed lyrics or plain lines."""
    marks = []
    for line in map(str.strip, text.splitlines()):
        times = [parse_clock(f"{minutes}:{seconds}") for minutes, seconds in TIME.findall(line)]
        if times:
            marks += [Mark(time, TIME.sub("", line).strip()) for time in times]
        elif line and not re.fullmatch(r"\[\w+:.*\]", line):
            name = NUMBERING.sub("", CLOCK.sub("", line, count=1).strip(" -–—|\t"))
            time = parse_clock(line)
            marks.append(Mark(time, name if time is not None else line))
    return in_order(marks)


def read_chapters(file: Path) -> list[Mark]:
    found = CHAPTER.findall(read_details(file))
    return numbered([Mark(float(start), title.strip()) for start, title in found])


def read_words(file: Path) -> list[Mark]:
    """The lyrics next to a song, or the subtitles in or next to a video."""
    lyrics = SavedFile(file).lyrics
    if lyrics.exists():
        return read_word_file(lyrics)
    beside = next(
        (file.with_suffix(s) for s in (".srt", ".vtt") if file.with_suffix(s).exists()), file
    )
    return parse_srt(read_subtitles(beside))


def read_word_file(file: Path) -> list[Mark]:
    if file.suffix.lower() == ".lrc":
        return parse_lines(file.read_text(encoding="utf-8-sig", errors="replace"))
    return parse_srt(read_subtitles(file))


def parse_srt(text: str) -> list[Mark]:
    marks = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        times = SRT_TIMES.search(block)
        if not times:
            continue
        words = STYLING.sub("", " ".join(block[times.end() :].split()))
        marks.append(Mark(parse_clock(times[1]), words, parse_clock(times[2])))
    return in_order(marks)


def as_lyrics(marks: list[Mark]) -> str:
    return "".join(f"{timestamp(mark.seconds)}{mark.text}\n" for mark in in_order(marks))


def as_srt(marks: list[Mark]) -> str:
    marks = in_order(marks)
    blocks = []
    for number, mark in enumerate(marks, start=1):
        later = [other.seconds for other in marks if other.seconds > mark.seconds]
        end = mark.end if mark.end and mark.end > mark.seconds else None
        end = min([end or mark.seconds + LONGEST_LINE_SECONDS, *later[:1]])
        blocks.append(f"{number}\n{srt_time(mark.seconds)} --> {srt_time(end)}\n{mark.text}\n")
    return "\n".join(blocks)


def srt_time(seconds: float) -> str:
    whole, thousandths = divmod(round(seconds * 1000), 1000)
    return f"{whole // 3600:02}:{whole // 60 % 60:02}:{whole % 60:02},{thousandths:03}"


def precise_clock(seconds: float) -> str:
    tenths = round(seconds * 10)
    minutes, tenths = divmod(tenths, 600)
    hours, minutes = divmod(minutes, 60)
    start = f"{hours}:{minutes:02}" if hours else str(minutes)
    return f"{start}:{tenths // 10:02}.{tenths % 10}"
