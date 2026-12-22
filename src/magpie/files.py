import re
from dataclasses import dataclass
from itertools import chain, count
from pathlib import Path
from tempfile import TemporaryDirectory

LYRICS = ".lrc"


def unfinished_folder(folder: Path) -> TemporaryDirectory:
    # The system's temporary folder can be in memory, which is too small for long videos.
    folder.mkdir(parents=True, exist_ok=True)
    return TemporaryDirectory(prefix=".unfinished-", dir=folder, ignore_cleanup_errors=True)


def unused_name(folder: Path, name: str, *suffixes: str) -> str:
    candidates = chain([name], (f"{name} ({number})" for number in count(2)))
    return next(
        candidate
        for candidate in candidates
        if not any((folder / f"{candidate}{suffix}").exists() for suffix in suffixes)
    )


def move_to_folder(file: Path, folder: Path) -> Path:
    return file.rename(folder / f"{unused_name(folder, file.stem, file.suffix)}{file.suffix}")


def safe_name(text: str) -> str:
    """Swaps out what Windows forbids, so names work on both systems."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip().rstrip(".")


@dataclass(eq=False)
class SavedFile:
    path: Path

    @property
    def lyrics(self) -> Path:
        return self.path.with_suffix(LYRICS)

    @property
    def name(self) -> str:
        return self.path.stem

    def rename(self, wanted: str) -> None:
        name = safe_name(wanted)
        if name in ("", self.name):
            return
        # Virtual DJ finds lyrics by name, so they always move together.
        lyrics = self.lyrics if self.lyrics.exists() else None
        suffixes = [self.path.suffix, *([LYRICS] if lyrics else [])]
        only_case_changes = name.lower() == self.name.lower()
        if not only_case_changes:
            name = unused_name(self.path.parent, name, *suffixes)
        self.path = self.path.rename(self.path.with_name(f"{name}{self.path.suffix}"))
        if lyrics:
            lyrics.rename(self.lyrics)
