from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from magpie import style


def run_in_background(function: Callable[..., None], *arguments: object) -> Thread:
    thread = Thread(target=function, args=arguments, daemon=True)
    thread.start()
    return thread


def open_path(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def pick_files(parent: QWidget, description: str, extensions: str) -> list[Path]:
    patterns = " ".join(f"*.{extension}" for extension in extensions.split())
    names, _ = QFileDialog.getOpenFileNames(
        parent, "Add files", "", f"{description} ({patterns});;All files (*)"
    )
    return [Path(name) for name in names]


def local_files(dragged: QMimeData) -> list[Path]:
    return [Path(url.toLocalFile()) for url in dragged.urls() if url.isLocalFile()]


class FileDrop:
    """Lets a screen take files that are dropped on it."""

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)

    def add_files(self, files: list[Path]) -> None:
        raise NotImplementedError

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        # Links are left to the window, which adds them to the queue.
        if local_files(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        self.add_files(local_files(event.mimeData()))
        event.acceptProposedAction()


class Notice(QWidget):
    """Says how something went, with a way to the folder when a file was saved."""

    def __init__(self) -> None:
        super().__init__()
        self.folder = Path()
        self.message = plain_label()
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.show_folder = push_button("Show folder", "highlighted")
        self.show_folder.clicked.connect(lambda: open_path(self.folder))
        layout = row(self.message, self.show_folder)
        layout.setStretchFactor(self.message, 1)
        self.setLayout(layout)

    def say(self, message: str, folder: Path | None = None) -> None:
        self.message.setText(message)
        self.message.setToolTip(message)
        self.folder = folder or Path()
        self.show_folder.setVisible(folder is not None)


def push_button(text: str, look: str = "", icon: str = "", hint: str = "") -> QPushButton:
    button = QPushButton(text, toolTip=hint)
    button.setProperty("look", look)
    if icon:
        button.setIcon(style.icon(icon))
    return button


def tab_buttons(parent: QWidget, names: Iterable[str]) -> QButtonGroup:
    group = QButtonGroup(parent)
    for number, name in enumerate(names):
        button = push_button(name, "tab")
        button.setCheckable(True)
        group.addButton(button, number)
    group.button(0).setChecked(True)
    return group


def menu_button(
    text: str, choices: Iterable[str] = (), on_choice: Callable[..., None] | None = None
) -> QPushButton:
    button = QPushButton(text)
    menu = QMenu(button)
    for choice in choices:
        menu.addAction(choice, lambda chosen=choice: on_choice(chosen))
    button.setMenu(menu)
    button.setProperty("menu", True)
    return button


def plain_label(text: str = "", name: str = "") -> QLabel:
    # Titles come from websites, so Qt must not treat them as HTML.
    return QLabel(text, objectName=name, textFormat=Qt.TextFormat.PlainText)


def row(*parts: QWidget | None, gap: int = 8) -> QHBoxLayout:
    return arrange(QHBoxLayout(), parts, gap, margin=0)


def column(
    *parts: QWidget | QLayout | None, parent: QWidget | None = None, gap: int = 12, margin: int = 0
) -> QVBoxLayout:
    return arrange(QVBoxLayout(parent), parts, gap, margin)


def arrange(
    layout: QBoxLayout, parts: Iterable[QWidget | QLayout | None], gap: int, margin: int
) -> QBoxLayout:
    """Places parts in order, with None as a stretching gap."""
    # style.apply_scale reads these to resize the layout for each monitor.
    layout.setProperty("gap", gap)
    layout.setProperty("margin", margin)
    for part in parts:
        if part is None:
            layout.addStretch()
        elif isinstance(part, QLayout):
            layout.addLayout(part)
        else:
            layout.addWidget(part)
    return layout
