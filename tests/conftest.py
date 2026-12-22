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
