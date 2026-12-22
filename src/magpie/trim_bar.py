import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import QWidget

from magpie import style
from magpie.style import px

HEIGHT, TALL_HEIGHT = 64, 150
HANDLE_WIDTH = 8
GRAB_DISTANCE = 12
SHORTEST_SECONDS = 0.1
NUDGE_SECONDS = 0.1


class TrimBar(QWidget):
    """The length of a file, with a handle at each end of the part to keep."""

    trimmed = Signal(float)
    mark_moved = Signal(int, float)
    sought = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.held: str | int = ""
        self.last_held = "start"
        self.reset(0)

    def reset(self, seconds: float) -> None:
        self.length = self.end = seconds
        self.start = self.position = 0.0
        self.wave = np.zeros(0)
        self.show_marks([])

    def show_marks(self, marks: list[float], can_move: bool = False) -> None:
        self.marks = marks
        self.marks_can_move = can_move
        self.update()

    def show_wave(self, wave: np.ndarray) -> None:
        self.wave = wave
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
        if self.marks_can_move:
            distances |= {place: abs(x - self.x_of(mark)) for place, mark in enumerate(self.marks)}
        nearest = min(distances, key=distances.get)
        return nearest if distances[nearest] <= px(GRAB_DISTANCE) else None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        handle = self.handle_at(event.position().x())
        self.held = "position" if handle is None else handle
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        x = event.position().x()
        if self.held == "position":
            self.sought.emit(self.seconds_at(x))
        elif isinstance(self.held, int):
            self.mark_moved.emit(self.held, self.seconds_at(x))
        elif self.held:
            self.move_handle(self.held, self.seconds_at(x))
        else:
            shape = (
                Qt.CursorShape.SizeHorCursor if self.handle_at(x) else Qt.CursorShape.ArrowCursor
            )
            self.setCursor(shape)

    def mouseReleaseEvent(self, _: QMouseEvent) -> None:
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
        self.paint_wave(painter)
        for mark in self.marks:
            line = QRectF(self.x_of(mark), 0, px(2), self.height())
            painter.fillRect(line, QColor(style.ACCENT))
        painter.fillRect(QRectF(self.x_of(self.position), 0, px(2), self.height()), style.TEXT)
        for x in (left - px(HANDLE_WIDTH), right):
            painter.fillRect(QRectF(x, 0, px(HANDLE_WIDTH), self.height()), QColor(style.ACCENT))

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
