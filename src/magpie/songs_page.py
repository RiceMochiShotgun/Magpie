from collections.abc import Callable
from pathlib import Path
from threading import Event
from time import monotonic

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import QImage, QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QSizePolicy, QStackedLayout, QWidget

from magpie.cards import Action, Card, CardItem, CardView, fit_thumbnail
from magpie.converter import SOURCES, Kind
from magpie.files import SavedFile
from magpie.lyrics import find_lyrics
from magpie.pictures import as_cover
from magpie.player import Player
from magpie.tags import (
    EDITABLE_TAGS,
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

LABELS = {
    "artist": "Artist",
    "title": "Title",
    "album": "Album",
    "date": "Year",
    "genre": "Genre",
    "bpm": "BPM",
}


class Song(CardItem):
    """A song with the changes that aren't saved yet."""

    def __init__(self, file: SavedFile) -> None:
        self.file = file
        self.tags: Tags = {name: [] for name in EDITABLE_TAGS}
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
            write_tags(self.file.path, self.new_tags)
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
            actions=(Action.PLAY, Action.SHOW_FOLDER, Action.REMOVE),
            thumbnail=self.new_thumbnail or self.thumbnail,
        )

    def describe_changes(self) -> str:
        names = [LABELS[name] for name in LABELS if name in self.new_tags]
        names += ["Cover"] * bool(self.new_cover) + ["Lyrics"] * bool(self.new_lyrics)
        return f"Not saved yet: {', '.join(names)}" if names else ""

    def describe_tags(self) -> str:
        details = [self.text(name) for name in ("album", "date", "genre")]
        details.append("with lyrics" if self.file.lyrics.exists() else "")
        return "  ·  ".join(filter(None, details)) or "No album, year or genre"


