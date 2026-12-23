import subprocess
from collections.abc import Callable
from pathlib import Path
from zipfile import ZipFile

import pytest
from helpers import wait_until
from PySide6.QtGui import QPixmap

from magpie import history_page
from magpie.ffmpeg import ffmpeg
from magpie.files import SavedFile
from magpie.history_page import HistoryPage


@pytest.fixture
def open_page(window: object, tmp_path: Path) -> Callable[[], HistoryPage]:
    return lambda: HistoryPage(tmp_path / "saved" / "history.json")


def add(page: HistoryPage, *files: Path) -> None:
    picture = QPixmap(96, 54)
    picture.fill("red")
    for file in files:
        file.write_text("song")
        page.add(SavedFile(file), picture, "3:21")


def titles(page: HistoryPage) -> list[str]:
    return [item.card().title for item in page.files.items]


def test_history_is_back_after_a_sudden_stop(open_page: Callable, tmp_path: Path) -> None:
    add(open_page(), tmp_path / "one.mp3", tmp_path / "two.mp3")
    # The first page was never closed.
    page = open_page()
    assert titles(page) == ["two", "one"]
    assert page.files.items[0].length == "3:21"
    assert page.files.items[0].thumbnail.width() == 96

    (tmp_path / "one.mp3").unlink()
    assert "Missing" in open_page().files.items[1].card().detail


def test_clearing_keeps_files_and_can_be_undone(open_page: Callable, tmp_path: Path) -> None:
    page = open_page()
    add(page, tmp_path / "one.mp3")
    page.clear()
    assert titles(open_page()) == []
    assert (tmp_path / "one.mp3").exists()
    page.undo.click()
    assert titles(page) == titles(open_page()) == ["one"]


def test_histories_can_be_saved_and_loaded(
    open_page: Callable, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = open_page()
    add(page, tmp_path / "one.mp3")
    chosen = staticmethod(lambda *_: (str(tmp_path / "party"), ""))
    monkeypatch.setattr(history_page.QFileDialog, "getSaveFileName", chosen)
    page.choose_save()
    page.clear()
    add(page, tmp_path / "two.mp3")
    page.load(tmp_path / "party.json")
    page.load(tmp_path / "party.json")
    assert titles(page) == ["two", "one"]
    page.load(tmp_path / "two.mp3")
    assert "isn't a history" in page.notice.message.text()


def test_damaged_history_is_put_aside(open_page: Callable, tmp_path: Path) -> None:
    add(open_page(), tmp_path / "one.mp3")
    file = tmp_path / "saved" / "history.json"
    file.write_text("half of a hist")
    assert titles(open_page()) == []
    assert file.with_suffix(".damaged").read_text() == "half of a hist"


def test_finished_downloads_are_packed(
    open_page: Callable, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = open_page()
    add(page, tmp_path / "one.mp3", tmp_path / "two.mp3")
    chosen = staticmethod(lambda *_: (str(tmp_path / "all.zip"), ""))
    monkeypatch.setattr(history_page.QFileDialog, "getSaveFileName", chosen)
    page.pack.click()
    wait_until(lambda: not page.packing.is_running)
    with ZipFile(tmp_path / "all.zip") as archive:
        assert sorted(archive.namelist()) == ["one.mp3", "two.mp3"]


def test_search_looks_at_names_and_tags(open_page: Callable, tmp_path: Path) -> None:
    page = open_page()
    add(page, tmp_path / "one.mp3", tmp_path / "two.mp4", tmp_path / "gone.mp3")
    (tmp_path / "gone.mp3").unlink()
    make = [ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1"]
    subprocess.run([*make, "-metadata", "artist=Someone", str(tmp_path / "one.mp3")], check=True)

    def shown() -> list[str]:
        return [item.card().title for item in page.view.shown_items()]

    page.search.setText("someone")
    wait_until(lambda: shown() == ["one"])
    page.view.selectAll()
    page.search.setText("")
    assert [item.file.name for item in page.view.selected_items()] == ["one"]
    page.choose_kind("Videos")
    assert shown() == ["two"]
    # Hidden files must not be renamed or packed along.
    assert not page.view.selected_items()
    page.choose_kind("Missing files")
    assert shown() == ["gone"]
