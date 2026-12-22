import subprocess
from pathlib import Path

import pytest
from helpers import wait_until
from PIL import Image
from PySide6.QtWidgets import QApplication

from magpie import app, editor_page, pdf_page, songs_page
from magpie.cards import Action
from magpie.cues import read_own_cues
from magpie.editor_page import EditorPage
from magpie.ffmpeg import ffmpeg
from magpie.files import SavedFile
from magpie.marks import Mark
from magpie.pdf import list_pages
from magpie.tags import read_cover, read_tags
from magpie.work import Failed


@pytest.fixture
def songs(tmp_path: Path) -> list[Path]:
    files = [tmp_path / "Someone - One.mp3", tmp_path / "Someone - Two.m4a"]
    for file in files:
        command = [ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=6"]
        subprocess.run([*command, "-metadata", "album=Old", str(file)], check=True)
    return files


@pytest.fixture
def page(window: app.Window, songs: list[Path]) -> songs_page.SongsPage:
    window.show_page(app.SCREEN_NAMES.index("Tools"))
    window.tools.songs.add_files(songs)
    wait_until(lambda: not window.tools.songs.loading.is_running)
    return window.tools.songs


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
    assert read_tags(songs[0])["bpm"] == ["104"]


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
    assert window.tools.songs.isVisible()
    assert len(window.tools.songs.songs.items) == 2


def test_editor_saves_a_song_at_a_target_bpm(window: app.Window, songs: list[Path]) -> None:
    editor = window.editor
    editor.add_files(songs[:1])
    wait_until(lambda: not editor.loading.is_running)
    assert not editor.save.isEnabled()
    editor.edit_panel.use_bpm(100)
    editor.edit_panel.use_target_bpm("125")
    editor.trim_bar.move_handle("start", 1)
    editor.trim_bar.move_handle("end", 3.5)
    assert editor.edit().seconds == pytest.approx(2)
    editor.save.click()
    wait_until(lambda: not editor.saving.is_running)
    assert songs[0].with_name("Someone - One (edited).mp3").exists()
    editor.undo_all()
    assert not editor.save.isEnabled()


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    file = tmp_path / "clip.mp4"
    pattern = ["-f", "lavfi", "-i", "testsrc=duration=6:size=64x36:rate=5"]
    subprocess.run([ffmpeg(), "-loglevel", "error", *pattern, str(file)], check=True)
    return file


@pytest.fixture
def editor(window: app.Window) -> EditorPage:
    window.show_page(app.SCREEN_NAMES.index("Editor"))
    return window.editor


def open_in(editor: EditorPage, file: Path) -> None:
    editor.add_files([file])
    wait_until(lambda: not editor.loading.is_running)


def test_song_goes_back_to_its_normal_tempo(editor: EditorPage, songs: list[Path]) -> None:
    open_in(editor, songs[0])
    panel = editor.edit_panel
    editor.use_heard(104.7)
    assert panel.bpm_field.text() == "104"
    assert panel.normal_speed.isHidden()
    editor.trim_bar.move_handle("start", 1)
    panel.volume_slider.setValue(50)
    panel.use_target_bpm("121.5")
    assert panel.speed == pytest.approx(121.5 / 104)
    panel.normal_speed.click()
    assert (panel.speed, panel.volume, editor.trim_bar.start) == (1, 0.5, 1)
    assert panel.bpm_field.text() == "104"


def test_default_bpm_can_be_set_by_hand(editor: EditorPage, songs: list[Path]) -> None:
    open_in(editor, songs[0])
    panel = editor.edit_panel
    editor.use_heard(104.7)
    panel.speed_slider.setValue(110)
    panel.default_button.click()
    panel.default_field.setText("104.5")
    panel.default_field.editingFinished.emit()
    assert (panel.speed, panel.bpm, editor.edit().bpm) == (1.1, 104.5, 104.5)
    assert panel.default_field.isHidden()
    open_in(editor, songs[0])
    assert (panel.speed, panel.bpm_field.text()) == (1, "104.5")


def test_second_video_of_the_same_size_is_shown(editor: EditorPage, clip: Path) -> None:
    for _ in range(2):
        open_in(editor, clip)
        wait_until(lambda: not editor.view.video.size().isEmpty())


def test_speed_moves_freely_but_settles_on_quarters(editor: EditorPage, clip: Path) -> None:
    open_in(editor, clip)
    slider = editor.edit_panel.speed_slider
    values = {slider.value_at(x) for x in range(slider.width())}
    assert {25, 50, 75, 100, 150, 300} <= values
    assert 24 not in values and 101 not in values
    assert len(values) > 40


def test_marked_parts_are_saved_separately(editor: EditorPage, clip: Path) -> None:
    open_in(editor, clip)
    editor.show_mode(1)
    for seconds in (4, 2):
        editor.trim_bar.show_position(seconds)
        editor.add_mark.click()
    editor.parts.item(1, 1).setText("Middle")
    assert [(m.seconds, m.text) for m in editor.parts.marks] == [(0, "1"), (2, "Middle"), (4, "3")]
    assert editor.save.text() == "Save 3 parts"
    editor.trim_bar.move_handle("end", 3.5)
    assert editor.save.text() == "Save 2 parts"
    editor.save.click()
    wait_until(lambda: not editor.saving.is_running)
    saved = sorted(file.name for file in (clip.parent / "clip parts").iterdir())
    assert saved == ["02 Middle.mp4", "clip - 1.mp4"]


def test_pasted_lyrics_are_timed_one_by_one(editor: EditorPage, songs: list[Path]) -> None:
    open_in(editor, songs[0])
    editor.show_mode(2)
    QApplication.clipboard().setText("First line\nSecond line")
    editor.paste_words.click()
    editor.save.click()
    assert "2 lines still have no time" in editor.notice.message.text()
    for seconds in (1, 2.5):
        editor.trim_bar.show_position(seconds)
        editor.add_mark.click()
    editor.save.click()
    lyrics = songs[0].with_suffix(".lrc")
    assert lyrics.read_text() == "[00:01.00]First line\n[00:02.50]Second line\n"


def test_moments_join_the_lyrics_and_leave_together(
    editor: EditorPage, songs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    lyrics = songs[0].with_suffix(".lrc")
    lyrics.write_text("[00:02.00]Words\n")
    found = [Mark(1, "1", change=5), Mark(3, "2", change=9)]
    monkeypatch.setattr(editor_page, "find_moments", lambda _: found)
    open_in(editor, songs[0])
    editor.show_mode(2)
    editor.moments.click()
    wait_until(lambda: not editor.listening.is_running)
    editor.save.click()
    assert lyrics.read_text() == "[00:01.00]1\n[00:02.00]Words\n[00:03.00]2\n"
    assert read_own_cues(songs[0]) == [1, 3]

    open_in(editor, songs[0])
    editor.remove_moments.click()
    editor.save.click()
    assert lyrics.read_text() == "[00:02.00]Words\n"
    assert read_own_cues(songs[0]) == []


def test_pdf_pages_can_be_changed_and_saved(
    window: app.Window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    picture = tmp_path / "photo.jpg"
    Image.new("RGB", (40, 30), "red").save(picture)
    page = window.tools.pdf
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
