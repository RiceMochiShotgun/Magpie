import json
from base64 import b64decode, b64encode
from dataclasses import dataclass
from pathlib import Path

from magpie.files import write_safely
from magpie.work import Failed


@dataclass(frozen=True)
class Entry:
    path: Path
    length: str
    thumbnail: bytes = b""


def write_history(file: Path, entries: list[Entry]) -> None:
    content = [
        {
            "path": str(entry.path),
            "length": entry.length,
            "thumbnail": b64encode(entry.thumbnail).decode(),
        }
        for entry in entries
    ]
    write_safely(file, json.dumps(content))


def read_history(file: Path) -> list[Entry]:
    try:
        content = json.loads(file.read_text(encoding="utf-8"))
        return [
            Entry(Path(entry["path"]), entry["length"], b64decode(entry["thumbnail"]))
            for entry in content
        ]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Failed(f"{file.name} isn't a history that Magpie saved.") from error
