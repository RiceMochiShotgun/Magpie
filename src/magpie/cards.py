from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import (
    QAbstractListModel,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListView,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)

from magpie import style
from magpie.style import px

THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT = 96, 54
CARD_HEIGHT = 72
CARD_GAP = 6
MARGIN = 12
ACTION_WIDTH = 30
BADGE_WIDTH = 92
FRAME_MILLISECONDS = 16
GLIDE = 0.15

Index = QModelIndex | QPersistentModelIndex


class Action(Enum):
    PLAY = ("Play", "play")
    SHOW_FOLDER = ("Show folder", "folder")
    RETRY = ("Try again", "retry")
    REMOVE = ("Remove from list", "remove")
    EDIT = ("Edit", "edit")

    def __init__(self, label: str, icon_name: str) -> None:
        self.label = label
        self.icon_name = icon_name


@dataclass
class Card:
    title: str
    detail: str = ""
    badge: str = ""
    badge_is_choice: bool = False
    actions: Sequence[Action] = (Action.REMOVE,)
    has_failed: bool = False
    is_new_title: bool = False
    is_new_detail: bool = False
    fraction: float | None = None
    thumbnail: QPixmap | None = None
    has_thumbnail: bool = True


class CardItem:
    shown_fraction = 0.0

    def card(self) -> Card:
        raise NotImplementedError


class CardModel(QAbstractListModel):
    def __init__(self) -> None:
        super().__init__()
        self.items: list = []

    def rowCount(self, parent: Index | None = None) -> int:
        return 0 if parent and parent.isValid() else len(self.items)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        item = self.items[index.row()]
        match role:
            case Qt.ItemDataRole.UserRole:
                return item
            case Qt.ItemDataRole.DisplayRole:
                return item.card().title
            case Qt.ItemDataRole.ToolTipRole if item.card().has_failed:
                return item.card().detail
        return None

    def insert(self, row: int, items: list) -> None:
        if not items:
            return
        self.beginInsertRows(QModelIndex(), row, row + len(items) - 1)
        self.items[row:row] = items
        self.endInsertRows()

    def extend(self, items: list) -> None:
        self.insert(len(self.items), items)

    def remove(self, item: CardItem) -> None:
        row = self.items.index(item)
        self.beginRemoveRows(QModelIndex(), row, row)
        del self.items[row]
        self.endRemoveRows()

    def move(self, source: int, target: int) -> None:
        target = max(0, min(target, len(self.items) - 1))
        if source == target:
            return
        # Qt counts the destination before the moved row is taken out.
        destination = target + 1 if target > source else target
        self.beginMoveRows(QModelIndex(), source, source, QModelIndex(), destination)
        self.items.insert(target, self.items.pop(source))
        self.endMoveRows()

    def refresh(self, item: CardItem) -> None:
        if item in self.items:
            index = self.index(self.items.index(item))
            self.dataChanged.emit(index, index)

    def refresh_all(self) -> None:
        if self.items:
            self.dataChanged.emit(self.index(0), self.index(len(self.items) - 1))


def card_area(row: QRect) -> QRect:
    return row.adjusted(0, 0, -px(4), -px(CARD_GAP))


def action_areas(area: QRect, card: Card) -> dict[Action, QRect]:
    width = px(ACTION_WIDTH)
    left = area.right() - px(MARGIN) - width * len(card.actions)
    return {
        action: QRect(left + width * position, area.top(), width, area.height())
        for position, action in enumerate(card.actions)
    }


