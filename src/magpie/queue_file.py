import json
from dataclasses import asdict, dataclass
from pathlib import Path

from magpie.downloader import Choices, Media
from magpie.files import write_safely


@dataclass(frozen=True)
class QueuedDownload:
    media: Media
    choices: Choices
    # False while the link still has to be looked up.
    is_found: bool
    whole_playlist: bool = False
    is_from_check: bool = False
    # Holds what was downloaded before a pause.
    unfinished: Path | None = None


def write_queue(file: Path, queue: list[QueuedDownload]) -> None:
    write_safely(file, json.dumps([asdict(item) for item in queue], default=str, indent=1))


def read_queue(file: Path) -> list[QueuedDownload]:
    if not file.exists():
        return []
    try:
        return [
            QueuedDownload(
                Media(**saved["media"]),
                Choices.from_saved(saved["choices"]),
                saved["is_found"],
                saved["whole_playlist"],
                saved["is_from_check"],
                Path(saved["unfinished"]) if saved["unfinished"] else None,
            )
            for saved in json.loads(file.read_text(encoding="utf-8"))
        ]
    except (OSError, ValueError, KeyError, TypeError):
        # Kept, so that nothing is lost for good when it can't be read.
        file.replace(file.with_suffix(".damaged"))
        return []
