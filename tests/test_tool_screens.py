import subprocess
from pathlib import Path

import numpy as np
import pytest
from helpers import wait_until
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from magpie import app, editor_page, information_page, pdf_page
from magpie.cards import Action
from magpie.cue_points import CuePoints
from magpie.editor_page import EditorPage
from magpie.ffmpeg import ffmpeg
from magpie.files import SavedFile
from magpie.marks import Mark
from magpie.pdf import list_pages
from magpie.serato import read_own_cues
from magpie.tags import read_cover, read_tags
from magpie.trim_bar import TrimBar
from magpie.video_tags import read_video_tags
from magpie.work import Failed


@pytest.fixture
def songs(tmp_path: Path) -> list[Path]:
    files = [tmp_path / "Someone - One.mp3", tmp_path / "Someone - Two.m4a"]
    for file in files:
        command = [ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=6"]
        subprocess.run([*command, "-metadata", "album=Old", str(file)], check=True)
    return files


@pytest.fixture
def page(window: app.Window, songs: list[Path]) -> information_page.InformationPage:
    window.show_page(app.SCREEN_NAMES.index("Information"))
    window.information.add_files(songs)
    wait_until(lambda: not window.information.loading.is_running)
    return window.information


def save(page: information_page.InformationPage) -> None:
    page.save.click()
    wait_until(lambda: not page.saving.is_running)


def test_same_tag_and_cover_go_into_many_songs(
    page: information_page.InformationPage, songs: list[Path], tmp_path: Path
) -> None:
    Image.new("RGB", (30, 20), "red").save(tmp_path / "cover.webp")
    page.edit.click()
    page.panel.change("album", "New")
    page.panel.change("bpm", "100")
    page.panel.double.click()
    page.use_cover(tmp_path / "cover.webp")
    assert page.save.text() == "Save 2 files"
    assert read_tags(songs[0])["album"] == ["Old"]

    save(page)
    for song in songs:
        assert read_tags(song)["album"] == ["New"]
        assert read_tags(song)["bpm"] == ["200"]
        assert read_cover(song)
    assert not page.save.isEnabled()


def test_found_bpm_and_lyrics_wait_for_saving(
    page: information_page.InformationPage, songs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def lyrics(artist: str, title: str, _: float) -> str:
        if title == "Two":
            raise Failed("No timed lyrics found.")
        return f"[00:01.00]{artist}"

    monkeypatch.setattr(information_page, "find_lyrics", lyrics)
    monkeypatch.setattr(information_page, "find_tempo", lambda _: 104.5)
    for button in (page.find_bpm, page.find_lyrics):
        button.click()
        wait_until(lambda: not page.finding.is_running)
    first, second = page.files.items
    assert "BPM, Lyrics" in first.card().detail
    assert second.card().detail == "No timed lyrics found."
    assert not songs[0].with_suffix(".lrc").exists()

    save(page)
    assert songs[0].with_suffix(".lrc").read_text() == "[00:01.00]Someone"
    assert read_tags(songs[0])["bpm"] == ["104"]


def test_discarding_leaves_songs_alone(
    page: information_page.InformationPage, songs: list[Path]
) -> None:
    before = songs[0].read_bytes()
    page.edit.click()
    page.panel.change("artist", "Wrong")
    page.discard.click()
    assert not page.changed_items()
    assert songs[0].read_bytes() == before


def test_history_opens_files_in_the_other_screens(window: app.Window, songs: list[Path]) -> None:
    for song in songs:
        window.history.add(SavedFile(song), None, "")
    window.history.view.selectAll()
    window.history.fill_open_menu()
    assert [a.text() for a in window.history.open_in.menu().actions()] == [
        "Information",
        "Convert",
        "Join",
    ]
    window.history.request_open("Information")
    assert window.information.isVisible()
    assert len(window.information.files.items) == 2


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


def found_cues(*marks: Mark, clear: int = 1) -> CuePoints:
    return CuePoints(list(marks), clear, np.arange(0, 6, 0.5))


@pytest.fixture
def song_with_cues(
    editor: EditorPage, songs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> EditorPage:
    songs[0].with_suffix(".lrc").write_text("[00:02.00]Words\n")
    found = found_cues(Mark(3, "", change=9), Mark(1, "", change=5), Mark(4.5, "", change=3))
    monkeypatch.setattr(editor_page, "find_cue_points", lambda *_: found)
    open_in(editor, songs[0])
    editor.find_cues.click()
    wait_until(lambda: not editor.listening.is_running)
    return editor


def test_cue_points_join_the_lyrics_and_leave_together(
    song_with_cues: EditorPage, songs: list[Path]
) -> None:
    editor, lyrics = song_with_cues, songs[0].with_suffix(".lrc")
    editor.cue_slider.setValue(2)
    editor.save_cues.click()
    assert lyrics.read_text() == "[00:01.00]1\n[00:02.00]Words\n[00:03.00]2\n"
    assert read_own_cues(songs[0]) == [1, 3]

    open_in(editor, songs[0])
    wait_until(lambda: not editor.listening.is_running)
    editor.remove_cues.click()
    editor.save_cues.click()
    assert lyrics.read_text() == "[00:02.00]Words\n"
    assert read_own_cues(songs[0]) == []


def test_fewer_cue_points_keep_the_important_and_changed_ones(song_with_cues: EditorPage) -> None:
    editor = song_with_cues
    assert [cue.seconds for cue in editor.cues] == [3]
    editor.cue_slider.setValue(3)
    assert [cue.text for cue in editor.cues] == ["1", "2", "3"]
    # Dropped between two beats, next to a cue point that is further on.
    editor.move_mark(0, 3.6)
    assert [cue.seconds for cue in editor.cues] == [3, 3.5, 4.5]
    editor.cue_slider.setValue(1)
    assert [cue.seconds for cue in editor.cues] == [3.5]
    editor.cue_slider.setValue(2)
    assert [cue.seconds for cue in editor.cues] == [3, 3.5]


def test_cue_points_follow_into_the_edited_song(
    song_with_cues: EditorPage, songs: list[Path]
) -> None:
    editor = song_with_cues
    editor.trim_bar.move_handle("start", 1)
    editor.edit_panel.speed_slider.setValue(200)
    editor.save.click()
    wait_until(lambda: not editor.saving.is_running)
    edited = songs[0].with_name("Someone - One (edited).mp3")
    assert read_own_cues(edited) == [1]
    assert edited.with_suffix(".lrc").read_text() == "[00:00.50]Words\n[00:01.00]1\n"


def drag(bar: TrimBar, start: float, end: float) -> None:
    places = [QPoint(round(bar.x_of(seconds)), 20) for seconds in (start, end)]
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=places[0])
    QTest.mouseMove(bar, places[1])
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=places[1])


def test_handles_and_clicks_catch_cue_points(song_with_cues: EditorPage) -> None:
    bar = song_with_cues.trim_bar
    drag(bar, 0, 2.95)
    assert bar.start == 3
    # The handle itself is a little to the left of its place.
    drag(bar, bar.seconds_at(bar.x_of(3) - 5), 2)
    assert bar.start == pytest.approx(2, abs=0.05)
    drag(bar, 3.05, 3.05)
    assert bar.position == pytest.approx(3, abs=0.1)
    drag(bar, 3, 4.1)
    assert [cue.seconds for cue in song_with_cues.cues] == [4]


def test_cue_points_guide_the_splits(song_with_cues: EditorPage) -> None:
    editor = song_with_cues
    editor.show_mode(1)
    bar = editor.trim_bar
    assert (bar.marks, bar.guides) == ([], [3])
    for seconds in (2.7, 5):
        bar.show_position(seconds)
        editor.add_mark.click()
    assert bar.marks == [0, 3, 5]
    drag(bar, 3, 4)
    assert bar.marks[1] == pytest.approx(4, abs=0.05)
    drag(bar, 4, 2.98)
    assert bar.marks == [0, 3, 5]


def scroll(editor: EditorPage, notches: int) -> None:
    field = editor.edit_panel.bpm_field
    wheel = QWheelEvent(
        QPointF(5, 5),
        QPointF(5, 5),
        QPoint(),
        QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(field, wheel)
    wait_until(lambda: not field.timer.isActive())


def type_bpm(editor: EditorPage, text: str) -> None:
    field = editor.edit_panel.bpm_field
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, text)


def test_scrolling_glides_and_keeps_a_typed_decimal(editor: EditorPage, songs: list[Path]) -> None:
    open_in(editor, songs[0])
    panel, shown = editor.edit_panel, []
    panel.use_bpm(100)
    panel.changed.connect(lambda: shown.append(panel.speed * 100))
    scroll(editor, 2)
    assert panel.bpm_field.text() == "102"
    assert any(abs(bpm - round(bpm)) > 0.1 for bpm in shown)
    type_bpm(editor, "135.5")
    scroll(editor, 1)
    assert panel.bpm_field.text() == "136.5"
    scroll(editor, -2)
    assert panel.bpm_field.text() == "134.5"
    type_bpm(editor, "136")
    scroll(editor, 1)
    assert panel.bpm_field.text() == "137"
    # Halfway numbers from the slider were not typed.
    panel.change_speed(1.105)
    scroll(editor, 1)
    assert panel.bpm_field.text() in ("111", "112")


def test_space_plays_but_still_types(
    editor: EditorPage, songs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    presses = []
    editor.toggle.clicked.connect(lambda: presses.append(True))
    open_in(editor, songs[0])
    editor.edit_panel.normal_speed.setFocus()
    QTest.keyClick(editor.window(), Qt.Key.Key_Space)
    assert len(presses) == 1
    editor.show_mode(2)
    editor.add_mark.click()
    typing = editor.words.findChild(QLineEdit)
    QTest.keyClick(typing, Qt.Key.Key_Space)
    assert (typing.text(), len(presses)) == (" ", 1)


def test_videos_have_their_own_information(
    window: app.Window, clip: Path, songs: list[Path]
) -> None:
    webm = clip.with_suffix(".webm")
    subprocess.run([ffmpeg(), "-loglevel", "error", "-i", str(clip), str(webm)], check=True)
    window.show_page(app.SCREEN_NAMES.index("Information"))
    page = window.information
    page.add_files([clip, webm])
    wait_until(lambda: not page.loading.is_running)
    page.edit.click()
    assert page.panel.fields["description"].isVisible()
    assert page.panel.fields["bpm"].isHidden() or not page.panel.fields["bpm"].isVisible()
    assert not page.find_bpm.isVisible()
    page.panel.change("artist", "Someone = me; #1")
    page.panel.change("description", "A clip")
    save(page)
    assert read_tags(clip, ("artist", "description")) == {
        "artist": ["Someone = me; #1"],
        "description": ["A clip"],
    }
    assert read_video_tags(webm, ("artist", "description", "title")) == {
        "artist": ["Someone = me; #1"],
        "description": ["A clip"],
        "title": [],
    }
    page.add_files(songs[:1])
    wait_until(lambda: not page.loading.is_running)
    page.view.setCurrentIndex(page.files.index(2))
    page.edit.click()
    assert page.panel.fields["bpm"].isVisible()
    assert not page.panel.fields["description"].isVisible()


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


def test_double_click_edits_one_file(page: information_page.InformationPage) -> None:
    page.view.selectAll()
    place = page.view.visualRect(page.files.index(1)).center()
    QTest.mouseDClick(page.view.viewport(), Qt.MouseButton.LeftButton, pos=place)
    assert page.panel.isVisible()
    assert page.panel.items == [page.files.items[1]]


def test_leaving_a_screen_pauses(
    window: app.Window, songs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    window.show_page(app.SCREEN_NAMES.index("Information"))
    paused = []
    for name in ("editor", "history", "information"):
        page = getattr(window, name)
        media = page.media if name == "editor" else page.player.media
        monkeypatch.setattr(media, "pause", lambda name=name: paused.append(name))
    window.show_page(app.SCREEN_NAMES.index("Information"))
    assert not paused
    window.show_page(app.SCREEN_NAMES.index("Tools"))
    assert paused == ["editor", "history", "information"]


def test_removing_a_song_from_the_list_keeps_the_file(
    page: information_page.InformationPage, songs: list[Path]
) -> None:
    page.perform(page.files.items[0], Action.REMOVE)
    assert len(page.files.items) == 1
    assert songs[0].exists()


def settle(editor: EditorPage) -> None:
    wait_until(lambda: not editor.step_timer.isActive())


def test_changes_are_undone_step_by_step(song_with_cues: EditorPage) -> None:
    editor, bar = song_with_cues, song_with_cues.trim_bar
    settle(editor)
    drag(bar, 0, 2)
    settle(editor)
    start = bar.start
    editor.edit_panel.volume_slider.setValue(50)
    editor.show_mode(1)
    settle(editor)
    bar.show_position(5)
    editor.add_mark.click()
    assert len(editor.parts.marks) == 2

    editor.undo_step()
    assert editor.parts.marks == []
    assert editor.edit_panel.volume == 0.5
    editor.undo_step()
    assert (editor.edit_panel.volume, bar.start) == (1, start)
    editor.undo_step()
    assert bar.start == 0
    editor.undo_step()
    assert editor.cues == []
    assert not editor.steps.earlier
    for _ in range(4):
        editor.redo_step()
    assert len(editor.parts.marks) == 2
    assert bar.start == start
    assert editor.redo.isHidden()


def test_video_changes_are_undone(editor: EditorPage, clip: Path) -> None:
    open_in(editor, clip)
    wait_until(lambda: not editor.view.crop_box.frame.isEmpty())
    settle(editor)
    editor.steps.start(editor.look())
    editor.turn_right()
    settle(editor)
    editor.edit_panel.choose_shape("1:1")
    settle(editor)
    before = editor.edit()
    editor.view.crop_box.box.translate(3, 0)
    editor.view.cropped.emit()
    editor.undo_step()
    assert editor.edit() == before
    editor.undo_step()
    assert editor.edit_panel.shape == "Off"
    assert editor.edit().quarter_turns == 1
    editor.undo_step()
    assert editor.edit().quarter_turns == 0


def test_zooming_keeps_the_place_under_the_pointer(song_with_cues: EditorPage) -> None:
    bar = song_with_cues.trim_bar
    before = bar.x_of(3)
    bar.zoom(2, 3)
    wait_until(lambda: not bar.timer.isActive())
    assert bar.x_of(3) == pytest.approx(before, abs=0.01)
    assert bar.view[1] - bar.view[0] == pytest.approx(bar.length / 2)
    # Playing on past the edge brings the next part into view.
    bar.show_position(bar.view[1] - 0.1)
    bar.show_position(bar.view[1] + 0.1)
    wait_until(lambda: not bar.timer.isActive())
    assert bar.view[0] < bar.position < bar.view[1]
    bar.zoom(0.01, 3)
    wait_until(lambda: not bar.timer.isActive())
    assert bar.view == (0, bar.length)