def badge_area(area: QRect) -> QRect:
    right = area.right() - px(MARGIN) - px(ACTION_WIDTH)
    badge = QRect(0, 0, px(BADGE_WIDTH), px(28))
    badge.moveCenter(QPoint(right - badge.width() // 2, area.center().y()))
    return badge


class CardDelegate(QStyledItemDelegate):
    def __init__(self, view: "CardView") -> None:
        super().__init__(view)
        self.view = view

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(0, px(CARD_HEIGHT + CARD_GAP))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        item = index.data(Qt.ItemDataRole.UserRole)
        card = item.card()
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        area = card_area(option.rect)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = style.SURFACE_HOVER if hovered else style.SURFACE
        fill_rounded(painter, area, style.SURFACE_SELECTED if selected else background, 12)

        thumbnail = QRect(0, 0, px(THUMBNAIL_WIDTH), px(THUMBNAIL_HEIGHT))
        thumbnail.moveCenter(area.center())
        thumbnail.moveLeft(area.left() + px(MARGIN))
        if card.has_thumbnail:
            draw_thumbnail(painter, thumbnail, card.thumbnail)
        if hovered and self.view.reorderable:
            grip = QRect(area.left() - px(3), area.top(), px(18), area.height())
            style.icon("grip").paint(painter, grip)

        actions = action_areas(area, card)
        for action, place in actions.items():
            if hovered or action is Action.EDIT:
                style.icon(action.icon_name).paint(painter, centred_icon(place))
        shows_badge = not hovered or len(actions) == 1
        if shows_badge:
            draw_badge(painter, badge_area(area), card, hovered)
        text_right = badge_area(area).left() if shows_badge else actions[card.actions[0]].left()
        text_left = (thumbnail.right() if card.has_thumbnail else area.left() + px(4)) + px(14)
        text = QRect(text_left, area.top(), text_right - text_left - px(MARGIN), area.height())
        draw_text(painter, text, card, item.shown_fraction)
        painter.restore()


def fit_thumbnail(picture: bytes | None, pixel_ratio: float) -> QImage:
    image = QImage.fromData(picture or b"")
    if image.isNull():
        return image
    # Large enough to stay sharp when the window moves to a bigger monitor.
    detail = min(pixel_ratio * style.LARGEST_SCALE, 4)
    width, height = round(THUMBNAIL_WIDTH * detail), round(THUMBNAIL_HEIGHT * detail)
    filled = image.scaled(
        width,
        height,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    left, top = (filled.width() - width) // 2, (filled.height() - height) // 2
    return filled.copy(left, top, width, height)


def fill_rounded(painter: QPainter, area: QRect, color: str, radius: int) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(area, px(radius), px(radius))


def centred_icon(area: QRect) -> QRect:
    square = QRect(0, 0, px(style.ICON_SIZE), px(style.ICON_SIZE))
    square.moveCenter(area.center())
    return square


def draw_thumbnail(painter: QPainter, area: QRect, thumbnail: QPixmap | None) -> None:
    outline = QPainterPath()
    outline.addRoundedRect(area, px(7), px(7))
    painter.fillPath(outline, QColor(style.BACKGROUND))
    if thumbnail:
        painter.save()
        painter.setClipPath(outline)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(area, thumbnail)
        painter.restore()


def draw_badge(painter: QPainter, area: QRect, card: Card, hovered: bool) -> None:
    invites_click = card.badge_is_choice and hovered
    if invites_click:
        fill_rounded(painter, area, style.BACKGROUND, 8)
    painter.setPen(QColor(style.TEXT if invites_click else style.MUTED))
    painter.drawText(area, Qt.AlignmentFlag.AlignCenter, card.badge)


def draw_text(painter: QPainter, area: QRect, card: Card, shown_fraction: float) -> None:
    metrics = painter.fontMetrics()
    line = metrics.height()
    height = 2 * line + px(5) if card.detail else line
    if card.fraction is not None:
        height += px(12)
    top = area.center().y() - height // 2

    def draw_line(text: str, line_top: int, color: str) -> None:
        painter.setPen(QColor(color))
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, area.width())
        painter.drawText(area.left(), line_top + metrics.ascent(), elided)

    draw_line(card.title, top, style.ACCENT if card.is_new_title else style.TEXT)
    detail_stands_out = card.has_failed or card.is_new_detail
    draw_line(card.detail, top + line + px(5), style.ACCENT if detail_stands_out else style.MUTED)

    if card.fraction is not None:
        track = QRect(area.left(), top + 2 * line + px(13), area.width(), px(4))
        fill_rounded(painter, track, style.BACKGROUND, 2)
        track.setWidth(round(track.width() * shown_fraction))
        fill_rounded(painter, track, style.ACCENT, 2)


class CardView(QListView):
    action_requested = Signal(object, object)
    choice_requested = Signal(object, object)
    item_visible = Signal(object)
    selection_changed = Signal()
    # Carries the item and the menu, so that a screen can add its own entries.
    menu_opened = Signal(object, object)

    def __init__(self, reorderable: bool = False, multiselect: bool = False) -> None:
        super().__init__()
        self.cards = CardModel()
        self.reorderable = reorderable
        self.dragged: CardItem | None = None
        self.gliding: CardItem | None = None
        self.glide_timer = QTimer(self, interval=FRAME_MILLISECONDS)
        self.glide_timer.timeout.connect(self.glide)
        self.setModel(self.cards)
        self.setItemDelegate(CardDelegate(self))
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if multiselect:
            self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.selectionModel().selectionChanged.connect(lambda: self.selection_changed.emit())

    def selected_items(self) -> list:
        return [self.cards.items[row] for row in sorted(i.row() for i in self.selectedIndexes())]

    def shown_items(self) -> list:
        return [item for row, item in enumerate(self.cards.items) if not self.isRowHidden(row)]

    def show_only(self, is_wanted: Callable[[CardItem], bool]) -> None:
        for row, item in enumerate(self.cards.items):
            self.setRowHidden(row, not is_wanted(item))
        # Something that can't be seen must not be changed along with the rest.
        if len(self.shown_items()) < len(self.cards.items):
            hidden = [item for item in self.selected_items() if item not in self.shown_items()]
            self.select(hidden, QItemSelectionModel.SelectionFlag.Deselect)

    def selectAll(self) -> None:
        self.select(self.shown_items(), QItemSelectionModel.SelectionFlag.Select)

    def select(self, items: list, change: QItemSelectionModel.SelectionFlag) -> None:
        chosen = QItemSelection()
        for item in items:
            index = self.cards.index(self.cards.items.index(item))
            chosen.select(index, index)
        self.selectionModel().select(chosen, change)

    def start_gliding(self, item: CardItem) -> None:
        item.shown_fraction = 0
        self.gliding = item
        self.glide_timer.start()

    def stop_gliding(self) -> None:
        self.gliding = None
        self.glide_timer.stop()

    def glide(self) -> None:
        target = self.gliding.card().fraction or 0
        self.gliding.shown_fraction += GLIDE * (target - self.gliding.shown_fraction)
        self.cards.refresh(self.gliding)

    def item_at(self, position: QPoint) -> CardItem | None:
        return self.indexAt(position).data(Qt.ItemDataRole.UserRole)

    def area_at(self, position: QPoint) -> QRect:
        return card_area(self.visualRect(self.indexAt(position)))

    def action_at(self, position: QPoint) -> Action | None:
        item = self.item_at(position)
        if not item:
            return None
        areas = action_areas(self.area_at(position), item.card())
        return next((action for action, area in areas.items() if area.contains(position)), None)

    def is_on_choice(self, position: QPoint) -> bool:
        item = self.item_at(position)
        return (
            item is not None
            and item.card().badge_is_choice
            and badge_area(self.area_at(position)).contains(position)
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        for item in self.visible_items():
            self.item_visible.emit(item)

    def visible_items(self) -> list:
        first = self.indexAt(QPoint(1, 1)).row()
        visible_rows = self.viewport().height() // px(CARD_HEIGHT + CARD_GAP) + 2
        return self.cards.items[first : first + visible_rows] if first >= 0 else []

    def mousePressEvent(self, event: QMouseEvent) -> None:
        position = event.position().toPoint()
        if event.button() is not Qt.MouseButton.LeftButton:
            return
        if action := self.action_at(position):
            self.action_requested.emit(self.item_at(position), action)
        elif self.is_on_choice(position):
            self.choice_requested.emit(self.item_at(position), event.globalPosition().toPoint())
        else:
            super().mousePressEvent(event)
            self.dragged = self.item_at(position) if self.reorderable else None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        position = event.position().toPoint()
        if self.dragged in self.cards.items:
            self.drag_to(position)
            return
        super().mouseMoveEvent(event)
        clickable = self.action_at(position) or self.is_on_choice(position)
        shape = Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor
        self.viewport().setCursor(shape)

    def drag_to(self, position: QPoint) -> None:
        target = self.indexAt(QPoint(1, position.y()))
        if target.isValid():
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            self.cards.move(self.cards.items.index(self.dragged), target.row())
            self.scrollTo(self.currentIndex())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.dragged = None
        self.viewport().unsetCursor()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        position = event.position().toPoint()
        item = self.item_at(position)
        if item and not self.action_at(position):
            self.request_main_action(item)

    def request_main_action(self, item: CardItem) -> None:
        actions = item.card().actions
        for action in (Action.EDIT, Action.PLAY):
            if action in actions:
                self.action_requested.emit(item, action)
                return

    def keyPressEvent(self, event: QKeyEvent) -> None:
        item = self.currentIndex().data(Qt.ItemDataRole.UserRole)
        steps = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}
        moves_item = event.modifiers() & Qt.KeyboardModifier.AltModifier and self.reorderable
        if item and event.key() == Qt.Key.Key_Delete:
            for selected in self.selected_items():
                self.action_requested.emit(selected, Action.REMOVE)
        elif item and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.request_main_action(item)
        elif item and moves_item and event.key() in steps:
            row = self.currentIndex().row()
            self.cards.move(row, row + steps[event.key()])
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        item = self.item_at(event.pos())
        if not item:
            return
        if item not in self.selected_items():
            self.selectionModel().setCurrentIndex(
                self.indexAt(event.pos()), QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        menu = QMenu(self)
        for action in item.card().actions:
            menu.addAction(
                action.label, lambda chosen=action: self.action_requested.emit(item, chosen)
            )
        self.menu_opened.emit(item, menu)
        if self.reorderable and len(self.cards.items) > 1:
            menu.addSeparator()
            menu.addAction("Move to top", lambda: self.move_item(item, 0))
            menu.addAction("Move to bottom", lambda: self.move_item(item, len(self.cards.items)))
        menu.popup(event.globalPos())

    def move_item(self, item: CardItem, row: int) -> None:
        if item in self.cards.items:
            self.cards.move(self.cards.items.index(item), row)
