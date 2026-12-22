from collections.abc import Callable
from pathlib import Path
from threading import Event
from time import monotonic

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import QImage, QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QSizePolicy, QStackedLayout, QWidget

from magpie import video_tags
from magpie.cards import Action, Card, CardItem, CardView, fit_thumbnail
from magpie.converter import SOURCES, Kind, kind_of
from magpie.files import SavedFile
from magpie.lyrics import find_lyrics
from magpie.pictures import as_cover
from magpie.player import Player
from magpie.tags import (
    SUFFIXES,
    TagError,
    Tags,
    bpm_text,
    read_bpm,
    read_cover,
    read_seconds,
    read_tags,
    split_artist,
    whole_bpm,
    write_cover,
    write_tags,
)
from magpie.task import Task
from magpie.tempo import TapTempo, find_tempo
from magpie.video_tags import KNOWN_SUFFIXES
from magpie.widgets import (
    FileDrop,
    Notice,
    column,
    open_path,
    pick_files,
    plain_label,
    push_button,
    row,
)
from magpie.work import Failed

SONG_LABELS = {
    "artist": "Artist",
    "title": "Title",
    "album": "Album",
    "date": "Year",
    "genre": "Genre",
    "bpm": "BPM",
}
VIDEO_LABELS = {
    "artist": "Creator",
    "title": "Title",
    "date": "Year",
    "genre": "Genre",
    "description": "Description",
}
LABELS = SONG_LABELS | VIDEO_LABELS


class TaggedFile(CardItem):
    """A song or video with the changes that aren't saved yet."""

    def __init__(self, file: SavedFile) -> None:
        self.file = file
        self.tags: Tags = {name: [] for name in LABELS}
        self.seconds = 0.0
        self.thumbnail: QPixmap | None = None
        self.new_thumbnail: QPixmap | None = None
        self.note = ""
        self.has_problem = False
        self.discard()

    def discard(self) -> None:
        self.new_tags: Tags = {}
        self.new_cover: bytes | None = None
        self.new_lyrics: str | None = None
        self.new_thumbnail = None

    @property
    def is_video(self) -> bool:
        return kind_of(self.file.path) is Kind.VIDEO

    @property
    def can_have_cover(self) -> bool:
        return self.file.path.suffix.lower() in SUFFIXES

    @property
    def labels(self) -> dict[str, str]:
        return VIDEO_LABELS if self.is_video else SONG_LABELS

    @property
    def is_changed(self) -> bool:
        return bool(self.new_tags or self.new_cover or self.new_lyrics)

    @property
    def current_tags(self) -> Tags:
        return self.tags | self.new_tags

    def text(self, name: str) -> str:
        return ", ".join(self.current_tags[name])

    def change(self, name: str, text: str) -> None:
        self.new_tags.pop(name, None)
        self.note = ""
        if text.strip() != self.text(name):
            self.new_tags[name] = [text.strip()] if text.strip() else []

    def tell(self, note: str, is_problem: bool = False) -> None:
        self.note, self.has_problem = note, is_problem

    def artist_and_title(self) -> tuple[str, str]:
        from_name = split_artist(self.file.name) or ("", self.file.name)
        return self.text("artist") or from_name[0], self.text("title") or from_name[1]

    def save(self) -> None:
        if self.new_tags:
            write = write_tags if self.can_have_cover else video_tags.write_video_tags
            write(self.file.path, self.new_tags)
        if self.new_cover:
            write_cover(self.file.path, self.new_cover)
        if self.new_lyrics:
            self.file.lyrics.write_text(self.new_lyrics, encoding="utf-8")

    def card(self) -> Card:
        bpm = read_bpm(self.current_tags)
        return Card(
            title=" - ".join(filter(None, self.artist_and_title())),
            detail=self.note or self.describe_changes() or self.describe_tags(),
            is_new_detail=self.is_changed and not self.note,
            has_failed=self.has_problem and bool(self.note),
            badge=f"{bpm_text(bpm)} BPM" if bpm else "",
            actions=(Action.PLAY, Action.SHOW_FOLDER, Action.REMOVE, Action.EDIT),
            thumbnail=self.new_thumbnail or self.thumbnail,
        )

    def describe_changes(self) -> str:
        names = [self.labels[name] for name in self.labels if name in self.new_tags]
        names += ["Cover"] * bool(self.new_cover) + ["Lyrics"] * bool(self.new_lyrics)
        return f"Not saved yet: {', '.join(names)}" if names else ""

    def describe_tags(self) -> str:
        details = [self.text(name) for name in ("album", "date", "genre")]
        details.append("with lyrics" if self.file.lyrics.exists() else "")
        return "  ·  ".join(filter(None, details)) or "No details yet"


