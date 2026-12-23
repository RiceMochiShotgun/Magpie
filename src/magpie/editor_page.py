from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event

import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QApplication, QLabel, QSizePolicy, QSlider, QWidget

from magpie import style
from magpie.converter import SOURCES, Kind, kind_of
from magpie.cue_points import SILENCE, CuePoints, find_beats, find_cue_points
from magpie.edit_panel import SHAPES, EditPanel
from magpie.editing import (
    VIDEO_TARGETS,
    Edit,
    Part,
    read_length,
    read_wave,
    save_edit,
    save_frame,
    save_parts,
    save_subtitles,
    target_for_song,
)
from magpie.files import SavedFile, unused_name
from magpie.mark_table import MarkTable
from magpie.marks import (
    ALWAYS_KEPT,
    Mark,
    as_lyrics,
    in_order,
    numbered,
    parse_lines,
    precise_clock,
    read_chapters,
    read_word_file,
    read_words,
    with_numbered_cue_points,
)
from magpie.serato import can_hold_cues, read_own_cues, write_cues
from magpie.song_player import SongPlayer
from magpie.tags import SUFFIXES, TagError, bpm_text, read_default_bpm, whole_bpm, write_tags
from magpie.task import Task
from magpie.tempo import find_tempo
from magpie.trim_bar import TrimBar
from magpie.undo import Steps
from magpie.video_view import VideoView
from magpie.widgets import (
    FileDrop,
    Notice,
    column,
    menu_button,
    pick_files,
    plain_label,
    push_button,
    row,
    tab_buttons,
)
from magpie.work import Failed, Progress

EDIT, SPLIT, WORDS = range(3)
WAVE_COLUMNS_PER_SECOND, MOST_WAVE_COLUMNS = 100, 200_000
STEP_AFTER_MILLISECONDS = 350
# Full volume is needed to preview 125%, so everything else plays a little quieter.
PREVIEW_VOLUME = 0.8
SNAP_SECONDS = 0.5


@dataclass(frozen=True)
class Look:
    """Everything that undoing can bring back."""

    kept: tuple[float, float]
    speed: float
    volume: float
    shape: str
    crop_box: QRectF
    quarter_turns: int
    parts: list[Mark]
    words: list[Mark]
    hidden_cues: list[Mark]
    has_new_cues: bool


