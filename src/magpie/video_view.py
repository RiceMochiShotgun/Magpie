from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen, QResizeEvent
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
    QStyleOptionGraphicsItem,
    QWidget,
)

from magpie import style
from magpie.editing import Crop
from magpie.style import px

GRAB_DISTANCE = 16
SMALLEST_PART = 0.05
# Which side of the box is held, across and down: -1 is left or top, 1 is right or bottom.
Grip = tuple[int, int]


def largest_box(frame: QRectF, ratio: float | None) -> QRectF:
    size = frame.size()
    if ratio:
        size = QSizeF(ratio, 1).scaled(size, Qt.AspectRatioMode.KeepAspectRatio)
    box = QRectF(QPointF(), size)
    box.moveCenter(frame.center())
    return box


def move_box(box: QRectF, frame: QRectF, distance: QPointF) -> QRectF:
    moved = box.translated(distance)
    moved.moveLeft(min(max(moved.left(), frame.left()), frame.right() - box.width()))
    moved.moveTop(min(max(moved.top(), frame.top()), frame.bottom() - box.height()))
    return moved


def resize_box(
    box: QRectF, frame: QRectF, grip: Grip, point: QPointF, ratio: float | None
) -> QRectF:
    """Drags one side or corner to a point while the opposite one stays in place."""
    across, down = grip
    smallest = SMALLEST_PART * min(frame.width(), frame.height())
    fixed_x = box.right() if across < 0 else box.left()
    fixed_y = box.bottom() if down < 0 else box.top()
    room_x = fixed_x - frame.left() if across < 0 else frame.right() - fixed_x
    room_y = fixed_y - frame.top() if down < 0 else frame.bottom() - fixed_y
    width = (point.x() - fixed_x) * across if across else box.width()
    height = (point.y() - fixed_y) * down if down else box.height()
    if ratio:
        width = max(width if across else 0, height * ratio if down else 0, smallest)
        width = min(width, room_x, room_y * ratio)
        height = width / ratio
    width, height = min(max(width, smallest), room_x), min(max(height, smallest), room_y)
    left = fixed_x - width if across < 0 else fixed_x
    top = fixed_y - height if down < 0 else fixed_y
    return QRectF(left, top, width, height)


class CropBox(QGraphicsItem):
    def __init__(self, video: QGraphicsVideoItem) -> None:
        super().__init__(video)
        self.frame = QRectF()
        self.box = QRectF()
        self.ratio: float | None = None
        self.grip: Grip = (0, 0)
        self.reach = 0.0
        self.hide()

    def fill(self, frame: QRectF, ratio: float | None) -> None:
        self.prepareGeometryChange()
        self.frame, self.ratio = frame, ratio
        self.box = largest_box(frame, ratio)
        self.update()

    def crop(self) -> Crop:
        if not self.isVisible() or self.frame.isEmpty():
            return Crop()
        width, height = self.frame.width(), self.frame.height()
        return Crop(
            self.box.left() / width,
            self.box.top() / height,
            self.box.width() / width,
            self.box.height() / height,
        )

    def boundingRect(self) -> QRectF:
        return self.frame

    def paint(self, painter: QPainter, _: QStyleOptionGraphicsItem, __: QWidget) -> None:
        outside = QPainterPath()
        outside.addRect(self.frame)
        outside.addRect(self.box)
        painter.fillPath(outside, QColor(0, 0, 0, 150))
        pen = QPen(QColor(style.ACCENT), px(2))
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawRect(self.box)
        size = self.reach / 2
        for corner in (
            self.box.topLeft(),
            self.box.topRight(),
            self.box.bottomLeft(),
            self.box.bottomRight(),
        ):
            square = QRectF(0, 0, size, size)
            square.moveCenter(corner)
            painter.fillRect(square, QColor(style.ACCENT))

    def grip_at(self, point: QPointF) -> Grip:
        def side(value: float, first: float, last: float) -> int:
            if abs(value - first) < self.reach:
                return -1
            return 1 if abs(value - last) < self.reach else 0

        return (
            side(point.x(), self.box.left(), self.box.right()),
            side(point.y(), self.box.top(), self.box.bottom()),
        )

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self.grip = self.grip_at(event.pos())

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self.grip == (0, 0):
            self.box = move_box(self.box, self.frame, event.pos() - event.lastPos())
        else:
            self.box = resize_box(self.box, self.frame, self.grip, event.pos(), self.ratio)
        self.update()


class VideoView(QGraphicsView):
    """Plays a video turned and with a box over the part to keep."""

    cropped = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QColor(style.BACKGROUND))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setScene(QGraphicsScene(self))
        self.video = QGraphicsVideoItem()
        self.scene().addItem(self.video)
        self.crop_box = CropBox(self.video)
        self.quarter_turns = 0
        self.video.nativeSizeChanged.connect(self.use_size)

    def use_size(self, size: QSizeF) -> None:
        if size.isEmpty() or size == self.video.size():
            return
        self.video.setSize(size)
        self.scene().setSceneRect(self.video.boundingRect())
        self.crop_box.fill(QRectF(QPointF(), size), self.crop_box.ratio)
        self.fit()

    def turn(self, quarter_turns: int) -> None:
        self.quarter_turns = quarter_turns % 4
        self.fit()

    def show_crop(self, is_on: bool, ratio: float | None = None) -> None:
        # The box sits on the unturned video, so a shape for a sideways video is turned too.
        is_sideways = self.quarter_turns % 2 == 1
        self.crop_box.fill(self.crop_box.frame, 1 / ratio if ratio and is_sideways else ratio)
        self.crop_box.setVisible(is_on)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        self.cropped.emit()

    def fit(self) -> None:
        self.resetTransform()
        self.rotate(90 * self.quarter_turns)
        self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        across = self.mapToScene(px(GRAB_DISTANCE), 0) - self.mapToScene(0, 0)
        self.crop_box.reach = abs(across.x()) + abs(across.y())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.fit()
