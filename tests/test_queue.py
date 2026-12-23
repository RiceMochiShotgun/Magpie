import subprocess
from contextlib import suppress
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from helpers import wait_until
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent

from magpie import after_download, app
from magpie.after_download import Step, finish_song
from magpie.cards import Action
from magpie.download_page import DownloadPage
from magpie.downloader import Format, Quality
from magpie.ffmpeg import ffmpeg
from magpie.files import SavedFile
from magpie.jobs import State
from magpie.playlists import PlaylistMemory
from magpie.queue_file import read_queue
from magpie.work import Failed


@pytest.fixture
def page(window: app.Window, tmp_path: Path) -> DownloadPage:
    window.settings.setValue("folder", str(tmp_path / "saved"))
    (tmp_path / "saved").mkdir()
    return window.download


def add(page: DownloadPage, *links: str) -> None:
    for link in links:
        page.add_link(link)
    wait_until(lambda: not page.in_state(State.PREPARING))


def run(page: DownloadPage) -> None:
    page.primary.click()
    wait_until(lambda: not page.running)


def reopened(page: DownloadPage, tmp_path: Path) -> DownloadPage:
    return DownloadPage(page.settings, PlaylistMemory(tmp_path / "none.json"), page.saved_queue)


def test_queue_and_choices_are_back_after_a_restart(
    page: DownloadPage, site: str, tmp_path: Path
) -> None:
    page.choose_format(Format.MP3)
    page.subtitles.setChecked(True)
    add(page, f"{site}/one.html", f"{site}/clip.mkv")
    page.jobs.move(1, 0)
    page.choose_quality(Quality.P720)
    # The queue is saved by itself, so a crash loses nothing either.
    wait_until(lambda: [q.media.title for q in read_queue(page.saved_queue)][:1] == ["clip"])

    again = reopened(page, tmp_path)
    assert [job.media.title for job in again.jobs.items] == [
        job.media.title for job in page.jobs.items
    ]
    assert again.jobs.items[0].choices == page.jobs.items[0].choices
    assert (again.format, again.chosen_quality) == (Format.MP3, Quality.P720)
    assert again.subtitles.isChecked()
    assert not again.running


def test_damaged_queue_starts_empty(tmp_path: Path) -> None:
    file = tmp_path / "queue.json"
    file.write_text('[{"media": 1}]')
    assert read_queue(file) == []
    assert file.with_suffix(".damaged").exists()


def test_paused_download_is_kept_until_its_row_is_removed(
    page: DownloadPage, ranged_site: str, tmp_path: Path
) -> None:
    page.settings.setValue("speed_limit", "Up to 1 MB/s")
    add(page, f"{ranged_site}/large.mkv", f"{ranged_site}/clip.mp4")
    large = page.jobs.items[0]
    page.primary.click()
    assert page.primary.text() == "Pause"
    wait_until(lambda: large.fraction > 0)
    page.primary.click()
    assert large.state is State.WAITING
    assert "Paused" in large.card().detail

    [saved, _] = [queued.unfinished for queued in read_queue_of(page)]
    assert reopened(page, tmp_path).jobs.items[0].unfinished == saved
    assert saved.exists()
    page.perform(large, Action.REMOVE)
    wait_until(lambda: not saved.exists())


def read_queue_of(page: DownloadPage) -> list:
    page.remember_queue()
    return read_queue(page.saved_queue)


def test_finished_downloads_offer_the_next_steps(
    window: app.Window, page: DownloadPage, site: str
) -> None:
    add(page, f"{site}/clip.mp4", f"{site}/plain.html", f"{site}/clip.mkv")
    messages = []
    window.isActiveWindow = lambda: False
    window.notifier.show = messages.append
    run(page)
    assert messages == ["Downloaded 2 files"]
    assert [job.state for job in page.jobs.items] == [State.FAILED, State.DONE, State.DONE]
    done = page.jobs.items[1]
    assert Action.PLAY in done.card().actions
    assert read_queue_of(page)[0].media.url.endswith("plain.html")
    assert len(read_queue_of(page)) == 1

    add(page, f"{site}/one.html")
    assert page.jobs.items[1].state is State.WAITING
    page.open_requested.emit("Editor", [done.file])
    assert window.editor.file == done.file.path

    window.editor.release()
    # Windows keeps a video in use for a moment after it was closed.
    wait_until(lambda: deleted(done.file.path))
    assert "Missing" in done.card().detail
    page.clear.click()
    assert len(page.jobs.items) == 2


def deleted(file: Path) -> bool:
    with suppress(PermissionError):
        file.unlink()
    return not file.exists()


