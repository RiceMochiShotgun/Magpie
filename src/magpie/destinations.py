"""Where a file can go next. Menus and drop targets share this list."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QMenu, QWidget

from magpie import style
from magpie.converter import Kind, kind_of
from magpie.downloader import is_web_link
from magpie.style import px
from magpie.video_tags import KNOWN_SUFFIXES

TILE_SIZE, TILE_GAP = 132, 12


@dataclass(frozen=True)
class Destination:
    screen: str
    fits: Callable[[list[Path]], bool]


def all_of(files: list[Path], *kinds: Kind) -> bool:
    return all(kind_of(file) in kinds for file in files)


DESTINATIONS = (
    Destination("Editor", lambda files: len(files) == 1 and all_of(files, Kind.VIDEO, Kind.MUSIC)),
    Destination(
        "Information", lambda files: all(f.suffix.lower() in KNOWN_SUFFIXES for f in files)
    ),
    Destination("Convert", lambda files: all_of(files, *Kind)),
    Destination("Join", lambda files: all_of(files, Kind.VIDEO) or all_of(files, Kind.MUSIC)),
    Destination(
        "PDF",
        lambda files: all(f.suffix.lower() == ".pdf" or all_of([f], Kind.PICTURE) for f in files),
    ),
)


def screens_for(files: list[Path]) -> list[str]:
    return [place.screen for place in DESTINATIONS if files and place.fits(files)]


def web_links(dragged: QMimeData) -> list[str]:
    """The links in something that is dragged, which browsers offer as links or as text."""
    links = [url.toString() for url in dragged.urls()] or dragged.text().split()
    return [link for link in links if is_web_link(link)]


def fill_open_menu(menu: QMenu, files: list[Path], open_in: Callable[[str], None]) -> None:
    menu.clear()
    for screen in screens_for(files):
        menu.addAction(screen, lambda chosen=screen: open_in(chosen))


class DropTargets(QWidget):
    """Large places to drop a file on, shown while one is dragged over the window."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        # The window follows the drag, so it must not end when this appears under the pointer.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.screens: list[str] = []
        self.pointed_at = ""
        self.hide()

    def offer(self, screens: list[str]) -> None:
        self.screens, self.pointed_at = screens, ""
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()

    def areas(self) -> dict[str, QRect]:
        count, gap = len(self.screens), px(TILE_GAP)
        size = min(px(TILE_SIZE), (self.width() - gap * (count + 1)) // max(count, 1))
        left = (self.width() - count * size - (count - 1) * gap) // 2
        top = (self.height() - size) // 2
        return {
            screen: QRect(left + number * (size + gap), top, size, size)
            for number, screen in enumerate(self.screens)
        }

    def point_at(self, position: QPoint) -> None:
        here = (screen for screen, area in self.areas().items() if area.contains(position))
        self.pointed_at = next(here, "")
        self.update()

    def paintEvent(self, _: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shade = QColor(style.BACKGROUND)
        shade.setAlphaF(0.92)
        painter.fillRect(self.rect(), shade)
        areas = self.areas()
        title = QRect(0, min(area.top() for area in areas.values()) - px(56), self.width(), px(40))
        painter.setPen(QColor(style.MUTED))
        painter.drawText(title, Qt.AlignmentFlag.AlignCenter, "Drop it on what you want to do")
        for screen, area in areas.items():
            is_chosen = screen == self.pointed_at
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(style.SURFACE_SELECTED if is_chosen else style.SURFACE))
            painter.drawRoundedRect(area, px(14), px(14))
            picture = QRect(0, 0, px(32), px(32))
            picture.moveCenter(area.center() - QPoint(0, px(14)))
            name = screen.lower()
            style.icon(f"{name}-active" if is_chosen else name).paint(painter, picture)
            painter.setPen(QColor(style.ACCENT if is_chosen else style.TEXT))
            text = area.adjusted(0, area.height() // 2 + px(10), 0, 0)
            painter.drawText(text, Qt.AlignmentFlag.AlignCenter, screen)
