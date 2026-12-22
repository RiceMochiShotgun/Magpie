from bisect import bisect_right
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from magpie import style
from magpie.marks import Mark, in_order, parse_clock, precise_clock
from magpie.style import px

NO_TIME = "No time yet"
TIME_WIDTH = 104
ROW_HEIGHT = 32


class MarkTable(QTableWidget):
    """Moments in a file with a name or a line of text, both editable in place."""

    edited = Signal()
    chosen = Signal(float)

    def __init__(self, hint: str) -> None:
        super().__init__(0, 2)
        self.hint = hint
        self.marks: list[Mark] = []
        self.current = -1
        self.is_filling = False
        self.horizontalHeader().hide()
        self.verticalHeader().hide()
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.setShowGrid(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemChanged.connect(self.read_item)
        self.cellClicked.connect(self.choose)

    def fill(self, marks: list[Mark]) -> None:
        self.is_filling = True
        self.marks = in_order(marks)
        self.current = -1
        self.setRowCount(len(self.marks))
        for row, mark in enumerate(self.marks):
            clock = NO_TIME if mark.seconds is None else precise_clock(mark.seconds)
            for column, text in enumerate((clock, mark.text)):
                item = QTableWidgetItem(text)
                item.setForeground(QColor(style.TEXT if column else style.MUTED))
                self.setItem(row, column, item)
        self.is_filling = False

    def replace_marks(self, marks: list[Mark]) -> None:
        self.fill(marks)
        self.edited.emit()

    def read_item(self, item: QTableWidgetItem) -> None:
        if self.is_filling:
            return
        mark, text = self.marks[item.row()], item.text().strip()
        if item.column() == 1:
            mark = replace(mark, text=text)
        elif (seconds := parse_clock(text)) is not None:
            mark = replace(mark, seconds=seconds, end=None)
        self.marks[item.row()] = mark
        self.replace_marks(self.marks)

    def choose(self, row: int, _: int) -> None:
        if self.marks[row].seconds is not None:
            self.chosen.emit(self.marks[row].seconds)

    def selected_rows(self) -> list[int]:
        return sorted(index.row() for index in self.selectionModel().selectedRows())

    def remove_selected(self) -> None:
        rows = set(self.selected_rows())
        self.replace_marks([mark for row, mark in enumerate(self.marks) if row not in rows])

    def next_without_time(self) -> int | None:
        return next((row for row, mark in enumerate(self.marks) if mark.seconds is None), None)

    def show_position(self, seconds: float) -> None:
        """Highlights the line that belongs to this moment."""
        times = [mark.seconds for mark in self.marks if mark.seconds is not None]
        current = bisect_right(times, seconds) - 1
        if current == self.current:
            return
        self.is_filling = True
        for row, color in ((self.current, style.TEXT), (current, style.ACCENT)):
            if 0 <= row < self.rowCount():
                self.item(row, 1).setForeground(QColor(color))
        self.is_filling = False
        self.current = current
        if current >= 0 and not self.selected_rows():
            self.scrollToItem(self.item(current, 1))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        is_editing = self.state() is QAbstractItemView.State.EditingState
        if event.key() == Qt.Key.Key_Delete and not is_editing:
            self.remove_selected()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self.marks:
            painter = QPainter(self.viewport())
            painter.setPen(QColor(style.MUTED))
            centred = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(self.viewport().rect(), centred, self.hint)

    def rescale(self) -> None:
        self.setColumnWidth(0, px(TIME_WIDTH))
        self.verticalHeader().setMinimumSectionSize(px(ROW_HEIGHT))
        self.verticalHeader().setDefaultSectionSize(px(ROW_HEIGHT))
        self.setMinimumHeight(px(4 * ROW_HEIGHT))
