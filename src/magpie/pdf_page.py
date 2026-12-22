from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QModelIndex, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QContextMenuEvent, QImage, QKeyEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QListView,
    QMenu,
    QStackedLayout,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from magpie import style
from magpie.cards import Action, Card, CardItem, CardView, fill_rounded
from magpie.converter import SOURCES, Kind, kind_of
from magpie.files import unused_name
from magpie.pdf import Page, draw_page, list_pages, save_page, save_page_as_picture, save_pdf
from magpie.pictures import as_qt_image
from magpie.style import px
from magpie.task import Task
from magpie.widgets import FileDrop, Notice, column, menu_button, pick_files, push_button, row
from magpie.work import Failed

TILE_WIDTH, TILE_HEIGHT = 148, 206
NAME_HEIGHT = 30
SMALL_MARGIN = 10
PICTURE_SIZE = 420
ONE_PDF, SEPARATE_PDFS, PICTURES = "One PDF", "A PDF for each page", "A picture of each page"


class PageItem(CardItem):
    def __init__(self, page: Page) -> None:
        self.page = page
        self.picture: QPixmap | None = None
        self.picture_requested = False

    def card(self) -> Card:
        name = self.page.source.name
        if not self.page.is_picture:
            name = f"{name}, page {self.page.number + 1}"
        return Card(title=name, actions=(Action.REMOVE,))


class PageDelegate(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(px(TILE_WIDTH), px(TILE_HEIGHT))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        item = index.data(Qt.ItemDataRole.UserRole)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        margin = px(4)
        tile = option.rect.adjusted(margin, margin, -margin, -margin)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        background = style.SURFACE_HOVER if hovered else style.SURFACE
        fill_rounded(painter, tile, style.SURFACE_SELECTED if selected else background, 12)
        margin = px(SMALL_MARGIN)
        room = tile.adjusted(margin, margin, -margin, -px(NAME_HEIGHT))
        if item.picture:
            draw_centred(painter, room, item.picture, item.page.quarter_turns)
        painter.setPen(style.ACCENT if selected else style.MUTED)
        name = QRect(tile.left(), room.bottom(), tile.width(), px(NAME_HEIGHT))
        painter.drawText(name, Qt.AlignmentFlag.AlignCenter, str(index.row() + 1))
        painter.restore()


def draw_centred(painter: QPainter, room: QRect, picture: QPixmap, quarter_turns: int) -> None:
    is_sideways = quarter_turns % 2 == 1
    space = room.size().transposed() if is_sideways else room.size()
    place = QRect(QPoint(), picture.size().scaled(space, Qt.AspectRatioMode.KeepAspectRatio))
    place.moveCenter(QPoint())
    painter.save()
    painter.translate(room.center())
    painter.rotate(90 * quarter_turns)
    painter.drawPixmap(place, picture)
    painter.restore()


class PageView(CardView):
    """Pages in a grid, in the order they will be saved."""

    turn_requested = Signal()
    delete_requested = Signal()

    def __init__(self) -> None:
        super().__init__(reorderable=True, multiselect=True)
        self.setItemDelegate(PageDelegate(self))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)

    def action_at(self, _: QPoint) -> None:
        return None

    def visible_items(self) -> list:
        height = self.viewport().height() + px(TILE_HEIGHT)
        area = QRect(0, -px(TILE_HEIGHT), self.viewport().width(), height + px(TILE_HEIGHT))
        return [
            item
            for row, item in enumerate(self.cards.items)
            if area.intersects(self.visualRect(self.cards.index(row)))
        ]

    def drag_to(self, position: QPoint) -> None:
        target = self.indexAt(position)
        if target.isValid():
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            self.cards.move(self.cards.items.index(self.dragged), target.row())
            self.scrollTo(target)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        steps = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}
        row_number = self.currentIndex().row()
        if event.key() == Qt.Key.Key_Delete:
            self.delete_requested.emit()
        elif event.modifiers() & Qt.KeyboardModifier.AltModifier and event.key() in steps:
            if row_number >= 0:
                self.cards.move(row_number, row_number + steps[event.key()])
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        index = self.indexAt(event.pos())
        if not index.isValid():
            return
        if not self.selectionModel().isSelected(index):
            self.clearSelection()
            self.setCurrentIndex(index)
        menu = QMenu(self)
        menu.addAction("Rotate", self.turn_requested.emit)
        menu.addAction("Delete", self.delete_requested.emit)
        menu.popup(event.globalPos())


