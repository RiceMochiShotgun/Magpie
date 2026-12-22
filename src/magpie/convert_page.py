from dataclasses import replace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QLabel, QMenu, QStackedLayout

from magpie.cards import Action, Card
from magpie.converter import SOURCES, TARGETS, Kind, convert, kind_of
from magpie.jobs import Job, JobPage, State
from magpie.pictures import HIGH_QUALITY, ORIGINAL_SIZE
from magpie.widgets import FileDrop, column, menu_button, open_path, pick_files, push_button, row

PICTURE_SIZES = {
    "Original size": None,
    "Up to 3840 pixels": 3840,
    "Up to 1920 pixels": 1920,
    "Up to 1280 pixels": 1280,
    "Up to 800 pixels": 800,
}
PICTURE_QUALITIES = {"High quality": HIGH_QUALITY, "Smaller file": 75, "Smallest file": 50}
TARGETS_WITH_QUALITY = ("JPG", "WebP", "HEIC", "AVIF")


class ConvertJob(Job):
    def __init__(self, source: Path, kind: Kind, target: str) -> None:
        self.source = source
        self.kind = kind
        self.target = target
        self.result: Path | None = None
        self.detail = self.waiting_detail()

    def waiting_detail(self) -> str:
        return str(self.source.parent)

    def card(self) -> Card:
        actions = {
            State.DONE: (Action.SHOW_FOLDER, Action.REMOVE),
            State.FAILED: (Action.RETRY, Action.REMOVE),
        }
        return Card(
            title=self.result.name if self.result else self.source.name,
            detail=self.detail,
            badge=self.target if self.result else f"to {self.target}",
            badge_is_choice=self.state is State.WAITING,
            actions=actions.get(self.state, (Action.REMOVE,)),
            has_failed=self.state is State.FAILED,
            has_thumbnail=False,
            fraction=self.fraction if self.state is State.RUNNING else None,
        )


class ConvertPage(FileDrop, JobPage):
    verb = "Convert"

    def __init__(self) -> None:
        super().__init__()
        self.targets = {kind: choices[0] for kind, choices in TARGETS.items()}
        self.add = push_button("Add files")
        self.formats = menu_button("", (), self.choose)
        self.formats.menu().aboutToShow.connect(self.fill_format_menu)
        self.size = menu_button("", PICTURE_SIZES, self.choose_size)
        self.size.setToolTip("Limits the longest side. Smaller pictures stay as they are.")
        self.quality = menu_button("", PICTURE_QUALITIES, self.choose_quality)
        self.picture_size = ORIGINAL_SIZE
        self.notice = QLabel()
        self.clear = push_button("Clear finished", "quiet")
        self.empty = QLabel(
            "Drop videos, music, pictures or subtitles here",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        layout = column(
            row(self.add, self.formats, self.size, self.quality, None),
            self.notice,
            self.list_area,
            row(QLabel("Saved next to the originals"), None, self.clear, self.primary),
            parent=self,
            margin=24,
        )
        layout.setStretchFactor(self.list_area, 1)

        self.add.clicked.connect(self.choose_files)
        self.clear.clicked.connect(self.clear_finished)
        self.view.action_requested.connect(self.perform)
        self.view.choice_requested.connect(self.show_target_menu)
        self.notice.hide()
        self.choose_size("Original size")
        self.choose_quality("High quality")
        self.refresh_controls()

    def choose_files(self) -> None:
        self.add_files(pick_files(self, "Files that can be converted", " ".join(SOURCES.values())))

    def add_files(self, files: list[Path]) -> None:
        jobs, skipped = [], []
        for file in files:
            kind = kind_of(file) if file.is_file() else None
            if kind:
                jobs.append(ConvertJob(file, kind, self.targets[kind]))
            else:
                skipped.append(file.name)
        self.jobs.extend(jobs)
        self.notice.setText(f"Can't convert {', '.join(skipped)}")
        self.notice.setVisible(bool(skipped))
        self.start_next()

    def waiting_kinds(self) -> list[Kind]:
        waiting = {job.kind for job in self.in_state(State.WAITING)}
        return [kind for kind in Kind if kind in waiting]

    def fill_format_menu(self) -> None:
        menu = self.formats.menu()
        menu.clear()
        kinds = self.waiting_kinds()
        for kind in kinds:
            choices = menu if len(kinds) == 1 else menu.addMenu(f"{kind} to {self.targets[kind]}")
            for target in TARGETS[kind]:
                choices.addAction(target, lambda k=kind, t=target: self.choose(k, t))

    def choose(self, kind: Kind, target: str) -> None:
        self.targets[kind] = target
        for job in self.in_state(State.WAITING):
            if job.kind is kind:
                job.target = target
                self.jobs.refresh(job)
        self.refresh_controls()

    def choose_size(self, name: str) -> None:
        self.picture_size = replace(self.picture_size, longest_side=PICTURE_SIZES[name])
        self.size.setText(name)

    def choose_quality(self, name: str) -> None:
        self.picture_size = replace(self.picture_size, quality=PICTURE_QUALITIES[name])
        self.quality.setText(name)

    def show_target_menu(self, job: ConvertJob, position: QPoint) -> None:
        def change(target: str) -> None:
            if job.state is State.WAITING:
                job.target = target
                self.jobs.refresh(job)
                self.refresh_controls()

        menu = QMenu(self)
        for target in TARGETS[job.kind]:
            menu.addAction(target, lambda chosen=target: change(chosen))
        menu.popup(position)

    def start(self, job: ConvertJob) -> None:
        job.picture_size = self.picture_size
        super().start(job)

    def work(self, job: ConvertJob, cancelled: Event) -> Path:
        return convert(
            job.source, job.target, self.report_to(cancelled), cancelled, job.picture_size
        )

    def complete(self, job: ConvertJob, result: Path) -> None:
        job.state, job.detail, job.result = State.DONE, "Converted", result

    def perform(self, job: ConvertJob, action: Action) -> None:
        match action:
            case Action.SHOW_FOLDER:
                open_path(job.result.parent)
            case Action.RETRY:
                job.state, job.detail = State.WAITING, job.waiting_detail()
                self.jobs.refresh(job)
                self.refresh_controls()
            case Action.REMOVE:
                self.remove(job)

    def clear_finished(self) -> None:
        for job in self.in_state(State.DONE):
            self.jobs.remove(job)
        self.refresh_controls()

    def refresh_controls(self) -> None:
        super().refresh_controls()
        kinds = self.waiting_kinds()
        self.formats.setVisible(bool(kinds))
        self.size.setVisible(Kind.PICTURE in kinds)
        pictures = [job for job in self.in_state(State.WAITING) if job.kind is Kind.PICTURE]
        self.quality.setVisible(any(job.target in TARGETS_WITH_QUALITY for job in pictures))
        if kinds:
            is_single = len(kinds) == 1
            self.formats.setText(
                f"{kinds[0]} to {self.targets[kinds[0]]}" if is_single else "Formats"
            )
        self.clear.setVisible(bool(self.in_state(State.DONE)))
        self.list_area.setCurrentWidget(self.view if self.jobs.items else self.empty)
