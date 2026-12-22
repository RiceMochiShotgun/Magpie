import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from magpie import app, pdf_page, songs_page
from magpie.cards import Action
from magpie.ffmpeg import ffmpeg
from magpie.files import SavedFile
from magpie.pdf import list_pages
from magpie.tags import read_cover, read_tags
from magpie.work import Failed


def wait_until(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not is_done():
        QApplication.processEvents()
        assert time.monotonic() < deadline
        time.sleep(0.005)


@pytest.fixture
def songs(tmp_path: Path) -> list[Path]:
    files = [tmp_path / "Someone - One.mp3", tmp_path / "Someone - Two.m4a"]
    for file in files:
        command = [ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=6"]
        subprocess.run([*command, "-metadata", "album=Old", str(file)], check=True)
    return files


@pytest.fixture
def page(window: app.Window, songs: list[Path]) -> songs_page.SongsPage:
    window.show_page(app.SCREEN_NAMES.index("Songs"))
    window.songs.add_files(songs)
    wait_until(lambda: not window.songs.loading.is_running)
    return window.songs


def save(page: songs_page.SongsPage) -> None:
    page.save.click()
    wait_until(lambda: not page.saving.is_running)


def test_same_tag_and_cover_go_into_many_songs(
    page: songs_page.SongsPage, songs: list[Path], tmp_path: Path
) -> None:
    Image.new("RGB", (30, 20), "red").save(tmp_path / "cover.webp")
    page.edit.click()
    page.panel.change("album", "New")
    page.panel.change("bpm", "100")
    page.panel.double.click()
    page.use_cover(tmp_path / "cover.webp")
    assert page.save.text() == "Save 2 songs"
    assert read_tags(songs[0])["album"] == ["Old"]

    save(page)
    for song in songs:
        assert read_tags(song)["album"] == ["New"]
        assert read_tags(song)["bpm"] == ["200"]
        assert read_cover(song)
    assert not page.save.isEnabled()


def test_found_bpm_and_lyrics_wait_for_saving(
    page: songs_page.SongsPage, songs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def lyrics(artist: str, title: str, _: float) -> str:
        if title == "Two":
            raise Failed("No timed lyrics found.")
        return f"[00:01.00]{artist}"

    monkeypatch.setattr(songs_page, "find_lyrics", lyrics)
    monkeypatch.setattr(songs_page, "find_tempo", lambda _: 104.5)
    for button in (page.find_bpm, page.find_lyrics):
        button.click()
        wait_until(lambda: not page.finding.is_running)
    first, second = page.songs.items
    assert "BPM, Lyrics" in first.card().detail
    assert second.card().detail == "No timed lyrics found."
    assert not songs[0].with_suffix(".lrc").exists()

    save(page)
    assert songs[0].with_suffix(".lrc").read_text() == "[00:01.00]Someone"
    assert read_tags(songs[0])["bpm"] == ["104.5"]


def test_discarding_leaves_songs_alone(page: songs_page.SongsPage, songs: list[Path]) -> None:
    before = songs[0].read_bytes()
    page.edit.click()
    page.panel.change("artist", "Wrong")
    page.discard.click()
    assert not page.changed_songs()
    assert songs[0].read_bytes() == before


def test_history_opens_files_in_the_other_screens(window: app.Window, songs: list[Path]) -> None:
    for song in songs:
        window.history.add(SavedFile(song), None, "")
    window.history.view.selectAll()
    window.history.fill_open_menu()
    assert [a.text() for a in window.history.open_in.menu().actions()] == ["Songs", "Convert"]
    window.history.request_open("Songs")
    assert window.pages.currentWidget() is window.songs
    assert len(window.songs.songs.items) == 2


def test_editor_saves_a_song_at_a_target_bpm(window: app.Window, songs: list[Path]) -> None:
    editor = window.editor
    editor.add_files(songs[:1])
    wait_until(lambda: not editor.loading.is_running)
    assert not editor.save.isEnabled()
    editor.use_bpm(100)
    editor.use_target_bpm("125")
    editor.trim_bar.move_handle("start", 1)
    editor.trim_bar.move_handle("end", 3.5)
    assert editor.edit().seconds == pytest.approx(2)
    editor.save.click()
    wait_until(lambda: not editor.saving.is_running)
    assert songs[0].with_name("Someone - One (edited).mp3").exists()
    editor.undo_all()
    assert not editor.save.isEnabled()


def test_video_speed_locks_onto_quarters(window: app.Window, tmp_path: Path) -> None:
    file = tmp_path / "clip.mp4"
    pattern = ["-f", "lavfi", "-i", "testsrc=duration=2:size=64x36:rate=5"]
    subprocess.run([ffmpeg(), "-loglevel", "error", *pattern, str(file)], check=True)
    window.editor.add_files([file])
    slider = window.editor.speed_slider
    speeds = []
    for value in range(slider.minimum(), slider.maximum() + 1):
        slider.setValue(value)
        speeds.append(window.editor.speed)
    assert speeds == [step / 4 for step in range(1, 13)]


def test_pdf_pages_can_be_changed_and_saved(
    window: app.Window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    picture = tmp_path / "photo.jpg"
    Image.new("RGB", (40, 30), "red").save(picture)
    page = window.pdf
    page.add_files([picture, picture, tmp_path / "notes.txt"])
    wait_until(lambda: not page.opening.is_running)
    assert "notes.txt" in page.notice.message.text()
    page.view.setCurrentIndex(page.pages.index(0))
    page.turn_pages()
    assert [item.page.quarter_turns for item in page.pages.items] == [1, 0]
    page.view.clearSelection()

    result = tmp_path / "all.pdf"
    chosen = staticmethod(lambda *_: (str(tmp_path / "all"), ""))
    monkeypatch.setattr(pdf_page.QFileDialog, "getSaveFileName", chosen)
    page.save_as(pdf_page.ONE_PDF)
    wait_until(lambda: not page.saving.is_running)
    assert len(list_pages(result)) == 2
    page.save_as(pdf_page.PICTURES)
    wait_until(lambda: not page.saving.is_running)
    assert len(list((tmp_path / "photo pages").iterdir())) == 2
    page.view.setCurrentIndex(page.pages.index(0))
    page.delete_pages()
    assert len(page.pages.items) == 1


def test_removing_a_song_from_the_list_keeps_the_file(
    page: songs_page.SongsPage, songs: list[Path]
) -> None:
    page.perform(page.songs.items[0], Action.REMOVE)
    assert len(page.songs.items) == 1
    assert songs[0].exists()
