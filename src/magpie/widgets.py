from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Thread

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QBoxLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QPushButton,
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


def push_button(text: str, look: str = "", icon: str = "", hint: str = "") -> QPushButton:
    button = QPushButton(text, toolTip=hint)
    button.setProperty("look", look)
    if icon:
        button.setIcon(style.icon(icon))
    return button


def menu_button(text: str, choices: Iterable[str], on_choice: Callable[..., None]) -> QPushButton:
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