class PdfPage(FileDrop, QWidget):
    picture_drawn = Signal(object, QImage)

    def __init__(self) -> None:
        super().__init__()
        self.view = PageView()
        self.pages = self.view.cards
        self.opening, self.saving = Task(), Task()
        self.to_open: list[Path] = []
        self.problems: list[str] = []
        self.drawing = ThreadPoolExecutor(max_workers=1)

        self.add = push_button("Add files")
        self.turn = push_button("Rotate")
        self.delete = push_button("Delete")
        self.select_all = push_button("Select all", "quiet")
        self.count = QLabel()
        self.notice = Notice()
        self.clear = push_button("Clear", "quiet")
        self.save = menu_button("Save", (ONE_PDF, SEPARATE_PDFS, PICTURES), self.save_as)
        self.save.setProperty("look", "primary")
        self.empty = QLabel(
            "Drop PDFs or pictures here to merge, split or rearrange them",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        bottom = row(self.notice, self.clear, self.save)
        bottom.setStretchFactor(self.notice, 1)
        layout = column(
            row(self.add, self.turn, self.delete, None, self.count, self.select_all),
            self.list_area,
            bottom,
            parent=self,
            margin=24,
        )
        layout.setStretchFactor(self.list_area, 1)
        self.connect_signals()
        self.notice.say("")
        self.refresh_controls()

    def connect_signals(self) -> None:
        self.add.clicked.connect(self.choose_files)
        self.turn.clicked.connect(self.turn_pages)
        self.delete.clicked.connect(self.delete_pages)
        self.select_all.clicked.connect(self.view.selectAll)
        self.clear.clicked.connect(self.clear_pages)
        self.view.turn_requested.connect(self.turn_pages)
        self.view.delete_requested.connect(self.delete_pages)
        self.view.item_visible.connect(self.request_picture)
        self.view.selection_changed.connect(self.refresh_controls)
        self.picture_drawn.connect(self.receive_picture)
        self.opening.reported.connect(self.receive_pages)
        self.opening.finished.connect(self.open_next)
        self.saving.reported.connect(self.notice.say)
        self.saving.finished.connect(self.report_saved)
        self.saving.failed.connect(self.report_problem)

    # Adding

    def choose_files(self) -> None:
        known = f"pdf {SOURCES[Kind.PICTURE]}"
        self.add_files(pick_files(self, "PDFs and pictures", known))

    def add_files(self, files: list[Path]) -> None:
        self.problems = []
        self.notice.say("")
        self.to_open += files
        if not self.opening.is_running:
            self.open_next()

    def open_next(self) -> None:
        if self.to_open:
            files, self.to_open = self.to_open, []
            self.opening.start(open_files, files)
        self.refresh_controls()

    def receive_pages(self, found: list[Page] | str) -> None:
        if isinstance(found, str):
            self.problems.append(found)
            self.notice.say(" ".join(self.problems))
        else:
            self.pages.extend([PageItem(page) for page in found])
        self.refresh_controls()

    def request_picture(self, item: PageItem) -> None:
        if not item.picture_requested:
            item.picture_requested = True
            self.drawing.submit(self.draw, item, replace(item.page, quarter_turns=0))

    def draw(self, item: PageItem, page: Page) -> None:
        try:
            self.picture_drawn.emit(item, as_qt_image(draw_page(page, PICTURE_SIZE)))
        except Exception:
            # The page stays blank in the list; saving it gives the real error.
            return

    def receive_picture(self, item: PageItem, picture: QImage) -> None:
        item.picture = QPixmap.fromImage(picture)
        self.pages.refresh(item)

    # Changing

    def turn_pages(self) -> None:
        for item in self.view.selected_items():
            item.page = replace(item.page, quarter_turns=(item.page.quarter_turns + 1) % 4)
            self.pages.refresh(item)

    def delete_pages(self) -> None:
        for item in self.view.selected_items():
            self.pages.remove(item)
        self.view.clearSelection()
        self.refresh_controls()

    def clear_pages(self) -> None:
        self.view.selectAll()
        self.delete_pages()
        self.notice.say("")

    # Saving

    def save_as(self, kind: str) -> None:
        pages = [item.page for item in self.view.selected_items() or self.pages.items]
        first = pages[0].source
        if kind == ONE_PDF:
            name = unused_name(first.parent, f"{first.stem} (edited)", ".pdf")
            suggested = str(first.with_name(f"{name}.pdf"))
            chosen, _ = QFileDialog.getSaveFileName(self, "Save PDF", suggested, "PDF (*.pdf)")
            if chosen:
                result = Path(chosen)
                if result.suffix.lower() != ".pdf":
                    result = result.with_name(f"{result.name}.pdf")
                self.start_saving(save_one, pages, result)
        else:
            folder = first.parent / unused_name(first.parent, f"{first.stem} pages", "")
            save = save_page if kind == SEPARATE_PDFS else save_page_as_picture
            self.start_saving(save_each, pages, folder, save)

    def start_saving(self, save: Callable[..., Path], *arguments: object) -> None:
        self.notice.say("Saving")
        self.saving.start(save, *arguments)
        self.refresh_controls()

    def report_saved(self, saved: Path) -> None:
        folder = saved if saved.is_dir() else saved.parent
        self.notice.say(f"Saved {saved.name}", folder)
        self.refresh_controls()

    def report_problem(self, problem: str) -> None:
        self.notice.say(problem)
        self.refresh_controls()

    def refresh_controls(self) -> None:
        count, selected = len(self.pages.items), len(self.view.selected_items())
        is_saving = self.saving.is_running
        self.list_area.setCurrentWidget(self.view if count else self.empty)
        for button in (self.turn, self.delete):
            button.setVisible(selected > 0)
        self.count.setText(f"{selected} of {count} selected" if selected else f"{count} pages")
        self.count.setVisible(count > 1)
        self.select_all.setVisible(count > 1 and selected < count)
        self.clear.setVisible(count > 0 and not is_saving)
        self.save.setVisible(count > 0)
        self.save.setEnabled(not is_saving)
        self.save.setText(f"Save {selected} selected" if selected else "Save all")

    def rescale(self) -> None:
        self.view.scheduleDelayedItemsLayout()

    def shut_down(self) -> None:
        self.drawing.shutdown(cancel_futures=True)
        for task in (self.opening, self.saving):
            task.shut_down()


# These run on worker threads.


def open_files(files: list[Path], report: Callable[[object], None], cancelled: Event) -> None:
    for file in files:
        if cancelled.is_set():
            return
        if file.suffix.lower() != ".pdf" and kind_of(file) is not Kind.PICTURE:
            report(f"{file.name} isn't a PDF or a picture.")
            continue
        try:
            report(list_pages(file))
        except Failed as error:
            report(str(error))


def save_one(pages: list[Page], result: Path, *_: object) -> Path:
    save_pdf(pages, result)
    return result


def save_each(
    pages: list[Page],
    folder: Path,
    save: Callable[..., None],
    report: Callable[[str], None],
    cancelled: Event,
) -> Path:
    for number, page in enumerate(pages, start=1):
        if cancelled.is_set():
            break
        report(f"Saving page {number} of {len(pages)}")
        save(page, number, folder)
    return folder
