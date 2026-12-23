from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QWidget,
)

from magpie.marks import parse_clock
from magpie.widgets import column, plain_label, push_button, row
from magpie.work import clock


class PartPanel(QFrame):
    """Asks for the start and end of the part to download."""

    chosen = Signal(object)

    def __init__(self) -> None:
        super().__init__(objectName="panel")
        self.title = plain_label(name="title")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.start = QLineEdit(placeholderText="Start, like 1:20")
        self.end = QLineEdit(placeholderText="End, like 3:45")
        self.whole = push_button("Whole length", "quiet")
        self.cancel = push_button("Cancel", "quiet")
        self.apply = push_button("Use this part", "primary")
        column(
            self.title,
            row(self.start, QLabel("to"), self.end),
            row(self.whole, None, self.cancel, self.apply),
            parent=self,
            gap=8,
            margin=14,
        )
        self.seconds: float | None = None
        self.cancel.clicked.connect(self.hide)
        self.whole.clicked.connect(lambda: self.choose(None))
        self.apply.clicked.connect(self.read)
        for field in (self.start, self.end):
            field.returnPressed.connect(self.read)
        self.hide()

    def open_for(self, title: str, part: tuple[float, float] | None, seconds: float | None) -> None:
        self.seconds = seconds
        self.title.setText(f"Only a part of {title}")
        self.start.setText(clock(part[0]) if part else "0:00")
        self.end.setText(clock(part[1] if part else seconds))
        self.whole.setVisible(part is not None)
        self.show()
        self.start.setFocus()
        self.start.selectAll()

    def read(self) -> None:
        start, end = (read_time(field.text()) for field in (self.start, self.end))
        if start is None or end is None:
            self.title.setText("Type both times like 1:20")
        elif end <= start:
            self.title.setText("The end has to come after the start")
        elif self.seconds and start >= self.seconds:
            self.title.setText(f"This one is only {clock(self.seconds)} long")
        else:
            self.choose((start, min(end, self.seconds or end)))

    def choose(self, part: tuple[float, float] | None) -> None:
        self.hide()
        self.chosen.emit(part)


def read_time(text: str) -> float | None:
    text = text.strip()
    return float(text) if text.isdecimal() else parse_clock(text)


class ItemPicker(QWidget):
    """Lets someone keep only some items of a playlist."""

    picked = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.jobs: list = []
        self.items = QListWidget()
        self.items.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.switch = push_button("", "quiet")
        self.done = push_button("", "highlighted")
        layout = column(row(self.switch, None, self.done), self.items, parent=self, gap=6)
        layout.setStretchFactor(self.items, 1)
        self.items.itemChanged.connect(self.refresh)
        self.items.itemClicked.connect(self.toggle)
        self.switch.clicked.connect(self.switch_all)
        self.done.clicked.connect(lambda: self.picked.emit(self.unwanted()))

    def open_for(self, jobs: list) -> None:
        self.jobs = jobs
        self.items.clear()
        for job in jobs:
            length = clock(job.media.seconds)
            name = job.media.title or job.media.url
            item = QListWidgetItem(f"{name}   ·   {length}" if length else name)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked)
            self.items.addItem(item)
        self.refresh()

    def rows(self) -> list[QListWidgetItem]:
        return [self.items.item(number) for number in range(self.items.count())]

    def toggle(self, item: QListWidgetItem) -> None:
        is_checked = item.checkState() is Qt.CheckState.Checked
        item.setCheckState(Qt.CheckState.Unchecked if is_checked else Qt.CheckState.Checked)

    def unwanted(self) -> list:
        return [
            job
            for job, item in zip(self.jobs, self.rows(), strict=True)
            if item.checkState() is Qt.CheckState.Unchecked
        ]

    def switch_all(self) -> None:
        state = Qt.CheckState.Checked if self.unwanted() else Qt.CheckState.Unchecked
        for item in self.rows():
            item.setCheckState(state)

    def refresh(self) -> None:
        if self.items.count() < len(self.jobs):
            return
        unwanted = len(self.unwanted())
        self.switch.setText("Choose all" if unwanted else "Choose none")
        self.done.setText(f"Keep {len(self.jobs) - unwanted} of {len(self.jobs)}")
