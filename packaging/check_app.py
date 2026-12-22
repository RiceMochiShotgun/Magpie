"""Checks an installed Magpie by running this with its own Python: python -I check_app.py"""

import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Event

from deno import find_deno_bin
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtNetwork import QSslSocket
from PySide6.QtWidgets import QApplication

import magpie
from magpie.app import Window
from magpie.editing import Edit, save_edit
from magpie.ffmpeg import ffmpeg

is_installed = Path(sys.prefix) in Path(magpie.__file__).parents
assert is_installed or "--source" in sys.argv, "This isn't the installed Magpie"
application = QApplication([])
folder = Path(tempfile.mkdtemp())
clip = folder / "clip.mp4"
sources = ("-f", "lavfi", "-i", "testsrc=duration=2", "-f", "lavfi", "-i", "sine=duration=2")
subprocess.run([ffmpeg(), "-loglevel", "error", *sources, clip], check=True)
subprocess.run([find_deno_bin(), "--version"], check=True)
song = save_edit(clip, Edit(0, 1), "MP3", [], lambda _: None, Event())
assert song.stat().st_size > 1000
assert QSslSocket.supportsSsl()

window = Window(folder / "data")
window.show()
player = QMediaPlayer()
player.durationChanged.connect(lambda length: length and application.exit(0))
player.errorOccurred.connect(lambda _, problem: (print(problem), application.exit(1)))
QTimer.singleShot(20_000, lambda: application.exit(2))
player.setSource(QUrl.fromLocalFile(str(clip)))
code = application.exec()
player.setSource(QUrl())
window.close()
print("The installed app works" if code == 0 else f"The player failed: {code}")
sys.exit(code)
