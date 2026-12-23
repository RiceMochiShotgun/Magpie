from collections.abc import Callable
from pathlib import Path
from threading import Event

from PySide6.QtCore import QBuffer, QIODevice, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QLabel,
    QLineEdit,
    QMenu,
    QStackedLayout,
    QWidget,
)

from magpie.cards import Action, Card, CardItem, CardView
from magpie.converter import Kind, kind_of
from magpie.destinations import fill_open_menu
from magpie.files import SavedFile, pack_files, safe_name
from magpie.history_file import Entry, read_history, write_history
from magpie.player import Player
from magpie.tags import NAME_TAGS, TagError, Tags, read_tags, tags_from_name, write_tags
from magpie.task import Task
from magpie.widgets import Notice, column, menu_button, open_path, plain_label, push_button, row
from magpie.work import Failed

EVERYTHING, SONGS, VIDEOS, MISSING = "All files", "Songs", "Videos", "Missing files"
HISTORY_FILES = "Magpie history (*.json)"


class HistoryItem(CardItem):
    def __init__(self, file: SavedFile, thumbnail: QPixmap | None, length: str) -> None:
        self.file = file
        self.thumbnail = thumbnail
        self.length = length
        self.saved_thumbnail: bytes | None = None
        self.new_name: str | None = None
        # The artist and title inside the file, once a search needed them.
        self.tagged_name: str | None = None

    def is_kind(self, kind: str) -> bool:
        if kind == MISSING:
            return not self.file.path.exists()
        wanted = {SONGS: Kind.MUSIC, VIDEOS: Kind.VIDEO}
        return kind == EVERYTHING or kind_of(self.file.path) is wanted[kind]

    def matches(self, words: list[str]) -> bool:
        text = f"{self.file.name} {self.tagged_name or ''}".lower()
        return all(word in text for word in words)

    def entry(self) -> Entry:
        if self.saved_thumbnail is None:
            self.saved_thumbnail = as_jpeg(self.thumbnail)
        return Entry(self.file.path, self.length, self.saved_thumbnail)

    def card(self) -> Card:
        if not self.file.path.exists():
            return Card(
                title=self.file.name,
                detail="Missing: this file was moved or deleted",
                has_failed=True,
                actions=(Action.REMOVE,),
                thumbnail=self.thumbnail,
            )
        notes = [self.length, "with lyrics" if self.file.lyrics.exists() else ""]
        changes = self.new_name not in (None, self.file.name)
        return Card(
            title=self.new_name if changes else self.file.name,
            is_new_title=changes,
            detail="  ·  ".join(filter(None, notes)),
            badge=self.file.path.suffix.removeprefix(".").upper(),
            actions=(Action.PLAY, Action.SHOW_FOLDER, Action.REMOVE),
            thumbnail=self.thumbnail,
        )


def as_jpeg(picture: QPixmap | None) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if picture:
        picture.save(buffer, "JPG", 85)
    return buffer.data().data()


def read_names(
    items: list[HistoryItem], report: Callable[[object], None], cancelled: Event
) -> None:
    for item in items:
        if cancelled.is_set():
            return
        try:
            found = read_tags(item.file.path, NAME_TAGS)
        except (OSError, TagError):
            found = {}
        item.tagged_name = " ".join(value for values in found.values() for value in values)


