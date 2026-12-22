from pathlib import Path

import mutagen

TagError = mutagen.MutagenError
Tags = dict[str, list[str]]
NAME_TAGS = ("artist", "title")


def split_artist(name: str) -> tuple[str, str] | None:
    artist, _, title = map(str.strip, name.partition(" - "))
    return (artist, title) if artist and title else None


def tags_from_name(name: str) -> Tags | None:
    parts = split_artist(name)
    return {"artist": [parts[0]], "title": [parts[1]]} if parts else None


def read_name_tags(file: Path) -> Tags:
    tags = open_tags(file)
    return {tag: list(tags[tag]) for tag in NAME_TAGS if tag in tags}


def write_name_tags(file: Path, wanted: Tags) -> None:
    tags = open_tags(file)
    for tag in NAME_TAGS:
        if tag in wanted:
            tags[tag] = wanted[tag]
        elif tag in tags:
            del tags[tag]
    tags.save()


def open_tags(file: Path) -> mutagen.FileType:
    tags = mutagen.File(file, easy=True)
    if tags is None:
        raise TagError("this kind of file has no tags")
    return tags
