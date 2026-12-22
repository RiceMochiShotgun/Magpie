"""Cue points in the format Serato stores in MP3 files, which Virtual DJ can import.

Described at https://github.com/Holzhaus/serato-tags/blob/main/docs/serato_markers2.md
"""

import base64
import struct
from dataclasses import dataclass
from pathlib import Path

from mutagen.id3 import GEOB, ID3, ID3NoHeaderError

from magpie.marks import Mark
from magpie.work import Failed

FRAME = "Serato Markers2"
VERSION = b"\x01\x01"
SMALLEST_SIZE = 470
LINE_LENGTH = 72
SLOTS = range(8)
LONGEST_NAME = 50
CUE = ">xBIx3s2x"
# Tells the cues that Magpie added apart from the ones someone else set.
OWN_COLOR = bytes.fromhex("e58b8b")


@dataclass(frozen=True)
class Entry:
    kind: bytes
    data: bytes

    @property
    def slot(self) -> int | None:
        return self.data[1] if self.kind == b"CUE" else None

    @property
    def is_own(self) -> bool:
        return self.kind == b"CUE" and struct.unpack_from(CUE, self.data)[2] == OWN_COLOR


def can_hold_cues(song: Path) -> bool:
    return song.suffix.lower() == ".mp3"


def read_own_cues(song: Path) -> list[float]:
    """The seconds of the cue points that were saved here before."""
    if not can_hold_cues(song):
        return []
    entries = read_entries(read_id3(song))
    return [struct.unpack_from(CUE, entry.data)[1] / 1000 for entry in entries if entry.is_own]


def write_cues(song: Path, moments: list[Mark]) -> int:
    """Replaces the cue points saved here before and leaves every other one alone."""
    tags = read_id3(song)
    before = read_entries(tags)
    kept = [entry for entry in before if not entry.is_own]
    free = [slot for slot in SLOTS if slot not in {entry.slot for entry in kept}]
    largest = sorted(moments, key=lambda mark: -mark.change)[: len(free)]
    chosen = sorted(largest, key=lambda mark: mark.seconds)
    added = [cue_entry(slot, mark) for slot, mark in zip(free, chosen, strict=False)]
    if [*kept, *added] != before:
        tags.setall(f"GEOB:{FRAME}", [as_frame([*kept, *added])])
        tags.save(song)
    return len(added)


def cue_entry(slot: int, mark: Mark) -> Entry:
    name = mark.text.encode()[:LONGEST_NAME].decode(errors="ignore").encode()
    data = struct.pack(CUE, slot, round(mark.seconds * 1000), OWN_COLOR)
    return Entry(b"CUE", data + name + b"\0")


def read_id3(song: Path) -> ID3:
    try:
        return ID3(song)
    except ID3NoHeaderError:
        return ID3()


def read_entries(tags: ID3) -> list[Entry]:
    frames = tags.getall(f"GEOB:{FRAME}")
    if not frames:
        return []
    try:
        text = frames[0].data.removeprefix(VERSION).split(b"\0")[0].replace(b"\n", b"")
        # Serato leaves out padding, and sometimes one more letter.
        padding = b"A==" if len(text) % 4 == 1 else b"=" * (-len(text) % 4)
        content = base64.b64decode(text + padding).removeprefix(VERSION)
        entries = []
        while content.strip(b"\0"):
            kind, _, rest = content.partition(b"\0")
            [length] = struct.unpack_from(">I", rest)
            is_short_cue = kind == b"CUE" and length <= struct.calcsize(CUE)
            if is_short_cue or len(rest) < 4 + length:
                raise ValueError("The entry is cut off.")
            entries.append(Entry(kind, rest[4 : 4 + length]))
            content = rest[4 + length :]
        return entries
    except (ValueError, struct.error) as error:
        raise Failed(
            "The cue points in this song can't be read, so they were left alone."
        ) from error


def as_frame(entries: list[Entry]) -> GEOB:
    parts = [
        entry.kind + b"\0" + struct.pack(">I", len(entry.data)) + entry.data for entry in entries
    ]
    content = VERSION + b"".join(parts) + b"\0"
    text = base64.b64encode(content).replace(b"=", b"A")
    lines = [text[start : start + LINE_LENGTH] for start in range(0, len(text), LINE_LENGTH)]
    data = (VERSION + b"\n".join(lines)).ljust(SMALLEST_SIZE, b"\0")
    return GEOB(encoding=0, mime="application/octet-stream", filename="", desc=FRAME, data=data)
