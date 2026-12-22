import base64
import math
from pathlib import Path

import mutagen
from mutagen.easyid3 import EasyID3
from mutagen.easymp4 import EasyMP4Tags
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, PictureType
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover

TagError = mutagen.MutagenError
Tags = dict[str, list[str]]
NAME_TAGS = ("artist", "title")
EDITABLE_TAGS = (*NAME_TAGS, "album", "date", "genre", "bpm")
SUFFIXES = (".mp3", ".m4a", ".opus", ".ogg", ".flac", ".mp4")
OGG_PICTURE = "metadata_block_picture"
# Magpie rounds a BPM itself, so one with decimals was chosen by someone. This tag remembers that.
CHOSEN_BPM = "chosenbpm"
MEASURING_ERROR = 0.08

EasyID3.RegisterTXXXKey(CHOSEN_BPM, CHOSEN_BPM)
EasyMP4Tags.RegisterFreeformKey(CHOSEN_BPM, CHOSEN_BPM)


def split_artist(name: str) -> tuple[str, str] | None:
    artist, _, title = map(str.strip, name.partition(" - "))
    return (artist, title) if artist and title else None


def tags_from_name(name: str) -> Tags | None:
    parts = split_artist(name)
    return {"artist": [parts[0]], "title": [parts[1]]} if parts else None


def read_tags(file: Path, names: tuple[str, ...] = EDITABLE_TAGS) -> Tags:
    """Every asked tag, with an empty list for the ones the file doesn't have."""
    tags = open_file(file, easy=True)
    return {name: [str(value) for value in tags.get(name) or []] for name in names}


def write_tags(file: Path, changes: Tags) -> None:
    tags = open_file(file, easy=True)
    if "bpm" in changes:
        bpm = changes["bpm"]
        changes = changes | {CHOSEN_BPM: bpm if bpm and "." in bpm[0] else []}
        # MP4 files can only hold a whole BPM.
        if bpm and isinstance(tags, MP4):
            changes["bpm"] = [str(round(float(bpm[0])))]
    for name, values in changes.items():
        if values:
            tags[name] = values
        elif name in tags:
            del tags[name]
    tags.save()


def read_bpm(tags: Tags) -> float | None:
    try:
        return float(tags["bpm"][0]) or None
    except (IndexError, ValueError):
        return None


def read_default_bpm(file: Path) -> float | None:
    """The BPM of a song at normal speed: whole, unless someone chose one with decimals."""
    tags = read_tags(file, ("bpm", CHOSEN_BPM))
    bpm = read_bpm(tags)
    chosen = read_bpm({"bpm": tags[CHOSEN_BPM]})
    # Another app may have changed the BPM since.
    if bpm and chosen and bpm in (chosen, round(chosen)):
        return chosen
    return whole_bpm(bpm) if bpm else None


def whole_bpm(bpm: float) -> float:
    """Rounds down, except when only a measuring error keeps it from the next whole number."""
    return float(math.floor(bpm + MEASURING_ERROR))


def bpm_text(bpm: float) -> str:
    return f"{bpm:.1f}".removesuffix(".0")


def read_cover(file: Path) -> bytes | None:
    song = open_file(file)
    if isinstance(song, FLAC):
        pictures = [picture.data for picture in song.pictures]
    elif isinstance(song, MP3):
        pictures = [picture.data for picture in (song.tags.getall("APIC") if song.tags else [])]
    elif isinstance(song, MP4):
        pictures = [bytes(picture) for picture in song.get("covr") or []]
    else:
        pictures = [Picture(base64.b64decode(text)).data for text in song.get(OGG_PICTURE) or []]
    return pictures[0] if pictures else None


def copy_cover(source: Path, result: Path) -> None:
    if cover := read_cover(source):
        write_cover(result, cover)


def write_cover(file: Path, jpeg: bytes) -> None:
    song = open_file(file)
    picture = Picture()
    picture.type, picture.mime, picture.data = PictureType.COVER_FRONT, "image/jpeg", jpeg
    if isinstance(song, FLAC):
        song.clear_pictures()
        song.add_picture(picture)
    elif isinstance(song, MP3):
        if song.tags is None:
            song.add_tags()
        song.tags.setall("APIC", [APIC(mime=picture.mime, type=picture.type, data=jpeg)])
    elif isinstance(song, MP4):
        song["covr"] = [MP4Cover(jpeg, MP4Cover.FORMAT_JPEG)]
    else:
        song[OGG_PICTURE] = [base64.b64encode(picture.write()).decode()]
    song.save()


def read_seconds(file: Path) -> float:
    return open_file(file).info.length


def open_file(file: Path, easy: bool = False) -> mutagen.FileType:
    song = mutagen.File(file, easy=easy)
    if song is None:
        raise TagError("this kind of file has no tags")
    return song
