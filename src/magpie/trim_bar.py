from collections.abc import Iterable
from math import ceil, log2

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from magpie import style
from magpie.style import px
from magpie.widgets import push_button

HEIGHT, TALL_HEIGHT = 64, 150
HANDLE_WIDTH = 8
GRAB_DISTANCE = 12
SHORTEST_SECONDS = 0.1
NUDGE_SECONDS = 0.1
SNAP_DISTANCE = 5
CLICK_DISTANCE = 4
MOST_BARS = 500
SHORTEST_VIEW_SECONDS = 2
ZOOM_STEP = 1.25
BUTTON_ZOOM = 2
SCROLL_SHARE = 0.1
DEGREES_PER_NOTCH = 120
FRAME_MILLISECONDS = 16
GLIDE = 0.3
SMALLEST_GLIDE_SECONDS = 0.001
# A larger step than this is a jump to another place, not normal playing.
LONGEST_STEP_SECONDS = 1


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
        self.timer = QTimer(self, interval=FRAME_MILLISECONDS)
        self.timer.timeout.connect(self.glide)
        self.zoom_out = push_button("", "zoom", "zoom-out", "Ctrl with the mouse wheel zooms too")
        self.zoom_in = push_button("", "zoom", "zoom-in", "Ctrl with the mouse wheel zooms too")
        for button, factor in ((self.zoom_out, 1 / BUTTON_ZOOM), (self.zoom_in, BUTTON_ZOOM)):
            button.setParent(self)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.ArrowCursor)
            button.clicked.connect(lambda _, f=factor: self.zoom(f, self.place_to_zoom()))
            button.hide()
        self.reset(0)

    def reset(self, seconds: float) -> None:
        self.length = self.end = seconds
        self.start = self.position = 0.0
        self.wave = np.zeros(0)
        # The seconds at both ends of the bar, and where they glide to.
        self.view = self.goal = (0.0, seconds)
        self.timer.stop()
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
        start, end = self.goal
        has_jumped = abs(seconds - self.position) > LONGEST_STEP_SECONDS
        was_shown = start <= self.position <= end
        self.position = seconds
        if self.held == "" and (has_jumped or was_shown) and not start <= seconds <= end:
            self.look_from(seconds - (end - start) * SCROLL_SHARE)
        self.update()

    def move_handle(self, handle: str, seconds: float) -> None:
        if handle == "start":
            self.start = min(max(seconds, 0), max(self.end - SHORTEST_SECONDS, 0))
        else:
            self.end = max(min(seconds, self.length), self.start + SHORTEST_SECONDS)
        self.last_held = handle
        self.update()
        self.trimmed.emit(getattr(self, handle))

    # Zooming

    @property
    def is_zoomed(self) -> bool:
        return self.goal[1] - self.goal[0] < self.length

    def place_to_zoom(self) -> float:
        start, end = self.goal
        return self.position if start <= self.position <= end else (start + end) / 2

    def zoom(self, factor: float, around: float) -> None:
        """Shows less or more, while one moment stays in place."""
        start, end = self.goal
        shortest = min(SHORTEST_VIEW_SECONDS, self.length)
        seconds = min(max((end - start) / factor, shortest), self.length)
        self.look_from(around - (around - start) * seconds / max(end - start, 0.001), seconds)

    def look_from(self, start: float, seconds: float | None = None) -> None:
        seconds = seconds or self.goal[1] - self.goal[0]
        start = min(max(start, 0), self.length - seconds)
        self.goal = (start, start + seconds)
        self.timer.start()
        self.refresh_buttons()

    def glide(self) -> None:
        distances = [goal - now for goal, now in zip(self.goal, self.view, strict=True)]
        if max(map(abs, distances)) < SMALLEST_GLIDE_SECONDS:
            self.view = self.goal
            self.timer.stop()
        else:
            start, end = (
                now + distance * GLIDE for now, distance in zip(self.view, distances, strict=True)
            )
            self.view = (start, end)
        self.update()

    def refresh_buttons(self) -> None:
        is_here = self.underMouse() and self.length > SHORTEST_VIEW_SECONDS
        self.zoom_in.setVisible(is_here)
        self.zoom_out.setVisible(is_here and self.is_zoomed)

    def wheelEvent(self, event: QWheelEvent) -> None:
        turned = event.angleDelta()
        notches = (turned.y() or turned.x()) / DEGREES_PER_NOTCH
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(ZOOM_STEP**notches, self.seconds_at(event.position().x()))
        elif self.is_zoomed:
            start, end = self.goal
            self.look_from(start - notches * SCROLL_SHARE * (end - start))
        else:
            event.ignore()

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self.refresh_buttons()

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self.refresh_buttons()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        side, gap = px(26), px(6)
        for number, button in enumerate((self.zoom_in, self.zoom_out), start=1):
            button.setFixedSize(QSize(side, side))
            button.move(self.width() - px(HANDLE_WIDTH) - number * (side + gap), gap)

    # Places

    def x_of(self, seconds: float) -> float:
        start, end = self.view
        room = self.width() - 2 * px(HANDLE_WIDTH)
        return px(HANDLE_WIDTH) + room * (seconds - start) / max(end - start, SHORTEST_SECONDS)

    def seconds_at(self, x: float) -> float:
        start, end = self.view
        room = self.width() - 2 * px(HANDLE_WIDTH)
        return start + min(max((x - px(HANDLE_WIDTH)) / room, 0), 1) * (end - start)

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
        if self.view[1] - self.view[0] < self.length:
            first, last = (self.width() * seconds / self.length for seconds in self.view)
            shown = QRectF(first, self.height() - px(3), last - first, px(3))
            painter.fillRect(shown, QColor(style.MUTED))

    def wave_picture(self) -> QPixmap:
        """The wave is drawn again only when it changes, because the position moves all the time."""
        looks = (
            self.size(),
            self.devicePixelRatioF(),
            self.start,
            self.end,
            self.view,
            id(self.wave),
        )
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
        for seconds, next_seconds, loudness in self.bars():
            is_kept = self.start <= seconds <= self.end
            x, half = self.x_of(seconds), max(loudness * tallest, 0.5)
            bar = QRectF(x, middle - half, self.x_of(next_seconds) - x, 2 * half)
            painter.fillRect(bar, QColor(style.MUTED if is_kept else style.SURFACE_SELECTED))

    def bars(self) -> Iterable[tuple[float, float, float]]:
        """The start, end and loudness of each bar in view, few enough to draw quickly."""
        if not len(self.wave):
            return []
        per_second = len(self.wave) / self.length
        shown = (self.view[1] - self.view[0]) * per_second
        # Doubling the width keeps the bars in place while zooming and scrolling.
        width = 2 ** max(ceil(log2(shown / MOST_BARS)), 0)
        first = int(self.view[0] * per_second) // width * width
        last = min(ceil(self.view[1] * per_second), len(self.wave))
        places = np.arange(first, last, width)
        loudest = np.maximum.reduceat(self.wave[first:last], places - first)
        return zip(places / per_second, (places + width) / per_second, loudest, strict=True)

    def rescale(self, is_tall: bool) -> None:
        self.setFixedHeight(px(TALL_HEIGHT if is_tall else HEIGHT))
