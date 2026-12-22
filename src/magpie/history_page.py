from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QFrame, QLabel, QLineEdit, QStackedLayout, QWidget

from magpie.cards import Action, Card, CardItem, CardView
from magpie.files import SavedFile, safe_name
from magpie.player import Player
from magpie.tags import NAME_TAGS, SUFFIXES, TagError, Tags, read_tags, tags_from_name, write_tags
from magpie.widgets import column, menu_button, open_path, plain_label, push_button, row


class HistoryItem(CardItem):
    def __init__(self, file: SavedFile, thumbnail: QPixmap | None, length: str) -> None:
        self.file = file
        self.thumbnail = thumbnail
        self.length = length
        self.new_name: str | None = None

    def card(self) -> Card:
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

    def __init__(self) -> None:
        super().__init__()
        self.view = CardView(multiselect=True)
        self.files = self.view.cards
        self.player = Player()
        self.panel = RenamePanel()
        self.renaming: list[HistoryItem] = []
        self.before_rename: list[tuple[HistoryItem, str, Tags | None]] = []

        self.hint = QLabel("Hold Ctrl or Shift to select several files.")
        self.problem = plain_label()
        self.problem.setWordWrap(True)
        self.problem.hide()
        self.undo = push_button("Undo rename", "highlighted")
        self.select_all = push_button("Select all", "quiet")
        self.rename = push_button("Rename")
        self.open_in = menu_button("Open in", (), self.request_open)
        self.open_in.menu().aboutToShow.connect(self.fill_open_menu)
        self.empty = QLabel(
            "Files you download in this session show up here",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.list_area = QStackedLayout()
        self.list_area.addWidget(self.empty)
        self.list_area.addWidget(self.view)
        layout = column(
            row(self.hint, self.undo, None, self.select_all, self.open_in, self.rename),
            self.problem,
            self.panel,
            self.list_area,
            self.player,
            parent=self,
            margin=24,
        )
        layout.setStretchFactor(self.list_area, 1)
        layout.setStretchFactor(self.player, 1)
        self.connect_signals()
        self.refresh_controls()

    def connect_signals(self) -> None:
        self.view.action_requested.connect(self.perform)
        self.view.selection_changed.connect(self.follow_selection)
        self.select_all.clicked.connect(self.view.selectAll)
        self.rename.clicked.connect(self.start_rename)
        self.undo.clicked.connect(self.undo_rename)
        self.panel.apply.clicked.connect(self.apply_rename)
        self.panel.cancel.clicked.connect(self.close_panel)
        for field in self.panel.fields:
            field.textChanged.connect(self.preview_names)
            field.returnPressed.connect(self.apply_rename)

    def add(self, file: SavedFile, thumbnail: QPixmap | None, length: str) -> None:
        self.files.insert(0, [HistoryItem(file, thumbnail, length)])
        self.refresh_controls()

    def perform(self, item: HistoryItem, action: Action) -> None:
        match action:
            case Action.PLAY:
                self.player.play(item.file.path)
            case Action.SHOW_FOLDER:
                open_path(item.file.path.parent)
            case Action.REMOVE:
                self.files.remove(item)
                self.refresh_controls()

    def fill_open_menu(self) -> None:
        files = [item.file.path for item in self.view.selected_items()]
        menu = self.open_in.menu()
        menu.clear()
        for screen, fits in (
            ("Songs", all(file.suffix.lower() in SUFFIXES for file in files)),
            ("Editor", len(files) == 1),
            ("Convert", True),
        ):
            if fits:
                menu.addAction(screen, lambda chosen=screen: self.request_open(chosen))

    def request_open(self, screen: str) -> None:
        self.open_requested.emit(screen, [item.file for item in self.view.selected_items()])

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
        self.before_rename = self.change_files(
            [
                (item, name, tags_from_name(name) if updates_tags else None)
                for item, name in zip(self.renaming, names, strict=True)
            ]
        )
        self.refresh_controls()

    def undo_rename(self) -> None:
        self.change_files(self.before_rename)
        self.before_rename = []
        self.refresh_controls()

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
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))

    def close_panel(self) -> None:
        for item in self.renaming:
            item.new_name = None
        self.renaming = []
        self.panel.hide()
        self.files.refresh_all()
        self.refresh_controls()

    def refresh_controls(self) -> None:
        count, selected = len(self.files.items), len(self.view.selected_items())
        is_renaming = self.panel.isVisible()
        self.list_area.setCurrentWidget(self.view if count else self.empty)
        self.hint.setText("Hold Ctrl or Shift to select several files.")
        self.hint.setVisible(
            count > 1 and selected < 2 and not is_renaming and not self.before_rename
        )
        self.select_all.setVisible(count > 1 and selected < count and not is_renaming)
        self.open_in.setVisible(selected > 0 and not is_renaming)
        self.rename.setVisible(selected > 0 and not is_renaming)
        self.rename.setText(f"Rename {selected}" if selected > 1 else "Rename")
        self.undo.setVisible(bool(self.before_rename) and not is_renaming)

    def rescale(self) -> None:
        self.view.scheduleDelayedItemsLayout()
        self.player.rescale()

    def shut_down(self) -> None:
        self.player.release()
