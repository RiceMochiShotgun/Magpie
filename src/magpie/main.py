import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from magpie.style import dark_palette, icon
from magpie.updater import use_newest_yt_dlp


def main() -> None:
    if sys.platform == "win32":
        # Without this, the taskbar shows Python instead of Magpie.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Magpie")
    application = QApplication(sys.argv)
    application.setApplicationName("magpie")
    application.setApplicationDisplayName("Magpie")
    application.setDesktopFileName("magpie")
    application.setStyle("Fusion")
    application.setPalette(dark_palette())
    application.setWindowIcon(icon("app"))

    data_folder = Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    )
    use_newest_yt_dlp(data_folder / "yt-dlp")

    # Importing the window imports yt-dlp, so the newest version has to be in place first.
    from magpie.app import Window

    window = Window(data_folder)
    window.show()
    sys.exit(application.exec())


if __name__ == "__main__":
    main()