class EditorPage(FileDrop, QWidget):
    about_to_change = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.file: Path | None = None
        self.is_video = False
        self.mode = EDIT
        self.loading, self.listening, self.saving = Task(), Task(), Task()
        self.sound = QAudioOutput()
        self.video_player = QMediaPlayer()
        self.video_player.setAudioOutput(self.sound)
        self.song_player = SongPlayer()
        self.hidden_cues: list[Mark] = []
        self.beats = np.zeros(0)
        self.has_new_cues = False
        self.steps = Steps()
        # One drag or one turn of the wheel makes many changes, which count as one step.
        self.step_timer = QTimer(self, interval=STEP_AFTER_MILLISECONDS, singleShot=True)
        self.create_controls()
        self.arrange_controls()
        self.connect_signals()
        self.notice.say("")
        self.refresh_controls()

    def create_controls(self) -> None:
        self.open = push_button("Open a file")
        self.title = plain_label()
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.modes = tab_buttons(self, ("Edit", "Split", "Subtitles"))
        self.empty = QLabel("Drop a video or a song here", alignment=Qt.AlignmentFlag.AlignCenter)
        self.view = VideoView()
        self.video_player.setVideoOutput(self.view.video)
        self.trim_bar = TrimBar()

        self.toggle = push_button("", "quiet", "play", "Play or pause")
        self.time = plain_label()
        self.start_here = push_button("Start here", hint="Keep the part from this moment on")
        self.end_here = push_button("End here", hint="Keep the part up to this moment")
        self.add_mark = push_button("", hint="Or press T while it plays")
        self.remove = push_button("Remove")

        self.edit_panel = EditPanel()
        self.parts = MarkTable("Play to where a part should start and press Split here")
        self.words = MarkTable("Play to where a line should start and press Add line here")
        self.use_chapters = push_button("Use chapters", hint="Split where the chapters start")
        self.paste_parts = push_button(
            "Paste tracklist", hint="Copy lines like 3:21 Artist - Title first"
        )
        self.find_cues = push_button("Find cue points", hint="Mark drops and other big changes")
        self.cue_slider = QSlider(Qt.Orientation.Horizontal, toolTip="Show fewer or more")
        self.cue_count = plain_label()
        self.save_cues = push_button("Save cue points", "highlighted")
        self.remove_cues = push_button("Remove cue points", "quiet")
        self.paste_words = push_button(
            "Paste text",
            hint="Copy the lines first. Lines without a time can be timed as it plays.",
        )
        self.open_words = push_button("Open subtitles or lyrics")

        self.notice = Notice()
        self.undo = push_button("", "quiet", "undo", "Undo (Ctrl+Z)")
        self.redo = push_button("", "quiet", "redo", "Redo (Ctrl+Shift+Z)")
        self.reset = push_button("Undo all", "quiet")
        self.save_words_as_lyrics = push_button(
            "Save as lyrics", "quiet", hint="Saves an .lrc file, which Virtual DJ shows with a song"
        )
        self.target = menu_button("MP4", VIDEO_TARGETS, self.choose_target)
        self.save = push_button("", "primary")

    def arrange_controls(self) -> None:
        top = row(self.open, self.title, *self.modes.buttons())
        top.setStretchFactor(self.title, 1)
        bottom = row(
            self.notice,
            self.undo,
            self.redo,
            self.reset,
            self.save_words_as_lyrics,
            self.target,
            self.save,
            gap=10,
        )
        bottom.setStretchFactor(self.notice, 1)
        split_panel, words_panel = QWidget(), QWidget()
        self.panels = (self.edit_panel, split_panel, words_panel)
        self.filler = QWidget()
        column(self.parts, row(self.use_chapters, self.paste_parts, None), parent=split_panel)
        word_buttons = row(self.paste_words, self.open_words, None)
        column(self.words, word_buttons, parent=words_panel)
        self.controls = QWidget()
        transport = row(
            self.toggle,
            self.time,
            None,
            self.remove,
            self.start_here,
            self.end_here,
            self.add_mark,
        )
        self.cue_panel = QWidget()
        cues = row(
            self.find_cues,
            self.cue_slider,
            self.cue_count,
            None,
            self.save_cues,
            self.remove_cues,
            gap=12,
        )
        self.cue_panel.setLayout(cues)
        parts = (self.trim_bar, transport, self.cue_panel, *self.panels, self.filler)
        controls = column(*parts, parent=self.controls)
        for part in (split_panel, words_panel, self.filler):
            controls.setStretchFactor(part, 1)
        layout = column(top, self.empty, self.view, self.controls, bottom, parent=self, margin=24)
        layout.setStretchFactor(self.empty, 1)
        layout.setStretchFactor(self.view, 1)
        self.page_layout = layout

    def connect_signals(self) -> None:
        self.open.clicked.connect(self.choose_file)
        self.modes.idClicked.connect(self.show_mode)
        self.toggle.clicked.connect(self.play_or_pause)
        self.trim_bar.sought.connect(self.seek)
        self.trim_bar.trimmed.connect(self.follow_handle)
        self.trim_bar.mark_moved.connect(self.move_mark)
        self.trim_bar.mark_clicked.connect(self.play_mark)
        self.start_here.clicked.connect(lambda: self.trim_to_position("start"))
        self.end_here.clicked.connect(lambda: self.trim_to_position("end"))
        self.add_mark.clicked.connect(self.mark_position)
        self.remove.clicked.connect(lambda: self.table.remove_selected())
        self.edit_panel.changed.connect(self.follow_edit)
        self.edit_panel.shape_chosen.connect(self.show_shape)
        self.edit_panel.default_set.connect(self.save_default_bpm)
        self.edit_panel.turn.clicked.connect(self.turn_right)
        self.edit_panel.frame.clicked.connect(self.save_frame)
        self.edit_panel.find_bpm.clicked.connect(self.look_for_bpm)
        for table in (self.parts, self.words):
            table.edited.connect(self.show_marks)
            table.chosen.connect(self.play_line)
            table.itemSelectionChanged.connect(self.refresh_controls)
        self.use_chapters.clicked.connect(lambda: self.parts.replace_marks(self.chapters))
        self.paste_parts.clicked.connect(self.paste_tracklist)
        self.find_cues.clicked.connect(self.look_for_cues)
        self.cue_slider.valueChanged.connect(self.show_cues)
        self.save_cues.clicked.connect(self.write_lyrics)
        self.remove_cues.clicked.connect(self.drop_cues)
        self.paste_words.clicked.connect(self.paste_lines)
        self.open_words.clicked.connect(self.choose_words)
        self.save_words_as_lyrics.clicked.connect(self.write_lyrics)
        self.reset.clicked.connect(self.undo_all)
        self.step_timer.timeout.connect(self.remember_step)
        self.view.cropped.connect(self.show_changes)
        self.undo.clicked.connect(self.undo_step)
        self.redo.clicked.connect(self.redo_step)
        QShortcut(QKeySequence("Ctrl+Z"), self, self.undo_step)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self.redo_step)
        QShortcut(QKeySequence("Ctrl+Y"), self, self.redo_step)
        QShortcut(QKeySequence("T"), self, lambda: self.mode != EDIT and self.add_mark.click())
        QShortcut(QKeySequence("Space"), self, self.toggle.click)
        self.save.clicked.connect(self.save_or_cancel)
        for player in (self.video_player, self.song_player):
            player.positionChanged.connect(self.show_position)
            player.playbackStateChanged.connect(self.show_state)
        self.video_player.errorOccurred.connect(
            lambda *_: self.notice.say("This file can't be played here, but it can still be saved")
        )
        self.song_player.errorOccurred.connect(
            lambda: self.notice.say("Nothing to play the sound on was found")
        )
        self.loading.reported.connect(self.use_contents)
        self.loading.finished.connect(self.trim_bar.show_wave)
        self.loading.failed.connect(self.refuse)
        self.listening.finished.connect(self.use_heard)
        self.listening.failed.connect(self.report_problem)
        self.saving.reported.connect(self.show_progress)
        self.saving.finished.connect(self.report_saved)
        self.saving.failed.connect(self.report_problem)

    # Opening

    def choose_file(self) -> None:
        known = f"{SOURCES[Kind.VIDEO]} {SOURCES[Kind.MUSIC]}"
        self.add_files(pick_files(self, "Videos and songs", known)[:1])

    def add_files(self, files: list[Path]) -> None:
        if not files:
            return
        file = files[0]
        if self.file and file.suffix.lower() in (".srt", ".vtt", ".lrc"):
            self.show_mode(WORDS)
            self.use_word_file(file)
            return
        if not file.is_file() or kind_of(file) not in (Kind.VIDEO, Kind.MUSIC):
            self.notice.say(f"{file.name} isn't a video or a song")
            return
        self.release()
        self.file, self.is_video = file, kind_of(file) is Kind.VIDEO
        self.title.setText(file.name)
        self.modes.button(WORDS).setText("Subtitles" if self.is_video else "Lyrics")
        self.choose_target("MP4" if self.is_video else target_for_song(file))
        self.notice.say("")
        self.trim_bar.reset(0)
        self.chapters: list[Mark] = []
        self.parts.fill([])
        self.words.fill([])
        self.hidden_cues, self.beats, self.has_new_cues = [], np.zeros(0), False
        self.view.turn(0)
        self.edit_panel.open_for(self.is_video, read_saved_bpm(file))
        if self.is_video:
            self.video_player.setSource(QUrl.fromLocalFile(str(file)))
            # Pausing shows the first picture without playing.
            self.video_player.pause()
        else:
            self.song_player.open(file)
        self.loading.start(load, file)
        self.rescale()
        self.refresh_controls()

    def use_contents(self, contents: tuple[float, list[Mark], list[Mark]]) -> None:
        seconds, self.chapters, words = contents
        self.trim_bar.reset(seconds)
        self.parts.fill(self.chapters)
        self.words.fill(words)
        if any(word.is_found for word in words):
            self.listening.start(lambda *known: find_beats(*known[:2]), self.file, self.known_bpm)
        self.show_position(0)
        self.show_marks()
        self.steps.start(self.look())

    def refuse(self, problem: str) -> None:
        self.release()
        self.notice.say(problem)

    def release(self) -> None:
        """Closes the file, because Windows can't rename one that is open."""
        for task in (self.loading, self.listening, self.saving):
            task.cancel()
        self.video_player.stop()
        self.video_player.setSource(QUrl())
        self.song_player.close()
        self.file = None
        self.trim_bar.reset(0)
        self.steps.start(None)
        self.refresh_controls()

    # Playing

    @property
    def media(self) -> QMediaPlayer | SongPlayer:
        return self.video_player if self.is_video else self.song_player

    def play_mark(self, place: int) -> None:
        """Plays from a mark that was clicked above. The Edit screen only shows cue points."""
        if self.mode == EDIT:
            place = self.words.marks.index(self.cues[place])
        self.play_line(place)

    def play_line(self, place: int) -> None:
        mark = self.table.marks[place] if self.mode == SPLIT else self.words.marks[place]
        self.seek(mark.seconds)
        if mark.is_found and not self.media.isPlaying():
            self.media.play()

    def play_or_pause(self) -> None:
        if not self.file:
            return
        if self.media.isPlaying():
            self.media.pause()
            return
        if not self.trim_bar.start <= self.media.position() / 1000 < self.trim_bar.end:
            self.seek(self.trim_bar.start)
        self.media.play()

    def seek(self, seconds: float) -> None:
        self.media.setPosition(round(seconds * 1000))
        self.trim_bar.show_position(seconds)

    def show_position(self, milliseconds: int) -> None:
        seconds = milliseconds / 1000
        self.trim_bar.show_position(seconds)
        self.words.show_position(seconds)
        if self.media.isPlaying() and seconds >= self.trim_bar.end:
            self.media.pause()
            self.seek(self.trim_bar.start)
        kept = (self.trim_bar.end - self.trim_bar.start) / self.edit_panel.speed
        after = f"   ·   {precise_clock(kept)} after editing" if self.mode == EDIT else ""
        self.time.setText(f"{precise_clock(seconds)}{after}")

    def show_state(self) -> None:
        self.toggle.setIcon(style.icon("pause" if self.media.isPlaying() else "play"))

    # Trimming and changing

    def follow_handle(self, seconds: float) -> None:
        self.media.pause()
        self.seek(seconds)
        self.show_changes()

    def trim_to_position(self, handle: str) -> None:
        self.trim_bar.move_handle(handle, self.trim_bar.position)

    def follow_edit(self) -> None:
        self.media.setPlaybackRate(self.edit_panel.speed)
        for sound in (self.sound, self.song_player):
            sound.setVolume(PREVIEW_VOLUME * self.edit_panel.volume)
        self.show_changes()

    def show_shape(self, shape: str) -> None:
        self.view.show_crop(shape != "Off", SHAPES[shape])
        self.show_changes()

    def turn_right(self) -> None:
        self.view.turn(self.view.quarter_turns + 1)
        if SHAPES[self.edit_panel.shape]:
            self.show_shape(self.edit_panel.shape)
        self.show_changes()

    def look_for_bpm(self) -> None:
        self.listening.start(lambda file, *_: find_tempo(file), self.file)
        self.refresh_controls()

    def undo_all(self) -> None:
        self.trim_bar.move_handle("start", 0)
        self.trim_bar.move_handle("end", self.trim_bar.length)
        self.seek(0)
        self.view.turn(0)
        self.edit_panel.reset()

    # Undoing step by step

    def look(self) -> Look:
        return Look(
            (self.trim_bar.start, self.trim_bar.end),
            self.edit_panel.speed,
            self.edit_panel.volume,
            self.edit_panel.shape,
            QRectF(self.view.crop_box.box),
            self.view.quarter_turns,
            list(self.parts.marks),
            list(self.words.marks),
            list(self.hidden_cues),
            self.has_new_cues,
        )

    def remember_step(self) -> None:
        self.step_timer.stop()
        sliders = (self.edit_panel.speed_slider, self.edit_panel.volume_slider, self.cue_slider)
        if self.trim_bar.held != "" or any(slider.isSliderDown() for slider in sliders):
            self.step_timer.start()
        elif self.steps.current:
            self.steps.add(self.look())
        self.refresh_steps()

    def undo_step(self) -> None:
        self.remember_step()
        if self.steps.earlier:
            self.bring_back(self.steps.undo())

    def redo_step(self) -> None:
        self.remember_step()
        if self.steps.later:
            self.bring_back(self.steps.redo())

    def bring_back(self, look: Look) -> None:
        self.trim_bar.start, self.trim_bar.end = look.kept
        self.view.turn(look.quarter_turns)
        self.edit_panel.restore(look.speed, look.volume, look.shape)
        self.view.crop_box.box = QRectF(look.crop_box)
        self.view.crop_box.update()
        self.hidden_cues, self.has_new_cues = list(look.hidden_cues), look.has_new_cues
        self.parts.fill(look.parts)
        self.words.fill(look.words)
        self.show_position(self.media.position())
        self.show_marks()
        # The controls may round a little, which isn't a new step.
        self.steps.current = self.look()
        self.refresh_steps()

    def refresh_steps(self) -> None:
        can_change = self.file is not None and not self.saving.is_running
        self.undo.setVisible(can_change and bool(self.steps.earlier))
        self.redo.setVisible(can_change and bool(self.steps.later))

    def edit(self) -> Edit:
        return Edit(
            self.trim_bar.start,
            self.trim_bar.end,
            self.edit_panel.speed,
            self.edit_panel.volume,
            self.edit_panel.bpm,
            self.view.crop_box.crop(),
            self.view.quarter_turns,
        )

    # Marking parts and lines

    @property
    def table(self) -> MarkTable:
        return self.words if self.mode == WORDS else self.parts

    def show_mode(self, mode: int) -> None:
        self.mode = mode
        self.modes.button(mode).setChecked(True)
        self.show_position(self.media.position())
        self.show_marks()

    def show_marks(self) -> None:
        if any(mark.text.isdigit() or not mark.text for mark in self.parts.marks):
            self.parts.fill(numbered(self.parts.marks))
        words = with_numbered_cue_points(self.words.marks)
        if words != self.words.marks:
            self.words.fill(words)
        marks = [mark for mark in self.shown_marks() if mark.seconds is not None]
        movable = [place for place, mark in enumerate(marks) if self.mode == SPLIT or mark.is_found]
        self.trim_bar.show_marks(
            [mark.seconds for mark in marks],
            movable,
            [cue.seconds for cue in self.cues],
            shows_snaps=self.mode == SPLIT,
        )
        self.words.show_position(self.trim_bar.position)
        self.refresh_controls()

    @property
    def cues(self) -> list[Mark]:
        return [mark for mark in self.words.marks if mark.is_found]

    def shown_marks(self) -> list[Mark]:
        return self.cues if self.mode == EDIT else self.table.marks

    def mark_position(self) -> None:
        now = Mark(round(self.trim_bar.position, 2), "")
        marks = list(self.table.marks)
        if self.mode == SPLIT:
            near = [cue for cue in self.cues if abs(cue.seconds - now.seconds) <= SNAP_SECONDS]
            if near:
                now = Mark(min(near, key=lambda cue: abs(cue.seconds - now.seconds)).seconds, "")
            if not marks and now.seconds > self.trim_bar.start:
                marks.append(Mark(self.trim_bar.start, ""))
            self.parts.replace_marks([*marks, now])
            return
        waiting = self.words.next_without_time()
        if waiting is None:
            self.words.replace_marks([*marks, now])
            place = self.words.marks.index(now)
            self.words.setCurrentCell(place, 1)
            self.words.editItem(self.words.item(place, 1))
        else:
            marks[waiting] = replace(marks[waiting], seconds=now.seconds)
            self.words.replace_marks(marks)

    def move_mark(self, place: int, seconds: float) -> None:
        if self.mode == SPLIT:
            self.move_part(place, self.trim_bar.snapped(seconds))
        else:
            self.move_cue(self.shown_marks()[place], seconds)

    def move_cue(self, cue: Mark, seconds: float) -> None:
        if len(self.beats):
            seconds = float(self.beats[np.abs(self.beats - seconds).argmin()])
        moved = replace(cue, seconds=round(seconds, 2)).kept()
        if moved.seconds in [other.seconds for other in self.cues]:
            return
        self.has_new_cues = True
        others = [mark for mark in self.words.marks if mark is not cue]
        self.words.replace_marks([*others, moved])
        # The cue point may have passed another one, which changes its place.
        times = [mark.seconds for mark in self.shown_marks()]
        self.trim_bar.held = times.index(moved.seconds)

    def move_part(self, place: int, seconds: float) -> None:
        marks = list(self.parts.marks)
        earliest = marks[place - 1].seconds if place else 0
        latest = marks[place + 1].seconds if place + 1 < len(marks) else self.trim_bar.length
        moved = round(min(max(seconds, earliest), latest), 2)
        marks[place] = replace(marks[place], seconds=moved)
        self.seek(moved)
        self.parts.replace_marks(marks)

    def paste_tracklist(self) -> None:
        marks = parse_lines(QApplication.clipboard().text())
        timed = [mark for mark in marks if mark.seconds is not None]
        if timed:
            self.parts.replace_marks(timed)
        else:
            self.notice.say("Copy a tracklist first, with a time like 3:21 on each line")

    def paste_lines(self) -> None:
        marks = parse_lines(QApplication.clipboard().text())
        if marks:
            self.words.replace_marks([*self.words.marks, *marks])
        else:
            self.notice.say("Copy some text first")

    def choose_words(self) -> None:
        if files := pick_files(self, "Subtitles and lyrics", SOURCES[Kind.SUBTITLES]):
            self.use_word_file(files[0])

    def use_word_file(self, file: Path) -> None:
        marks = read_word_file(file)
        if marks:
            self.words.replace_marks(marks)
        else:
            self.notice.say(f"{file.name} has no lines")

    @property
    def known_bpm(self) -> float | None:
        return self.edit_panel.bpm

    def look_for_cues(self) -> None:
        self.notice.say("Listening for drops and other changes")
        self.listening.start(lambda *known: find_cue_points(*known[:2]), self.file, self.known_bpm)
        self.refresh_controls()

    def use_heard(self, heard: float | np.ndarray | CuePoints) -> None:
        if isinstance(heard, float):
            self.edit_panel.use_bpm(whole_bpm(heard))
        elif isinstance(heard, CuePoints):
            self.beats, self.has_new_cues = heard.beats, True
            named = [cue for cue in self.cues if not cue.text.isdigit() and cue.text != SILENCE]
            taken = {cue.seconds for cue in named}
            self.hidden_cues = [cue for cue in heard.marks if cue.seconds not in taken]
            self.words.fill([*self.without_cues(), *named])
            self.show_cues(len(named) + heard.clear)
            self.notice.say("")
        else:
            self.beats = heard
        self.refresh_controls()

    def show_cues(self, count: int) -> None:
        """Shows the most important cue points and hides the rest."""
        cues = sorted([*self.cues, *self.hidden_cues], key=lambda cue: -cue.change)
        self.hidden_cues = cues[count:]
        self.has_new_cues = True
        self.words.replace_marks([*self.without_cues(), *cues[:count]])

    def without_cues(self) -> list[Mark]:
        return [mark for mark in self.words.marks if not mark.is_found]

    def drop_cues(self) -> None:
        self.notice.say("")
        self.hidden_cues = []
        self.has_new_cues = bool(read_own_cues(self.file))
        self.words.replace_marks(self.without_cues())

    # Saving

    def choose_target(self, target: str) -> None:
        self.chosen_target = target
        self.target.setText(target)

    def parts_to_save(self) -> list[Part]:
        """The marked parts that lie inside the kept length."""
        first, last = self.trim_bar.start, self.trim_bar.end
        marks = in_order(self.parts.marks)
        ends = [*(mark.seconds for mark in marks[1:]), last]
        parts = [
            Part(mark.text, max(mark.seconds, first), min(end, last))
            for mark, end in zip(marks, ends, strict=False)
        ]
        return [part for part in parts if part.end > part.start]

    def save_or_cancel(self) -> None:
        if self.saving.is_running:
            self.saving.cancel()
            self.notice.say("")
            self.refresh_controls()
        elif self.mode == EDIT:
            self.start_saving(save_edit, self.edit(), self.chosen_target, self.words.marks)
        elif self.mode == SPLIT:
            self.start_saving(save_parts, self.edit(), self.parts_to_save(), self.chosen_target)
        elif self.has_untimed_lines():
            return
        elif self.is_video:
            self.start_saving(save_subtitles, self.words.marks)
        else:
            self.write_lyrics()

    def save_frame(self) -> None:
        self.start_saving(save_frame, self.edit(), self.trim_bar.position)

    def start_saving(self, save: Callable[..., Path], *arguments: object) -> None:
        self.media.pause()
        self.notice.say("Saving")
        self.saving.start(save, self.file, *arguments)
        self.refresh_controls()

    def has_untimed_lines(self) -> bool:
        waiting = sum(mark.seconds is None for mark in self.words.marks)
        if waiting:
            lines = "1 line still has" if waiting == 1 else f"{waiting} lines still have"
            self.notice.say(f"{lines} no time. Play it and press Set time as each one starts.")
        return waiting > 0

    def write_lyrics(self) -> None:
        if self.has_untimed_lines():
            return
        lyrics = SavedFile(self.file).lyrics
        if self.is_video:
            # A song's lyrics were loaded from this file, but a video's could belong to a song.
            name = unused_name(lyrics.parent, lyrics.stem, lyrics.suffix)
            lyrics = lyrics.with_name(f"{name}{lyrics.suffix}")
        try:
            lyrics.write_text(as_lyrics(self.words.marks), encoding="utf-8")
            self.has_new_cues = False
            self.report_saved(lyrics)
            if can_hold_cues(self.file):
                self.write_cues(lyrics)
        except (OSError, TagError, Failed) as error:
            self.report_problem(f"Couldn't save everything: {error}")

    def save_default_bpm(self, bpm: float) -> None:
        if self.file.suffix.lower() not in SUFFIXES:
            return
        try:
            self.let_go()
            write_tags(self.file, {"bpm": [bpm_text(bpm)]})
            self.notice.say(f"{bpm_text(bpm)} BPM is now saved in the song")
        except (OSError, TagError) as error:
            self.report_problem(f"The BPM couldn't be saved: {error}")

    def let_go(self) -> None:
        """Lets go of the song, because Windows can't change a file that is open."""
        self.about_to_change.emit([self.file])
        self.song_player.wait_until_read()

    def write_cues(self, lyrics: Path) -> None:
        if not self.cues and not read_own_cues(self.file):
            return
        self.let_go()
        count = write_cues(self.file, self.cues)
        if count:
            self.notice.say(f"Saved {lyrics.name} and {count} cue points", lyrics.parent)

    def show_progress(self, progress: Progress) -> None:
        self.notice.say(progress.describe())

    def report_saved(self, saved: Path) -> None:
        self.notice.say(f"Saved {saved.name}", saved if saved.is_dir() else saved.parent)
        self.refresh_controls()

    def report_problem(self, problem: str) -> None:
        self.notice.say(problem)
        self.refresh_controls()

    # Showing

    def show_changes(self) -> None:
        self.show_position(self.media.position())
        self.refresh_controls()

    def refresh_controls(self) -> None:
        is_open, is_saving = self.file is not None, self.saving.is_running
        is_listening = self.listening.is_running
        self.empty.setVisible(not is_open)
        self.view.setVisible(is_open and self.is_video)
        self.controls.setVisible(is_open)
        for mode, panel in enumerate(self.panels):
            panel.setVisible(mode == self.mode)
        self.filler.setVisible(self.mode == EDIT and not self.is_video)
        self.page_layout.setStretchFactor(self.controls, 0 if self.is_video else 1)
        for button in self.modes.buttons():
            button.setVisible(is_open)
        for widget in (self.controls, self.view, self.target, *self.modes.buttons()):
            widget.setEnabled(not is_saving)
        self.title.setVisible(is_open)
        self.refresh_marking()
        self.edit_panel.find_bpm.setEnabled(not is_listening)
        self.find_cues.setEnabled(not is_listening)
        self.refresh_cues()

        is_loaded = is_open and self.trim_bar.length > 0
        is_changed = is_loaded and self.edit() != Edit(
            0, self.trim_bar.length, bpm=self.edit_panel.bpm
        )
        self.reset.setVisible(is_changed and not is_saving and self.mode == EDIT)
        self.target.setVisible(is_open and self.is_video and self.mode != WORDS)
        has_words = is_loaded and bool(self.words.marks)
        self.save_words_as_lyrics.setVisible(has_words and self.is_video and self.mode == WORDS)
        self.save.setVisible(is_open)
        parts = len(self.parts_to_save()) if is_loaded else 0
        converts = self.is_video and self.chosen_target != "MP4" if is_open else False
        can_save = {EDIT: is_changed or converts, SPLIT: parts > 0, WORDS: has_words}[self.mode]
        self.save.setEnabled(is_saving or (is_loaded and can_save))
        words = "Save with subtitles" if self.is_video else "Save lyrics"
        split = f"Save {parts} parts" if parts > 1 else "Save parts"
        label = {EDIT: "Save as new file", SPLIT: split, WORDS: words}[self.mode]
        self.save.setText("Cancel" if is_saving else label)
        self.refresh_steps()
        self.step_timer.start()

    def refresh_marking(self) -> None:
        for button in (self.start_here, self.end_here):
            button.setVisible(self.mode == EDIT)
        self.add_mark.setVisible(self.mode != EDIT)
        times_line = self.mode == WORDS and self.words.next_without_time() is not None
        line = "Set time" if times_line else "Add line here"
        self.add_mark.setText("Split here" if self.mode == SPLIT else line)
        self.remove.setVisible(self.mode != EDIT and bool(self.table.selected_rows()))
        self.use_chapters.setVisible(
            self.file is not None and bool(self.chapters) and self.parts.marks != self.chapters
        )

    def refresh_cues(self) -> None:
        cues = self.cues
        kept = sum(cue.change == ALWAYS_KEPT for cue in cues)
        most = len(cues) + len(self.hidden_cues)
        self.cue_panel.setVisible(not self.is_video and self.mode != SPLIT)
        self.cue_slider.blockSignals(True)
        self.cue_slider.setRange(max(kept, 1), max(most, 1))
        self.cue_slider.setValue(len(cues))
        self.cue_slider.blockSignals(False)
        self.cue_count.setText(f"{len(cues)} of {most}")
        for widget in (self.cue_slider, self.cue_count):
            widget.setVisible(bool(cues) and most > max(kept, 1))
        self.save_cues.setVisible(self.has_new_cues and self.mode == EDIT)
        self.remove_cues.setVisible(bool(cues))

    def rescale(self) -> None:
        self.cue_slider.setFixedWidth(style.px(150))
        self.trim_bar.rescale(is_tall=not self.is_video)
        self.edit_panel.rescale()
        self.parts.rescale()
        self.words.rescale()
        self.view.setMinimumHeight(style.px(140))

    def shut_down(self) -> None:
        self.release()
        for task in (self.loading, self.listening, self.saving):
            task.shut_down()


def read_saved_bpm(file: Path) -> float | None:
    try:
        return read_default_bpm(file) if file.suffix.lower() in SUFFIXES else None
    except (OSError, TagError):
        return None


def with_cue_points(file: Path, words: list[Mark]) -> list[Mark]:
    """Recognises the lines that were saved as cue points before."""
    try:
        cues = read_own_cues(file)
    except (Failed, TagError):
        return words

    def is_cue(word: Mark) -> bool:
        return any(abs(cue - word.seconds) < 0.02 for cue in cues)

    timed = [word for word in words if word.seconds is not None]
    return [replace(word, change=ALWAYS_KEPT) if is_cue(word) else word for word in timed]


def load(file: Path, report: Callable[[object], None], _: Event) -> object:
    seconds = read_length(file)
    report((seconds, read_chapters(file), with_cue_points(file, read_words(file))))
    columns = min(round(seconds * WAVE_COLUMNS_PER_SECOND), MOST_WAVE_COLUMNS)
    return read_wave(file, seconds, columns)