def test_only_chosen_playlist_items_stay(page: DownloadPage, site: str) -> None:
    add(page, f"{site}/two.html")
    page.notice_buttons[0].click()
    assert page.list_area.currentWidget() is page.picker
    page.picker.toggle(page.picker.items.item(0))
    assert page.picker.done.text() == "Keep 1 of 2"
    kept = page.jobs.items[1]
    page.picker.done.click()
    assert page.jobs.items == [kept]


def test_part_is_chosen_with_two_times(page: DownloadPage, site: str) -> None:
    add(page, f"{site}/clip.mp4")
    [job] = page.jobs.items
    page.cut(job)
    page.part_panel.start.setText("0:02")
    page.part_panel.end.setText("1")
    page.part_panel.apply.click()
    assert "after the start" in page.part_panel.title.text()
    page.part_panel.start.setText("0")
    page.part_panel.apply.click()
    assert job.choices.part == (0, 1)
    assert job.card().detail == "0:00 to 0:01"


def test_steps_after_a_download_never_fail_it(
    page: DownloadPage, site: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: Path) -> float:
        raise ValueError

    monkeypatch.setattr(after_download, "find_tempo", fail)
    page.choose_format(Format.MP3)
    page.step_boxes[Step.BPM].setChecked(True)
    assert page.after_download.text() == "After download: 1"
    add(page, f"{site}/clip.mp4")
    run(page)
    assert page.jobs.items[0].state is State.DONE


@pytest.fixture
def song_with_drop(tmp_path: Path) -> Path:
    """Drums at 120 BPM that get company halfway."""
    rate, seconds = 22050, 48
    times = np.arange(rate * seconds) / rate
    since_beat = times % 0.5
    sound = np.sin(2 * np.pi * 60 * times) * np.exp(-since_beat * 25) * 0.5
    noise = np.random.default_rng(1).normal(0, 0.12, len(times))
    sound[len(times) // 2 :] += noise[len(times) // 2 :]
    file = tmp_path / "Someone - Song.mp3"
    command = [ffmpeg(), "-loglevel", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1"]
    command += ["-i", "-", "-metadata", "artist=Someone", "-metadata", "title=Song", str(file)]
    subprocess.run(command, input=sound.astype(np.float32).tobytes(), check=True)
    return file


def test_song_gets_bpm_lyrics_and_cue_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, song_with_drop: Path
) -> None:
    monkeypatch.setattr(after_download, "find_lyrics", lambda *_: "[00:01.00]A line\n")
    song = SavedFile(song_with_drop)
    added = finish_song(song, list(Step), None, None, lambda _: None, Event())
    assert added[:2] == ["120 BPM", "lyrics"]
    assert "cue point" in added[2]
    words = song.lyrics.read_text()
    assert "[00:01.00]A line" in words
    assert "1\n" in words

    def nothing(*_: object) -> str:
        raise Failed("No timed lyrics found.")

    song.lyrics.unlink()
    monkeypatch.setattr(after_download, "find_lyrics", nothing)
    assert finish_song(song, [Step.LYRICS], None, None, lambda _: None, Event()) == []


def drop(window: app.Window, content: QMimeData, target: str = "") -> bool:
    action, button = Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton
    free = Qt.KeyboardModifier.NoModifier
    window.dragEnterEvent(QDragEnterEvent(QPointF().toPoint(), action, content, button, free))
    was_shown = window.drop_targets.isVisible()
    place = QPointF(5, 5)
    if target:
        center = window.drop_targets.areas()[target].center()
        place = QPointF(window.drop_targets.mapTo(window, center))
    window.dragMoveEvent(QDragMoveEvent(place.toPoint(), action, content, button, free))
    window.dropEvent(QDropEvent(place, action, content, button, free))
    return was_shown


def test_links_and_files_can_be_dropped(window: app.Window, tmp_path: Path) -> None:
    window.show_page(2)
    link = QMimeData()
    link.setText("https://127.0.0.1:1/clip.mp4")
    assert not drop(window, link)
    assert window.pages.currentWidget() is window.download
    assert len(window.download.jobs.items) == 1

    pictures = [tmp_path / name for name in ("one.png", "two.jpg")]
    for picture in pictures:
        picture.write_bytes(b"")
    files = QMimeData()
    files.setUrls([QUrl.fromLocalFile(str(picture)) for picture in pictures])
    assert drop(window, files, "Convert")
    assert list(window.drop_targets.areas()) == ["Convert", "PDF"]
    assert window.pages.currentWidget() is window.tools
    assert len(window.tools.convert.jobs.items) == 2