class TagPanel(QFrame):
    """Edits the tags of one song, or the same tag of many songs at once."""

    edited = Signal()

    def __init__(self) -> None:
        super().__init__(objectName="panel")
        self.songs: list[Song] = []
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
        labelled = {
            name: column(QLabel(LABELS[name]), field, gap=4) for name, field in self.fields.items()
        }
        numbers = row(self.half, self.double, self.tap, None, self.cover)
        column(
            row(self.title, None, self.done),
            row_of(labelled["artist"], labelled["title"]),
            row_of(labelled["album"], labelled["date"], labelled["genre"]),
            row_of(labelled["bpm"], column(None, numbers)),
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

    def show_songs(self, songs: list[Song]) -> None:
        self.songs = songs
        self.title.setText(songs[0].file.name if len(songs) == 1 else f"{len(songs)} songs")
        self.refresh()

    def refresh(self) -> None:
        for name, field in self.fields.items():
            texts = {song.text(name) for song in self.songs}
            is_same = len(texts) == 1
            if not field.hasFocus() or is_same:
                shown = texts.pop() if is_same else ""
                if shown != field.text():
                    field.setText(shown)
            field.setPlaceholderText("" if is_same else "Different for each")
        has_bpm = any(read_bpm(song.current_tags) for song in self.songs)
        self.half.setEnabled(has_bpm)
        self.double.setEnabled(has_bpm)

    def change(self, name: str, text: str) -> None:
        for song in self.songs:
            song.change(name, text)
        self.refresh()
        self.edited.emit()

    def multiply_bpm(self, factor: float) -> None:
        for song in self.songs:
            if bpm := read_bpm(song.current_tags):
                song.change("bpm", bpm_text(bpm * factor))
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


class SongsPage(FileDrop, QWidget):
    about_to_change = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.view = CardView(multiselect=True)
        self.songs = self.view.cards
        self.player = Player(shows_video=False)
        self.panel = TagPanel()
        self.loading, self.finding, self.saving = Task(), Task(), Task()
        self.to_load: list[Song] = []

        self.add = push_button("Add songs")
        self.find_bpm = push_button("Find BPM")
        self.find_lyrics = push_button("Find lyrics")
        self.edit = push_button("Edit tags")
        self.stop = push_button("Stop")
        self.hint = QLabel()
        self.notice = Notice()
        self.discard = push_button("Discard", "quiet")
        self.save = push_button("Save", "primary")
        self.empty = QLabel(
            "Drop songs here to find their BPM and lyrics or edit their tags",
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
        self.panel.edited.connect(self.refresh_songs)
        self.view.action_requested.connect(self.perform)
        self.view.selection_changed.connect(self.follow_selection)
        self.loading.reported.connect(self.receive_details)
        self.loading.finished.connect(self.load_next)
        self.finding.reported.connect(self.receive_found)
        self.finding.finished.connect(self.refresh_songs)
        self.saving.reported.connect(self.receive_saved)
        self.saving.finished.connect(self.report_saved)

    # Adding

    def choose_files(self) -> None:
        self.add_files(pick_files(self, "Songs", " ".join(s[1:] for s in SUFFIXES)))

    def add_files(self, files: list[Path]) -> None:
        self.add_songs([SavedFile(file) for file in files])

    def add_songs(self, files: list[SavedFile]) -> None:
        known = {song.file.path for song in self.songs.items}
        added, skipped = [], []
        for file in files:
            if file.path.suffix.lower() not in SUFFIXES or not file.path.is_file():
                skipped.append(file.path.name)
            elif file.path not in known:
                added.append(Song(file))
        self.songs.extend(added)
        self.to_load += added
        self.notice.say(f"Can't add {', '.join(skipped)}" if skipped else "")
        if not self.loading.is_running:
            self.load_next()

    def load_next(self) -> None:
        if self.to_load:
            songs, self.to_load = self.to_load, []
            self.loading.start(load_songs, songs, self.devicePixelRatioF())
        self.refresh_controls()

    def receive_details(self, details: tuple[Song, Tags, float, QImage] | tuple[Song, str]) -> None:
        song, *found = details
        if len(found) == 1:
            song.tell(found[0], is_problem=True)
        else:
            song.tags, song.seconds, picture = found
            song.thumbnail = None if picture.isNull() else QPixmap.fromImage(picture)
        self.songs.refresh(song)

    def perform(self, song: Song, action: Action) -> None:
        match action:
            case Action.PLAY:
                self.player.play(song.file.path)
            case Action.SHOW_FOLDER:
                open_path(song.file.path.parent)
            case Action.REMOVE:
                self.songs.remove(song)
                self.follow_selection()

    # Finding

    def targets(self) -> list[Song]:
        return self.view.selected_items() or list(self.songs.items)

    def find(self, look: Callable[[Song], object]) -> None:
        songs = self.targets()
        for song in songs:
            song.tell("Waiting")
        self.finding.start(look_through, songs, look)
        self.refresh_songs()

    def receive_found(self, found: tuple[Song, object]) -> None:
        song, result = found
        match result:
            case Failed():
                song.tell(str(result), is_problem=True)
            case float() if bpm_text(result) == song.text("bpm"):
                song.tell("The BPM was already right")
            case float():
                song.change("bpm", bpm_text(result))
            case str():
                song.tell("")
                song.new_lyrics = result
            case _:
                song.tell("Looking")
        self.refresh_songs()

    def stop_finding(self) -> None:
        self.finding.cancel()
        for song in self.songs.items:
            if song.note in ("Waiting", "Looking"):
                song.tell("")
        self.refresh_songs()

    # Editing

    def edit_tags(self) -> None:
        if not self.view.selected_items():
            self.view.selectAll()
        self.panel.show_songs(self.view.selected_items())
        self.panel.show()
        self.panel.fields["artist"].setFocus()
        self.refresh_controls()

    def follow_selection(self) -> None:
        if selected := self.view.selected_items():
            self.panel.show_songs(selected)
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
        for song in self.panel.songs:
            song.new_cover, song.new_thumbnail = cover, thumbnail
            song.tell("")
        self.refresh_songs()

    # Saving

    def changed_songs(self) -> list[Song]:
        return [song for song in self.songs.items if song.is_changed]

    def discard_changes(self) -> None:
        for song in self.changed_songs():
            song.discard()
            song.tell("")
        self.refresh_songs()

    def save_changes(self) -> None:
        songs = self.changed_songs()
        self.about_to_change.emit([song.file.path for song in songs])
        self.saving.start(save_songs, songs)
        self.refresh_controls()

    def receive_saved(self, saved: tuple[Song, str]) -> None:
        song, problem = saved
        if problem:
            song.tell(problem, is_problem=True)
        else:
            song.tags = song.current_tags
            song.thumbnail = song.new_thumbnail or song.thumbnail
            song.discard()
            song.tell("")
        self.refresh_songs()

    def report_saved(self, count: int) -> None:
        self.notice.say(f"Saved {count} {'song' if count == 1 else 'songs'}" if count else "")
        self.refresh_songs()

    # Showing

    def refresh_songs(self) -> None:
        self.songs.refresh_all()
        if self.panel.songs:
            self.panel.refresh()
        self.refresh_controls()

    def refresh_controls(self) -> None:
        count, selected = len(self.songs.items), len(self.view.selected_items())
        changed = len(self.changed_songs())
        is_finding, is_saving = self.finding.is_running, self.saving.is_running
        is_busy = is_finding or is_saving or self.loading.is_running
        self.list_area.setCurrentWidget(self.view if count else self.empty)
        for button in (self.find_bpm, self.find_lyrics, self.edit):
            button.setVisible(count > 0 and not is_finding)
            button.setEnabled(not is_busy)
        self.panel.setEnabled(not is_saving)
        self.stop.setVisible(is_finding)
        self.hint.setText(f"{selected} selected" if selected else f"For all {count} songs")
        self.hint.setVisible(count > 1)
        self.discard.setVisible(changed > 0 and not is_busy)
        self.save.setVisible(count > 0)
        self.save.setEnabled(changed > 0 and not is_busy)
        self.save.setText(f"Save {changed} songs" if changed > 1 else "Save")

    def rescale(self) -> None:
        self.view.scheduleDelayedItemsLayout()
        self.player.rescale()

    def shut_down(self) -> None:
        self.player.release()
        for task in (self.loading, self.finding, self.saving):
            task.shut_down()


# These run on worker threads.


def load_songs(
    songs: list[Song], pixel_ratio: float, report: Callable[[object], None], cancelled: Event
) -> None:
    for song in songs:
        if cancelled.is_set():
            return
        file = song.file.path
        try:
            picture = fit_thumbnail(read_cover(file), pixel_ratio)
            report((song, read_tags(file), read_seconds(file), picture))
        except (OSError, TagError) as error:
            report((song, f"This song can't be read: {error}"))


def look_through(
    songs: list[Song],
    look: Callable[[Song], object],
    report: Callable[[object], None],
    cancelled: Event,
) -> None:
    for song in songs:
        if cancelled.is_set():
            return
        report((song, None))
        try:
            report((song, look(song)))
        except Failed as error:
            report((song, error))


def look_for_bpm(song: Song) -> float:
    return whole_bpm(find_tempo(song.file.path))


def look_for_lyrics(song: Song) -> str:
    if song.file.lyrics.exists():
        raise Failed("This song already has lyrics.")
    return find_lyrics(*song.artist_and_title(), song.seconds)


def save_songs(songs: list[Song], report: Callable[[object], None], cancelled: Event) -> int:
    saved = 0
    for song in songs:
        if cancelled.is_set():
            break
        try:
            song.save()
            saved += 1
            report((song, ""))
        except (OSError, TagError) as error:
            report((song, f"Couldn't be saved: {error}"))
    return saved