class TagPanel(QFrame):
    """Edits the tags of one file, or the same tag of many files at once."""

    edited = Signal()

    def __init__(self) -> None:
        super().__init__(objectName="panel")
        self.items: list[TaggedFile] = []
        self.taps = TapTempo()
        self.title = plain_label(name="title")
        self.done = push_button("", "quiet", "remove", "Close")
        self.fields = {name: QLineEdit() for name in LABELS}
        number = QRegularExpression(r"\d{1,3}(\.\d?)?")
        self.fields["bpm"].setValidator(QRegularExpressionValidator(number))
        self.half = push_button("Half")
        self.double = push_button("Double")
        self.tap = push_button("Tap", hint="Tap along with the beat")
        self.cover = push_button("Choose cover")
        self.names = {name: QLabel() for name in LABELS}
        labelled = {name: QWidget() for name in LABELS}
        for name, field in self.fields.items():
            column(self.names[name], field, parent=labelled[name], gap=4)
        self.labelled = labelled
        numbers = row(self.half, self.double, self.tap, None, self.cover)
        column(
            row(self.title, None, self.done),
            row_of(labelled["artist"], labelled["title"]),
            row_of(labelled["album"], labelled["date"], labelled["genre"]),
            row_of(labelled["bpm"], labelled["description"], column(None, numbers)),
            parent=self,
            gap=8,
            margin=14,
        )
        for name, field in self.fields.items():
            field.textEdited.connect(lambda text, name=name: self.change(name, text))
        self.half.clicked.connect(lambda: self.multiply_bpm(0.5))
        self.double.clicked.connect(lambda: self.multiply_bpm(2))
        self.tap.pressed.connect(self.tap_bpm)
        self.done.clicked.connect(self.hide)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.hide()

    def show_items(self, items: list[TaggedFile]) -> None:
        self.items = items
        self.title.setText(items[0].file.name if len(items) == 1 else f"{len(items)} files")
        # Songs and videos chosen together only show what both have.
        shared = [item.labels for item in items]
        for name, label in self.names.items():
            label.setText(shared[0].get(name, ""))
            self.labelled[name].setVisible(all(name in labels for labels in shared))
        for button in (self.half, self.double, self.tap):
            button.setVisible(not any(item.is_video for item in items))
        self.cover.setVisible(all(item.can_have_cover for item in items))
        self.refresh()

    def refresh(self) -> None:
        for name, field in self.fields.items():
            texts = {item.text(name) for item in self.items}
            is_same = len(texts) == 1
            if not field.hasFocus() or is_same:
                shown = texts.pop() if is_same else ""
                if shown != field.text():
                    field.setText(shown)
            field.setPlaceholderText("" if is_same else "Different for each")
        has_bpm = any(read_bpm(item.current_tags) for item in self.items)
        self.half.setEnabled(has_bpm)
        self.double.setEnabled(has_bpm)

    def change(self, name: str, text: str) -> None:
        for item in self.items:
            item.change(name, text)
        self.refresh()
        self.edited.emit()

    def multiply_bpm(self, factor: float) -> None:
        for item in self.items:
            if bpm := read_bpm(item.current_tags):
                item.change("bpm", bpm_text(bpm * factor))
        self.refresh()
        self.edited.emit()

    def tap_bpm(self) -> None:
        if bpm := self.taps.tap(monotonic()):
            self.change("bpm", str(bpm))


def row_of(*columns: object) -> object:
    arranged = row(*columns)
    for position in range(len(columns)):
        arranged.setStretch(position, 1)
    return arranged


