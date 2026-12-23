from pathlib import Path

import pytest
from helpers import wait_until

from magpie.cards import Action
from magpie.download_page import DownloadPage
from magpie.jobs import State
from magpie.playlists import PlaylistMemory


@pytest.fixture
def page(window: object, tmp_path: Path) -> DownloadPage:
    window.settings.setValue("folder", str(tmp_path))
    return window.download


def follow(page: DownloadPage, link: str) -> None:
    page.add_link(link)
    wait_until(lambda: not page.in_state(State.PREPARING))
    page.notice_buttons[-1].click()


def check(page: DownloadPage) -> int:
    page.check_playlists()
    wait_until(lambda: not page.checks_running)
    return len(page.jobs.items)


def test_only_new_items_are_added(page: DownloadPage, site: str, tmp_path: Path) -> None:
    follow(page, f"{site}/two.html")
    assert len(page.jobs.items) == check(page) == 2

    page.remove(page.jobs.items[1])
    page.primary.click()
    wait_until(lambda: not page.running)
    assert check(page) == 2  # One of them is finished.
    assert "1 new item." in page.notice.text()

    # Removing an item that a check added means it isn't wanted.
    page.perform(page.jobs.items[0], Action.REMOVE)
    assert check(page) == 1

    saved = PlaylistMemory(tmp_path / "playlists.json")
    assert [playlist.title for playlist in saved.followed] == ["Two"]
    assert len(saved.downloaded) == 2

    page.forget_downloads()
    assert check(page) == 3


def test_playlist_can_be_unfollowed(page: DownloadPage, site: str) -> None:
    follow(page, f"{site}/two.html")
    assert not page.playlists.isHidden()
    page.stop_following(page.memory.followed[0])
    assert page.playlists.isHidden()


def test_unreachable_playlist_explains_itself(page: DownloadPage, site: str) -> None:
    follow(page, f"{site}/two.html")
    playlist = page.memory.followed[0]
    page.receive_check(playlist, Exception("no internet"))
    assert "couldn't be checked" in page.notice.text()


def test_damaged_memory_starts_empty(tmp_path: Path) -> None:
    (tmp_path / "playlists.json").write_text("[]")
    assert PlaylistMemory(tmp_path / "playlists.json").followed == []
    assert (tmp_path / "playlists.damaged").exists()
