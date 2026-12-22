from pathlib import Path
from threading import Event
from zipfile import ZipFile

from magpie.files import SavedFile, pack_files, safe_name


def song(folder: Path, name: str) -> SavedFile:
    path, lyrics = folder / f"{name}.mp3", folder / f"{name}.lrc"
    path.write_text(name)
    lyrics.write_text(name)
    return SavedFile(path)


def names(folder: Path) -> list[str]:
    return sorted(file.name for file in folder.iterdir())


def test_lyrics_are_renamed_with_the_song(tmp_path: Path) -> None:
    song(tmp_path, "one").rename("Artist - one")
    assert names(tmp_path) == ["Artist - one.lrc", "Artist - one.mp3"]


def test_renaming_never_overwrites(tmp_path: Path) -> None:
    song(tmp_path, "one")
    second = song(tmp_path, "two")
    second.rename("one")
    assert second.name == "one (2)"
    assert second.path.read_text() == second.lyrics.read_text() == "two"


def test_only_changing_case_keeps_the_name_clean(tmp_path: Path) -> None:
    saved = song(tmp_path, "one")
    saved.rename("One")
    assert saved.name == "One"


def test_empty_or_unchanged_names_do_nothing(tmp_path: Path) -> None:
    saved = song(tmp_path, "one")
    for name in ("", "  ", "...", "one"):
        saved.rename(name)
    assert names(tmp_path) == ["one.lrc", "one.mp3"]


def test_names_work_on_windows() -> None:
    assert safe_name('AC/DC: "Live"? ') == "AC_DC_ _Live__"
    assert safe_name("Wait for it...") == "Wait for it"


def test_packing_keeps_lyrics_and_equal_names_apart(tmp_path: Path) -> None:
    (tmp_path / "other").mkdir()
    files = [song(tmp_path, "one").path, song(tmp_path / "other", "one").path]
    result = pack_files(files, tmp_path / "all.zip", lambda _: None, Event())
    with ZipFile(result) as archive:
        packed = sorted(archive.namelist())
    assert packed == ["one (2).lrc", "one (2).mp3", "one.lrc", "one.mp3"]
    assert not list(tmp_path.glob(".unfinished-*"))