class RenamePanel(QFrame):
    """Edits one name directly, or changes many names by the same rule."""

    def __init__(self) -> None:
        super().__init__(objectName="panel")
        self.title = plain_label(name="title")
        self.name = QLineEdit(placeholderText="Name")
        self.start = QLineEdit(placeholderText="Add to the start, like Artist - ")
        self.end = QLineEdit(placeholderText="Add to the end")
        self.find = QLineEdit(placeholderText="Find")
        self.replacement = QLineEdit(placeholderText="Replace with")
        self.fields = (self.name, self.start, self.end, self.find, self.replacement)
        self.update_tags = QCheckBox("Also update the artist and title tags", checked=True)
        self.update_tags.setToolTip("Virtual DJ and music players read these instead of the name.")
        self.apply = push_button("Rename", "primary")
        self.cancel = push_button("Cancel", "quiet")
        column(
            self.title,
            row(self.name),
            row(self.start, self.end),
            row(self.find, self.replacement),
            row(self.update_tags, None, self.cancel, self.apply),
            parent=self,
            gap=8,
            margin=14,
        )
        self.is_single = True
        self.hide()

    def open_for(self, names: list[str]) -> None:
        self.is_single = is_single = len(names) == 1
        for field in self.fields:
            field.clear()
            field.setVisible((field is self.name) == is_single)
        self.title.setText("Rename" if is_single else f"Rename {len(names)} files")
        self.name.setText(names[0])
        self.name.selectAll()
        self.show()
        (self.name if is_single else self.start).setFocus()

    def new_name(self, name: str) -> str:
        if self.is_single:
            return safe_name(self.name.text()) or name
        if self.find.text():
            name = name.replace(self.find.text(), self.replacement.text())
        return safe_name(f"{self.start.text()}{name}{self.end.text()}") or name


