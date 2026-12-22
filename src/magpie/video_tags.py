import re
from pathlib import Path
from threading import Event

from magpie import tags
from magpie.ffmpeg import read_metadata, run_ffmpeg
from magpie.files import unfinished_folder
from magpie.tags import Tags

# Videos whose tags mutagen can't change.
SUFFIXES = (".mkv", ".webm")
KNOWN_SUFFIXES = (*tags.SUFFIXES, *SUFFIXES)
ESCAPED = re.compile(r"\\(.)", re.DOTALL)
LINE = re.compile(r"^((?:\\.|[^=\\\n])+)=((?:\\.|[^\\\n])*)$", re.MULTILINE | re.DOTALL)


def read_video_tags(file: Path, names: tuple[str, ...]) -> Tags:
    # Chapters and streams have titles too, but they come later.
    text = re.split(r"^\[", read_metadata(file), maxsplit=1, flags=re.MULTILINE)[0]
    found = {key.lower(): ESCAPED.sub(r"\1", value) for key, value in LINE.findall(text)}
    return {name: [found[name]] if name in found else [] for name in names}


def write_video_tags(file: Path, changes: Tags) -> None:
    """Copies the video with its new tags, which loses no quality, and swaps the two."""
    options = ["-i", str(file), "-map", "0", "-c", "copy"]
    for name, values in changes.items():
        # Some videos have names in capitals, and those would otherwise stay next to the new ones.
        options += ["-metadata", f"{name.upper()}=", "-metadata", f"{name}={''.join(values)}"]
    with unfinished_folder(file.parent) as unfinished:
        result = Path(unfinished) / file.name
        run_ffmpeg([*options, str(result)], None, lambda _: None, Event(), "Saving")
        result.replace(file)
