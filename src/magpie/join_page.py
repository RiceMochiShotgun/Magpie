from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QStackedLayout, QWidget

from magpie.cards import Action, Card, CardItem, CardView
from magpie.converter import MUSIC_CODECS, SOURCES, Kind, kind_of
from magpie.ffmpeg import length_in_seconds, read_details
from magpie.joining import join
from magpie.task import Task
from magpie.widgets import (
    FileDrop,
    Notice,
    column,
    menu_button,
    pick_files,
    push_button,
    row,
    run_in_background,
)
from magpie.work import Progress, clock


class JoinItem(CardItem):
    def __init__(self, file: Path) -> None:
        self.file = file
        self.seconds: float | None = None

    def card(self) -> Card:
        return Card(
            title=self.file.stem,
            detail=clock(self.seconds),
            badge=self.file.suffix.removeprefix(".").upper(),
            actions=(Action.REMOVE,),
            has_thumbnail=False,
        )


class JoinPage(FileDrop, QWidget):
    measured = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.view = CardView(reorderable=True)
        self.files = self.view.cards
        self.saving = Task()
        self.kind = Kind.MUSIC
        self.add = push_button("Add files")
        self.hint = QLabel("Drag them into the right order")
        self.length = QLabel()
        self.notice = Notice()
        self.clear = push_button("Clear", "quiet")
        self.target = menu_button("MP3", MUSIC_CODECS, self.choose_target)
        self.save = push_button("Join", "primary")
        self.empty = QLabel(
            "Drop songs here to make one song, or videos to make one video",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        bottom = row(self.notice, self.clear, self.target, self.save)
        bottom.setStretchFactor(self.notice, 1)
        layout = column(
            row(self.add, self.hint, None, self.length),
            self.list_area,
            bottom,
            parent=self,
            margin=24,
        )
        layout.setStretchFactor(self.list_area, 1)
        self.connect_signals()
        self.choose_target("MP3")
        self.notice.say("")
        self.refresh_controls()

    def connect_signals(self) -> None:
        self.add.clicked.connect(self.choose_files)
        self.clear.clicked.connect(self.clear_files)
        self.save.clicked.connect(self.save_or_cancel)
        self.view.action_requested.connect(self.perform)
        self.measured.connect(self.receive_length)
        self.saving.reported.connect(self.show_progress)
        self.saving.finished.connect(self.report_saved)
        self.saving.failed.connect(self.report_problem)

    def choose_files(self) -> None:
        known = f"{SOURCES[Kind.MUSIC]} {SOURCES[Kind.VIDEO]}"
        self.add_files(pick_files(self, "Songs and videos", known))

    def add_files(self, files: list[Path]) -> None:
        if self.saving.is_running:
            return
        fitting = [file for file in files if file.is_file()]
        if not self.files.items:
            kinds = [kind_of(file) for file in fitting]
            self.kind = next((k for k in kinds if k in (Kind.MUSIC, Kind.VIDEO)), Kind.MUSIC)
        items = [JoinItem(file) for file in fitting if kind_of(file) is self.kind]
        added = {item.file for item in items}
        skipped = [file.name for file in files if file not in added]
        wanted = "a song" if self.kind is Kind.MUSIC else "a video"
        self.notice.say(f"Not {wanted}: {', '.join(skipped)}" if skipped else "")
        self.files.extend(items)
        run_in_background(self.measure, items)
        self.refresh_controls()

    def measure(self, items: list[JoinItem]) -> None:
        for item in items:
            self.measured.emit(item, length_in_seconds(read_details(item.file)))

    def receive_length(self, item: JoinItem, seconds: float | None) -> None:
        item.seconds = seconds
        self.files.refresh(item)
        self.refresh_controls()

    def perform(self, item: JoinItem, _: Action) -> None:
        self.files.remove(item)
        self.refresh_controls()

    def clear_files(self) -> None:
        for item in list(self.files.items):
            self.files.remove(item)
        self.notice.say("")
        self.refresh_controls()

    def choose_target(self, target: str) -> None:
        self.chosen_target = target
        self.target.setText(target)

    # Saving

    def save_or_cancel(self) -> None:
        if self.saving.is_running:
            self.saving.cancel()
            self.notice.say("")
        else:
            self.notice.say("Joining")
            target = "MP4" if self.kind is Kind.VIDEO else self.chosen_target
            self.saving.start(join, [item.file for item in self.files.items], target)
        self.refresh_controls()

    def show_progress(self, progress: Progress) -> None:
        self.notice.say(progress.describe())

    def report_saved(self, saved: Path) -> None:
        self.notice.say(f"Saved {saved.name}", saved.parent)
        self.refresh_controls()

    def report_problem(self, problem: str) -> None:
        self.notice.say(problem)
        self.refresh_controls()

    def refresh_controls(self) -> None:
        count, is_saving = len(self.files.items), self.saving.is_running
        self.list_area.setCurrentWidget(self.view if count else self.empty)
        self.hint.setVisible(count > 1)
        self.length.setText(clock(sum(item.seconds or 0 for item in self.files.items)))
        self.length.setVisible(count > 1)
        self.view.setEnabled(not is_saving)
        self.add.setEnabled(not is_saving)
        self.clear.setVisible(count > 0 and not is_saving)
        self.target.setVisible(count > 0 and self.kind is Kind.MUSIC and not is_saving)
        self.save.setVisible(count > 0)
        self.save.setEnabled(count > 1 or is_saving)
        self.save.setText("Cancel" if is_saving else f"Join {count}" if count > 1 else "Join")

    def rescale(self) -> None:
        self.view.scheduleDelayedItemsLayout()

    def shut_down(self) -> None:
        self.saving.shut_down()