class InformationPage(FileDrop, QWidget):
    about_to_change = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.view = CardView(multiselect=True)
        self.files = self.view.cards
        self.player = Player(shows_video=False)
        self.panel = TagPanel()
        self.loading, self.finding, self.saving = Task(), Task(), Task()
        self.to_load: list[TaggedFile] = []

        self.add = push_button("Add files")
        self.find_bpm = push_button("Find BPM")
        self.find_lyrics = push_button("Find lyrics")
        self.edit = push_button("Edit")
        self.stop = push_button("Stop")
        self.hint = QLabel()
        self.notice = Notice()
        self.discard = push_button("Discard", "quiet")
        self.save = push_button("Save", "primary")
        self.empty = QLabel(
            "Drop songs or videos here to edit their information",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        bottom = row(self.notice, self.discard, self.save)
        bottom.setStretchFactor(self.notice, 1)
        layout = column(
            row(self.add, self.find_bpm, self.find_lyrics, self.edit, self.stop, None, self.hint),
            self.panel,
            self.list_area,
            self.player,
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
        self.find_bpm.clicked.connect(lambda: self.find(look_for_bpm))
        self.find_lyrics.clicked.connect(lambda: self.find(look_for_lyrics))
        self.edit.clicked.connect(self.edit_tags)
        self.stop.clicked.connect(self.stop_finding)
        self.discard.clicked.connect(self.discard_changes)
        self.save.clicked.connect(self.save_changes)
        self.panel.cover.clicked.connect(self.choose_cover)
        self.panel.edited.connect(self.refresh_items)
        self.view.action_requested.connect(self.perform)
        self.view.selection_changed.connect(self.follow_selection)
        self.loading.reported.connect(self.receive_details)
        self.loading.finished.connect(self.load_next)
        self.finding.reported.connect(self.receive_found)
        self.finding.finished.connect(self.refresh_items)
        self.saving.reported.connect(self.receive_saved)
        self.saving.finished.connect(self.report_saved)

    # Adding

    def choose_files(self) -> None:
        extensions = " ".join(suffix[1:] for suffix in KNOWN_SUFFIXES)
        self.add_files(pick_files(self, "Songs and videos", extensions))

    def add_files(self, files: list[Path]) -> None:
        self.add_items([SavedFile(file) for file in files])

    def add_items(self, files: list[SavedFile]) -> None:
        known = {item.file.path for item in self.files.items}
        added, skipped = [], []
        for file in files:
            if file.path.suffix.lower() not in KNOWN_SUFFIXES or not file.path.is_file():
                skipped.append(file.path.name)
            elif file.path not in known:
                added.append(TaggedFile(file))
        self.files.extend(added)
        self.to_load += added
        self.notice.say(f"Can't add {', '.join(skipped)}" if skipped else "")
        if not self.loading.is_running:
            self.load_next()

    def load_next(self) -> None:
        if self.to_load:
            items, self.to_load = self.to_load, []
            self.loading.start(load_items, items, self.devicePixelRatioF())
        self.refresh_controls()

    def receive_details(self, details: tuple) -> None:
        item, *found = details
        if len(found) == 1:
            item.tell(found[0], is_problem=True)
        else:
            item.tags, item.seconds, picture = found
            item.thumbnail = None if picture.isNull() else QPixmap.fromImage(picture)
        self.files.refresh(item)

    def perform(self, item: TaggedFile, action: Action) -> None:
        match action:
            case Action.PLAY:
                self.player.shows_video = item.is_video
                self.player.play(item.file.path)
            case Action.SHOW_FOLDER:
                open_path(item.file.path.parent)
            case Action.EDIT:
                self.view.setCurrentIndex(self.files.index(self.files.items.index(item)))
                self.edit_tags()
            case Action.REMOVE:
                self.files.remove(item)
                self.follow_selection()

    # Finding

    def targets(self) -> list[TaggedFile]:
        """The songs to look things up for, because videos have no BPM or lyrics."""
        chosen = self.view.selected_items() or self.files.items
        return [item for item in chosen if not item.is_video]

    def find(self, look: Callable[[TaggedFile], object]) -> None:
        items = self.targets()
        for item in items:
            item.tell("Waiting")
        self.finding.start(look_through, items, look)
        self.refresh_items()

    def receive_found(self, found: tuple[TaggedFile, object]) -> None:
        item, result = found
        match result:
            case Failed():
                item.tell(str(result), is_problem=True)
            case float() if bpm_text(result) == item.text("bpm"):
                item.tell("The BPM was already right")
            case float():
                item.change("bpm", bpm_text(result))
            case str():
                item.tell("")
                item.new_lyrics = result
            case _:
                item.tell("Looking")
        self.refresh_items()

    def stop_finding(self) -> None:
        self.finding.cancel()
        for item in self.files.items:
            if item.note in ("Waiting", "Looking"):
                item.tell("")
        self.refresh_items()

    # Editing

    def edit_tags(self) -> None:
        if not self.view.selected_items():
            self.view.selectAll()
        self.panel.show_items(self.view.selected_items())
        self.panel.show()
        self.panel.fields["artist"].setFocus()
        self.refresh_controls()

    def follow_selection(self) -> None:
        if selected := self.view.selected_items():
            self.panel.show_items(selected)
        else:
            self.panel.hide()
        self.refresh_controls()

    def choose_cover(self) -> None:
        if files := pick_files(self, "Pictures", SOURCES[Kind.PICTURE]):
            self.use_cover(files[0])

    def use_cover(self, file: Path) -> None:
        try:
            cover = as_cover(file)
        except Failed as error:
            self.notice.say(str(error))
            return
        thumbnail = QPixmap.fromImage(fit_thumbnail(cover, self.devicePixelRatioF()))
        for item in self.panel.items:
            item.new_cover, item.new_thumbnail = cover, thumbnail
            item.tell("")
        self.refresh_items()

    # Saving

    def changed_items(self) -> list[TaggedFile]:
        return [item for item in self.files.items if item.is_changed]

    def discard_changes(self) -> None:
        for item in self.changed_items():
            item.discard()
            item.tell("")
        self.refresh_items()

    def save_changes(self) -> None:
        items = self.changed_items()
        self.about_to_change.emit([item.file.path for item in items])
        self.saving.start(save_items, items)
        self.refresh_controls()

    def receive_saved(self, saved: tuple[TaggedFile, str]) -> None:
        item, problem = saved
        if problem:
            item.tell(problem, is_problem=True)
        else:
            item.tags = item.current_tags
            item.thumbnail = item.new_thumbnail or item.thumbnail
            item.discard()
            item.tell("")
        self.refresh_items()

    def report_saved(self, count: int) -> None:
        self.notice.say(f"Saved {count} {'file' if count == 1 else 'files'}" if count else "")
        self.refresh_items()

    # Showing

    def refresh_items(self) -> None:
        self.files.refresh_all()
        if self.panel.items:
            self.panel.refresh()
        self.refresh_controls()

    def refresh_controls(self) -> None:
        count, selected = len(self.files.items), len(self.view.selected_items())
        changed = len(self.changed_items())
        is_finding, is_saving = self.finding.is_running, self.saving.is_running
        is_busy = is_finding or is_saving or self.loading.is_running
        self.list_area.setCurrentWidget(self.view if count else self.empty)
        self.edit.setVisible(count > 0 and not is_finding)
        for button in (self.find_bpm, self.find_lyrics):
            button.setVisible(bool(self.targets()) and not is_finding)
        for button in (self.find_bpm, self.find_lyrics, self.edit):
            button.setEnabled(not is_busy)
        self.panel.setEnabled(not is_saving)
        self.stop.setVisible(is_finding)
        self.hint.setText(f"{selected} selected" if selected else f"For all {count} files")
        self.hint.setVisible(count > 1)
        self.discard.setVisible(changed > 0 and not is_busy)
        self.save.setVisible(count > 0)
        self.save.setEnabled(changed > 0 and not is_busy)
        self.save.setText(f"Save {changed} files" if changed > 1 else "Save")

    def rescale(self) -> None:
        self.view.scheduleDelayedItemsLayout()
        self.player.rescale()

    def shut_down(self) -> None:
        self.player.release()
        for task in (self.loading, self.finding, self.saving):
            task.shut_down()


# These run on worker threads.


def load_items(
    items: list[TaggedFile], pixel_ratio: float, report: Callable[[object], None], cancelled: Event
) -> None:
    for item in items:
        if cancelled.is_set():
            return
        file = item.file.path
        try:
            if not item.can_have_cover:
                report((item, video_tags.read_video_tags(file, tuple(LABELS)), 0.0, QImage()))
                continue
            picture = fit_thumbnail(read_cover(file), pixel_ratio)
            report((item, read_tags(file, tuple(LABELS)), read_seconds(file), picture))
        except (OSError, TagError) as error:
            report((item, f"This file can't be read: {error}"))


def look_through(
    items: list[TaggedFile],
    look: Callable[[TaggedFile], object],
    report: Callable[[object], None],
    cancelled: Event,
) -> None:
    for item in items:
        if cancelled.is_set():
            return
        report((item, None))
        try:
            report((item, look(item)))
        except Failed as error:
            report((item, error))


def look_for_bpm(item: TaggedFile) -> float:
    return whole_bpm(find_tempo(item.file.path))


def look_for_lyrics(item: TaggedFile) -> str:
    if item.file.lyrics.exists():
        raise Failed("This song already has lyrics.")
    return find_lyrics(*item.artist_and_title(), item.seconds)


def save_items(items: list[TaggedFile], report: Callable[[object], None], cancelled: Event) -> int:
    saved = 0
    for item in items:
        if cancelled.is_set():
            break
        try:
            item.save()
            saved += 1
            report((item, ""))
        except (OSError, TagError, Failed) as error:
            report((item, f"Couldn't be saved: {error}"))
    return saved
