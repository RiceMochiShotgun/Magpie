from collections.abc import Iterable

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from magpie import style
from magpie.style import px

HEIGHT, TALL_HEIGHT = 64, 150
HANDLE_WIDTH = 8
GRAB_DISTANCE = 12
SHORTEST_SECONDS = 0.1
NUDGE_SECONDS = 0.1
SNAP_DISTANCE = 5
CLICK_DISTANCE = 4


class TrimBar(QWidget):
    """The length of a file, with a handle at each end of the part to keep."""

    trimmed = Signal(float)
    mark_moved = Signal(int, float)
    mark_clicked = Signal(int)
    sought = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.held: str | int = ""
        self.pressed_x = 0.0
        self.is_dragging = False
        self.last_held = "start"
        self.drawn_wave = QPixmap()
        self.drawn_looks: tuple = ()
        self.reset(0)

    def reset(self, seconds: float) -> None:
        self.length = self.end = seconds
        self.start = self.position = 0.0
        self.wave = np.zeros(0)
        self.show_marks([])

    def show_marks(
        self,
        marks: list[float],
        movable: Iterable[int] = (),
        snaps_to: Iterable[float] = (),
        shows_snaps: bool = False,
    ) -> None:
        self.marks, self.movable = marks, set(movable)
        self.snaps_to = list(snaps_to)
        self.guides = self.snaps_to if shows_snaps else []
        self.update()

    def show_wave(self, wave: np.ndarray) -> None:
        self.wave, self.drawn_looks = wave, ()
        self.update()

    def show_position(self, seconds: float) -> None:
        self.position = seconds
        self.update()

    def move_handle(self, handle: str, seconds: float) -> None:
        if handle == "start":
            self.start = min(max(seconds, 0), max(self.end - SHORTEST_SECONDS, 0))
        else:
            self.end = max(min(seconds, self.length), self.start + SHORTEST_SECONDS)
        self.last_held = handle
        self.update()
        self.trimmed.emit(getattr(self, handle))

    def x_of(self, seconds: float) -> float:
        room = self.width() - 2 * px(HANDLE_WIDTH)
        return px(HANDLE_WIDTH) + room * seconds / max(self.length, SHORTEST_SECONDS)

    def seconds_at(self, x: float) -> float:
        room = self.width() - 2 * px(HANDLE_WIDTH)
        return min(max((x - px(HANDLE_WIDTH)) / room, 0), 1) * self.length

    def handle_at(self, x: float) -> str | int | None:
        # The start handle sits left of its moment and the end handle right of it.
        distances = {
            "start": abs(x - self.x_of(self.start) + px(HANDLE_WIDTH) / 2),
            "end": abs(x - self.x_of(self.end) - px(HANDLE_WIDTH) / 2),
        }
        distances |= {place: abs(x - self.x_of(self.marks[place])) for place in self.movable}
        nearest = min(distances, key=distances.get)
        return nearest if distances[nearest] <= px(GRAB_DISTANCE) else None

    def snapped(self, seconds: float) -> float:
        nearest = min(self.snaps_to, key=lambda other: abs(other - seconds), default=seconds)
        is_close = abs(self.x_of(nearest) - self.x_of(seconds)) <= px(SNAP_DISTANCE)
        return nearest if is_close else seconds

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.pressed_x = event.position().x()
        self.is_dragging = False
        handle = self.handle_at(self.pressed_x)
        self.held = "position" if handle is None else handle
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        x = event.position().x()
        if self.held == "":
            is_free = self.handle_at(x) is None
            self.setCursor(Qt.CursorShape.ArrowCursor if is_free else Qt.CursorShape.SizeHorCursor)
            return
        if self.held == "position":
            self.sought.emit(self.seconds_at(x))
            return
        self.is_dragging = self.is_dragging or abs(x - self.pressed_x) >= px(CLICK_DISTANCE)
        if isinstance(self.held, int):
            if self.is_dragging:
                self.mark_moved.emit(self.held, self.seconds_at(x))
        elif self.is_dragging:
            self.move_handle(self.held, self.snapped(self.seconds_at(x)))

    def mouseReleaseEvent(self, _: QMouseEvent) -> None:
        if isinstance(self.held, int) and not self.is_dragging:
            self.mark_clicked.emit(self.held)
        self.held = ""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        steps = {Qt.Key.Key_Left: -NUDGE_SECONDS, Qt.Key.Key_Right: NUDGE_SECONDS}
        if event.key() in steps:
            seconds = getattr(self, self.last_held) + steps[event.key()]
            self.move_handle(self.last_held, seconds)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(self.rect()), px(10), px(10))
        painter.setClipPath(outline)
        painter.fillRect(self.rect(), QColor(style.SURFACE))
        left, right = self.x_of(self.start), self.x_of(self.end)
        kept = QRectF(left, 0, right - left, self.height())
        painter.fillRect(kept, QColor(style.SURFACE_SELECTED))
        painter.drawPixmap(0, 0, self.wave_picture())
        painter.setPen(QPen(QColor(style.ACCENT), px(1), Qt.PenStyle.DashLine))
        for guide in self.guides:
            x = self.x_of(guide)
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        for mark in self.marks:
            line = QRectF(self.x_of(mark), 0, px(2), self.height())
            painter.fillRect(line, QColor(style.ACCENT))
        painter.fillRect(QRectF(self.x_of(self.position), 0, px(2), self.height()), style.TEXT)
        for x in (left - px(HANDLE_WIDTH), right):
            painter.fillRect(QRectF(x, 0, px(HANDLE_WIDTH), self.height()), QColor(style.HANDLE))

    def wave_picture(self) -> QPixmap:
        """The wave is drawn again only when it changes, because the position moves all the time."""
        looks = (self.size(), self.devicePixelRatioF(), self.start, self.end, id(self.wave))
        if looks != self.drawn_looks:
            self.drawn_wave = QPixmap(self.size() * self.devicePixelRatioF())
            self.drawn_wave.setDevicePixelRatio(self.devicePixelRatioF())
            self.drawn_wave.fill(Qt.GlobalColor.transparent)
            with QPainter(self.drawn_wave) as painter:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                self.paint_wave(painter)
            self.drawn_looks = looks
        return self.drawn_wave

    def paint_wave(self, painter: QPainter) -> None:
        middle, tallest = self.height() / 2, self.height() * 0.42
        for number, loudness in enumerate(self.wave):
            seconds = self.length * number / len(self.wave)
            next_seconds = self.length * (number + 1) / len(self.wave)
            is_kept = self.start <= seconds <= self.end
            x, half = self.x_of(seconds), max(loudness * tallest, 0.5)
            bar = QRectF(x, middle - half, self.x_of(next_seconds) - x, 2 * half)
            painter.fillRect(bar, QColor(style.MUTED if is_kept else style.SURFACE_SELECTED))

    def rescale(self, is_tall: bool) -> None:
        self.setFixedHeight(px(TALL_HEIGHT if is_tall else HEIGHT))
