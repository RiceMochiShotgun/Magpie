from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from magpie import app


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> app.Window:
    QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(app, "QSettings", lambda *_: settings)
    monkeypatch.setattr(app, "download_update", lambda _: False)
    window = app.Window(tmp_path)
    window.show()
    yield window
    window.close()


def test_every_screen_opens(window: app.Window) -> None:
    for number, page in enumerate((window.download, window.history, window.convert)):
        window.show_page(number)
        assert page.isVisible()


def test_folder_reads_default_until_one_is_picked(window: app.Window, tmp_path: Path) -> None:
    assert window.download.folder_button.text() == "Default Folder"
    window.settings.setValue("folder", str(tmp_path))
    window.download.refresh_controls()
    assert window.download.folder_button.text() == tmp_path.name
