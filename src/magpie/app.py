from pathlib import Path

from PySide6.QtCore import QSettings, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QResizeEvent, QScreen, QShortcut, QShowEvent
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QStackedWidget, QWidget

from magpie import style
from magpie.convert_page import ConvertPage
from magpie.download_page import DownloadJob, DownloadPage
from magpie.editor_page import EditorPage
from magpie.files import SavedFile
from magpie.history_page import HistoryPage
from magpie.pdf_page import PdfPage
from magpie.songs_page import SongsPage
from magpie.style import px
from magpie.updater import download_update
from magpie.widgets import column, push_button, run_in_background
from magpie.work import clock

SCREEN_NAMES = ("Download", "History", "Songs", "Editor", "Convert", "PDF")
WIDTH, HEIGHT = 880, 680
SMALLEST_WIDTH, SMALLEST_HEIGHT = 620, 620
WIDTH_FOR_SCREEN_NAMES = 720
ZOOM_STEP = 0.1


class Window(QWidget):
    update_downloaded = Signal()

    def __init__(self, updates_folder: Path) -> None:
        super().__init__(objectName="window")
        self.settings = QSettings("magpie", "magpie")
        self.zoom = float(self.settings.value("zoom", 1))
        self.download = DownloadPage(self.settings)
        self.history = HistoryPage()
        self.songs = SongsPage()
        self.editor = EditorPage()
        self.convert = ConvertPage()
        self.pdf = PdfPage()
        self.screens = (
            self.download,
            self.history,
            self.songs,
            self.editor,
            self.convert,
            self.pdf,
        )
        self.unseen_files = 0

        self.create_sidebar()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.sidebar)
        layout.addWidget(self.pages, stretch=1)

        self.download.saved.connect(self.remember_file)
        self.history.about_to_change.connect(self.close_files)
        self.songs.about_to_change.connect(self.close_files)
        self.history.open_requested.connect(self.open_files)
        self.update_downloaded.connect(self.remember_update)
        self.add_shortcuts()
        self.show_page(0)
        self.rescale()
        self.fit_to_screen()
        run_in_background(self.run_update, updates_folder)

    def create_sidebar(self) -> None:
        self.pages = QStackedWidget()
        for page in self.screens:
            self.pages.addWidget(page)
        self.sidebar = QWidget(objectName="sidebar")
        self.page_buttons = QButtonGroup(self)
        for number, name in enumerate(SCREEN_NAMES):
            button = push_button(name, "screen", name.lower(), name)
            button.setCheckable(True)
            self.page_buttons.addButton(button, number)
        self.page_buttons.idClicked.connect(self.show_page)
        column(*self.page_buttons.buttons(), None, parent=self.sidebar, gap=4, margin=12)

    def add_shortcuts(self) -> None:
        QShortcut(QKeySequence.StandardKey.Paste, self, self.paste_link)
        for number in range(len(SCREEN_NAMES)):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{number + 1}"), self)
            shortcut.activated.connect(lambda chosen=number: self.show_page(chosen))
        for keys, change in (("Ctrl++", ZOOM_STEP), ("Ctrl+=", ZOOM_STEP), ("Ctrl+-", -ZOOM_STEP)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(lambda step=change: self.change_zoom(self.zoom + step))
        QShortcut(QKeySequence("Ctrl+0"), self, lambda: self.change_zoom(1))

    # Screens

    def show_page(self, number: int) -> None:
        if number != self.pages.currentIndex():
            self.editor.media.pause()
        self.pages.setCurrentIndex(number)
        if self.pages.currentWidget() is self.history:
            self.unseen_files = 0
        self.refresh_sidebar()

    def refresh_sidebar(self) -> None:
        shows_names = self.width() >= px(WIDTH_FOR_SCREEN_NAMES)
        for number, name in enumerate(SCREEN_NAMES):
            button = self.page_buttons.button(number)
            is_current = number == self.pages.currentIndex()
            button.setChecked(is_current)
            button.setIcon(style.icon(f"{name.lower()}-active" if is_current else name.lower()))
            has_news = name == "History" and self.unseen_files
            label = f"{name}  {self.unseen_files}" if has_news else name
            button.setText(label if shows_names else "")
        self.sidebar.setFixedWidth(px(168 if shows_names else 70))

    def paste_link(self) -> None:
        if self.pages.currentWidget() is self.download:
            self.download.paste()

    def remember_file(self, file: SavedFile, job: DownloadJob) -> None:
        self.history.add(file, job.thumbnail, clock(job.media.seconds))
        if self.pages.currentWidget() is not self.history:
            self.unseen_files += 1
        self.refresh_sidebar()

    def open_files(self, screen: str, files: list[SavedFile]) -> None:
        if screen == "Songs":
            self.songs.add_songs(files)
        elif screen == "Editor":
            self.editor.add_files([file.path for file in files])
        else:
            self.convert.add_files([file.path for file in files])
        self.show_page(SCREEN_NAMES.index(screen))

    def close_files(self, files: list[Path]) -> None:
        for player in (self.history.player, self.songs.player, self.editor):
            if player.file in files:
                player.release()

    # Size

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.windowHandle().screenChanged.connect(self.follow_screen)

    def follow_screen(self, _: QScreen) -> None:
        self.rescale()

    def change_zoom(self, zoom: float) -> None:
        self.zoom = min(max(zoom, 0.7), 2)
        self.settings.setValue("zoom", self.zoom)
        self.rescale()

    def rescale(self) -> None:
        style.Scale.factor = style.scale_for(self.screen(), self.zoom)
        style.apply_scale(self)
        available = self.screen().availableSize()
        self.setMinimumSize(
            min(px(SMALLEST_WIDTH), available.width()), min(px(SMALLEST_HEIGHT), available.height())
        )
        for page in self.screens:
            page.rescale()
        self.refresh_sidebar()

    def fit_to_screen(self) -> None:
        available = self.screen().availableSize()
        self.resize(
            min(px(WIDTH), round(available.width() * 0.9)),
            min(px(HEIGHT), round(available.height() * 0.9)),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.refresh_sidebar()

    # Updates and closing

    def run_update(self, updates_folder: Path) -> None:
        if download_update(updates_folder):
            self.update_downloaded.emit()

    def remember_update(self) -> None:
        self.download.update_waiting = True

    def closeEvent(self, event: QCloseEvent) -> None:
        self.hide()
        for page in self.screens:
            page.shut_down()
        event.accept()
