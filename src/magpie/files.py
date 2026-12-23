import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from itertools import chain, count
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import uuid4
from zipfile import ZIP_STORED, ZipFile

from magpie.work import Cancelled, Progress

LYRICS = ".lrc"
UNFINISHED = ".unfinished-"


def unfinished_folder(folder: Path) -> TemporaryDirectory:
    # The system's temporary folder can be in memory, which is too small for long videos.
    folder.mkdir(parents=True, exist_ok=True)
    return TemporaryDirectory(prefix=UNFINISHED, dir=folder, ignore_cleanup_errors=True)


def lasting_unfinished_folder(folder: Path) -> Path:
    """A hidden folder for a download that can be paused, so it stays until someone deletes it."""
    return folder / f"{UNFINISHED}{uuid4().hex[:12]}"


def delete_unfinished(folder: Path) -> None:
    # The path may come from a saved file, so nothing else can ever be deleted here.
    if folder.name.startswith(UNFINISHED.rstrip("-")):
        shutil.rmtree(folder, ignore_errors=True)


def unused_name(folder: Path, name: str, *suffixes: str) -> str:
    return unused(
        name, lambda name: any((folder / f"{name}{suffix}").exists() for suffix in suffixes)
    )


def unused(name: str, is_used: Callable[[str], bool]) -> str:
    candidates = chain([name], (f"{name} ({number})" for number in count(2)))
    return next(candidate for candidate in candidates if not is_used(candidate))


def move_to_folder(file: Path, folder: Path) -> Path:
    return file.rename(folder / f"{unused_name(folder, file.stem, file.suffix)}{file.suffix}")


def write_safely(file: Path, text: str) -> None:
    """Replaces a file in one step, so a crash can't leave half of it."""
    file.parent.mkdir(parents=True, exist_ok=True)
    unfinished = file.with_name(f"{file.name}.unfinished")
    unfinished.write_text(text, encoding="utf-8")
    unfinished.replace(file)


def pack_files(
    files: list[Path], result: Path, on_progress: Callable[[Progress], None], cancelled: Event
) -> Path:
    """Puts files into one ZIP, together with the lyrics of songs."""
    names: set[str] = set()
    everything = [part for file in files for part in (file, SavedFile(file).lyrics)]
    present = [file for file in everything if file.exists()]
    with unfinished_folder(result.parent) as unfinished:
        packed = Path(unfinished) / result.name
        # Media files are already compressed, so trying again only costs time.
        with ZipFile(packed, "w", ZIP_STORED) as archive:
            for number, file in enumerate(present):
                if cancelled.is_set():
                    raise Cancelled
                on_progress(Progress("Packing", number / len(present)))
                name = unused(file.stem, lambda n, s=file.suffix: f"{n}{s}" in names)
                names.add(f"{name}{file.suffix}")
                archive.write(file, f"{name}{file.suffix}")
        return packed.replace(result)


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