class HistoryPage(QWidget):
    about_to_change = Signal(list)
    open_requested = Signal(str, list)

    def __init__(self, saved_history: Path) -> None:
        super().__init__()
        self.saved_history = saved_history
        self.packing, self.reading = Task(), Task()
        self.cleared: list[HistoryItem] = []
        self.view = CardView(multiselect=True)
        self.files = self.view.cards
        self.player = Player()
        self.panel = RenamePanel()
        self.renaming: list[HistoryItem] = []
        self.before_rename: list[tuple[HistoryItem, str, Tags | None]] = []

        self.search = QLineEdit(placeholderText="Search", clearButtonEnabled=True)
        self.search.setAcceptDrops(False)
        self.kind = menu_button("", (EVERYTHING, SONGS, VIDEOS, MISSING), self.choose_kind)
        self.kind.setProperty("look", "quiet")
        self.kind.setText(EVERYTHING)
        self.notice = Notice()
        self.undo = push_button("", "highlighted")
        self.select_all = push_button("Select all", "quiet")
        self.rename = push_button("Rename")
        self.pack = push_button("Pack", hint="Puts the files into one ZIP")
        self.more = menu_button("History")
        self.more.menu().addAction("Save a copy", self.choose_save)
        self.more.menu().addAction("Load", self.choose_load)
        self.more.menu().addAction("Clear", self.clear)
        self.open_in = menu_button("Open in")
        self.open_in.menu().aboutToShow.connect(self.fill_open_menu)
        self.empty = QLabel(
            "Files you download show up here",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        top = row(
            self.search,
            self.kind,
            self.undo,
            self.select_all,
            self.more,
            self.open_in,
            self.pack,
            self.rename,
        )
        top.setStretchFactor(self.search, 1)
        layout = column(
            top,
            self.notice,
            self.panel,
            self.list_area,
            self.player,
            parent=self,
            margin=24,
        )
        layout.setStretchFactor(self.list_area, 1)
        layout.setStretchFactor(self.player, 1)
        self.connect_signals()
        self.show_problem("")
        self.reopen()

    def connect_signals(self) -> None:
        self.view.action_requested.connect(self.perform)
        self.view.selection_changed.connect(self.follow_selection)
        self.view.menu_opened.connect(self.fill_row_menu)
        self.search.textChanged.connect(self.look_for)
        self.reading.finished.connect(lambda _: self.refresh_controls())
        self.select_all.clicked.connect(self.view.selectAll)
        self.rename.clicked.connect(self.start_rename)
        self.undo.clicked.connect(self.undo_last)
        self.pack.clicked.connect(self.choose_pack)
        self.packing.reported.connect(lambda progress: self.notice.say(progress.describe()))
        self.packing.finished.connect(self.report_packed)
        self.packing.failed.connect(self.report_pack_problem)
        self.panel.apply.clicked.connect(self.apply_rename)
        self.panel.cancel.clicked.connect(self.close_panel)
        for field in self.panel.fields:
            field.textChanged.connect(self.preview_names)
            field.returnPressed.connect(self.apply_rename)

    def add(self, file: SavedFile, thumbnail: QPixmap | None, length: str) -> None:
        self.files.insert(0, [HistoryItem(file, thumbnail, length)])
        self.remember()

    def perform(self, item: HistoryItem, action: Action) -> None:
        match action:
            case Action.PLAY:
                self.player.play(item.file.path)
            case Action.SHOW_FOLDER:
                open_path(item.file.path.parent)
            case Action.REMOVE:
                self.files.remove(item)
                self.remember()

    def look_for(self) -> None:
        unread = [item for item in self.files.items if item.tagged_name is None]
        if unread and not self.reading.is_running:
            self.reading.start(read_names, unread)
        self.refresh_controls()

    def choose_kind(self, kind: str) -> None:
        self.kind.setText(kind)
        self.refresh_controls()

    def fill_open_menu(self) -> None:
        files = [file.path for file in self.selected_files()]
        fill_open_menu(self.open_in.menu(), files, self.request_open)

    def fill_row_menu(self, _: HistoryItem, menu: QMenu) -> None:
        open_in = QMenu("Open in", menu)
        files = [file.path for file in self.selected_files()]
        fill_open_menu(open_in, files, self.request_open)
        if open_in.actions():
            menu.addMenu(open_in)

    def request_open(self, screen: str) -> None:
        self.open_requested.emit(screen, self.selected_files())

    def selected_files(self) -> list[SavedFile]:
        files = [item.file for item in self.view.selected_items()]
        return [file for file in files if file.path.exists()]

    # Saving the list

    def remember(self) -> None:
        """Keeps the list for the next start, even after a crash."""
        try:
            write_history(self.saved_history, [item.entry() for item in self.files.items])
        except OSError as error:
            self.show_problem(f"This list couldn't be saved: {error}")
        self.refresh_controls()

    def reopen(self) -> None:
        if self.saved_history.exists():
            try:
                self.add_entries(read_history(self.saved_history))
            except Failed:
                self.saved_history.replace(self.saved_history.with_suffix(".damaged"))
        self.refresh_controls()

    def add_entries(self, entries: list[Entry]) -> int:
        known = {item.file.path for item in self.files.items}
        items = []
        for entry in entries:
            if entry.path not in known:
                picture = QPixmap()
                picture.loadFromData(entry.thumbnail)
                thumbnail = None if picture.isNull() else picture
                items.append(HistoryItem(SavedFile(entry.path), thumbnail, entry.length))
        self.files.extend(items)
        return len(items)

    def choose_save(self) -> None:
        suggested = str(Path.home() / "Magpie history.json")
        chosen, _ = QFileDialog.getSaveFileName(self, "Save history", suggested, HISTORY_FILES)
        if chosen:
            file = Path(chosen).with_suffix(".json")
            write_history(file, [item.entry() for item in self.files.items])
            self.notice.say(f"Saved {file.name}", file.parent)
            self.notice.show()

    def choose_load(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(self, "Load history", "", HISTORY_FILES)
        if chosen:
            self.load(Path(chosen))

    def load(self, file: Path) -> None:
        try:
            count = self.add_entries(read_history(file))
        except Failed as error:
            self.show_problem(str(error))
            return
        self.show_problem(f"Added {count} files from {file.name}")
        self.remember()

    def clear(self) -> None:
        self.close_panel()
        self.before_rename = []
        self.cleared = list(self.files.items)
        for item in self.cleared:
            self.files.remove(item)
        self.show_problem("Cleared this list. The files themselves are still there.")
        self.remember()

    # Packing

    def choose_pack(self) -> None:
        files = [item.file.path for item in self.view.selected_items() or self.view.shown_items()]
        present = [file for file in files if file.exists()]
        if not present:
            self.show_problem("These files were moved or deleted.")
            return
        suggested = str(present[0].with_name("Magpie files.zip"))
        chosen, _ = QFileDialog.getSaveFileName(self, "Pack files", suggested, "ZIP (*.zip)")
        if chosen:
            self.show_problem("Packing")
            self.packing.start(pack_files, present, Path(chosen).with_suffix(".zip"))
            self.refresh_controls()

    def report_packed(self, result: Path) -> None:
        self.notice.say(f"Saved {result.name}", result.parent)
        self.notice.show()
        self.refresh_controls()

    def report_pack_problem(self, problem: str) -> None:
        self.show_problem(problem)
        self.refresh_controls()

    # Renaming

    def start_rename(self) -> None:
        self.renaming = self.view.selected_items()
        self.panel.open_for([item.file.name for item in self.renaming])
        self.refresh_controls()

    def follow_selection(self) -> None:
        if self.panel.isVisible():
            self.close_panel()
        self.refresh_controls()

    def preview_names(self) -> None:
        for item in self.renaming:
            item.new_name = self.panel.new_name(item.file.name)
        # Only a name that reads "Artist - Title" can fill in the tags.
        names = [item.new_name for item in self.renaming if item.new_name]
        self.panel.update_tags.setVisible(any(map(tags_from_name, names)))
        self.files.refresh_all()

    def apply_rename(self) -> None:
        names = [self.panel.new_name(item.file.name) for item in self.renaming]
        updates_tags = self.panel.update_tags.isChecked()
        self.cleared = []
        self.before_rename = self.change_files(
            [
                (item, name, tags_from_name(name) if updates_tags else None)
                for item, name in zip(self.renaming, names, strict=True)
            ]
        )
        self.remember()

    def undo_last(self) -> None:
        if self.cleared:
            self.files.extend(self.cleared)
            self.cleared = []
            self.show_problem("")
        else:
            self.change_files(self.before_rename)
            self.before_rename = []
        self.remember()

    def change_files(
        self, changes: list[tuple[HistoryItem, str, Tags | None]]
    ) -> list[tuple[HistoryItem, str, Tags | None]]:
        """Renames and tags files, and returns the changes that would undo it."""
        self.about_to_change.emit([item.file.path for item, _, _ in changes])
        before, problem = [], ""
        for item, name, tags in changes:
            old_name, old_tags = item.file.name, None
            try:
                item.file.rename(name)
                item.tagged_name = None
                if tags is not None:
                    old_tags = read_tags(item.file.path, NAME_TAGS)
                    write_tags(item.file.path, tags)
            except (OSError, TagError) as error:
                problem = f"{old_name} couldn't be fully changed: {error}"
            before.append((item, old_name, old_tags))
        self.close_panel()
        self.show_problem(problem)
        return before

    def show_problem(self, problem: str) -> None:
        self.notice.say(problem)
        self.notice.setVisible(bool(problem))

    def close_panel(self) -> None:
        for item in self.renaming:
            item.new_name = None
        self.renaming = []
        self.panel.hide()
        self.files.refresh_all()
        self.refresh_controls()

    def refresh_controls(self) -> None:
        words, kind = self.search.text().lower().split(), self.kind.text()
        self.view.show_only(lambda item: item.is_kind(kind) and item.matches(words))
        has_files = bool(self.files.items)
        count, selected = len(self.view.shown_items()), len(self.view.selected_items())
        is_renaming = self.panel.isVisible()
        self.empty.setText("Nothing found" if has_files else "Files you download show up here")
        self.list_area.setCurrentWidget(self.view if count else self.empty)
        can_undo = bool(self.before_rename or self.cleared)
        for widget in (self.search, self.kind):
            widget.setVisible(has_files and not is_renaming)
        self.select_all.setVisible(count > 1 and selected < count and not is_renaming)
        self.open_in.setVisible(selected > 0 and not is_renaming)
        self.rename.setVisible(selected > 0 and not is_renaming)
        self.rename.setText(f"Rename {selected}" if selected > 1 else "Rename")
        self.undo.setVisible(can_undo and not is_renaming)
        self.undo.setText("Undo clear" if self.cleared else "Undo rename")
        self.pack.setVisible(count > 0 and not is_renaming)
        self.pack.setText(f"Pack {selected}" if selected else "Pack all")
        self.pack.setEnabled(not self.packing.is_running)
        self.more.setVisible(not selected and not is_renaming)

    def rescale(self) -> None:
        self.view.scheduleDelayedItemsLayout()
        self.player.rescale()

    def shut_down(self) -> None:
        self.player.release()
        for task in (self.packing, self.reading):
            task.shut_down()
