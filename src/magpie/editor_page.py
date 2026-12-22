from collections.abc import Callable
from pathlib import Path
from threading import Event

from PySide6.QtCore import QRegularExpression, QSizeF, Qt, QUrl
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QLabel, QLineEdit, QSizePolicy, QWidget

from magpie import style
from magpie.converter import SOURCES, Kind, kind_of
from magpie.editing import Edit, read_length, read_wave, save_edit
from magpie.player import ClickSlider
from magpie.tags import SUFFIXES, TagError, bpm_text, read_bpm, read_tags
from magpie.task import Task
from magpie.tempo import find_tempo
from magpie.trim_bar import TrimBar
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
)
from magpie.work import Progress, clock

SPEED_STEP = 0.25
SLOWEST, FASTEST = 0.25, 3
SLOWEST_TEMPO, FASTEST_TEMPO = 0.5, 2
SHAPES = {"Off": None, "Free": None, "16:9": 16 / 9, "9:16": 9 / 16, "4:3": 4 / 3, "1:1": 1}
WAVE_COLUMNS = 400


class EditorPage(FileDrop, QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.file: Path | None = None
        self.is_video = False
        self.speed = 1.0
        self.bpm: float | None = None
        self.shape = "Off"
        self.loading, self.finding, self.saving = Task(), Task(), Task()
        self.sound = QAudioOutput()
        self.media = QMediaPlayer()
        self.media.setAudioOutput(self.sound)
        self.create_controls()
        self.arrange_controls()
        self.connect_signals()
        self.notice.say("")
        self.refresh_controls()

    def create_controls(self) -> None:
        self.open = push_button("Open a file")
        self.title = plain_label()
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.empty = QLabel("Drop a video or a song here", alignment=Qt.AlignmentFlag.AlignCenter)
        self.view = VideoView()
        self.media.setVideoOutput(self.view.video)
        self.trim_bar = TrimBar()

        self.toggle = push_button("", "quiet", "play", "Play or pause")
        self.time = plain_label()
        self.start_here = push_button("Start here", hint="Keep the part from this moment on")
        self.end_here = push_button("End here", hint="Keep the part up to this moment")

        self.speed_name = QLabel("Speed")
        self.speed_slider = ClickSlider()
        self.speed_text = plain_label(name="value")
        self.bpm_name = QLabel("BPM")
        self.bpm_field = QLineEdit()
        number = QRegularExpression(r"\d{1,3}(\.\d?)?")
        self.bpm_field.setValidator(QRegularExpressionValidator(number))
        self.find_bpm = push_button("Find BPM", hint="Set the tempo by BPM instead")
        self.crop = menu_button("Crop", SHAPES, self.choose_shape)
        self.turn = push_button("Rotate")

        self.notice = Notice()
        self.reset = push_button("Undo all", "quiet")
        self.save = push_button("Save as new file", "primary")

    def arrange_controls(self) -> None:
        top = row(self.open, self.title)
        top.setStretchFactor(self.title, 1)
        bottom = row(self.notice, self.reset, self.save)
        bottom.setStretchFactor(self.notice, 1)
        speed = row(self.speed_name, self.speed_slider, self.speed_text)
        speed.setStretchFactor(self.speed_slider, 1)
        options = row(self.bpm_name, self.bpm_field, self.find_bpm, self.crop, self.turn, gap=8)
        options.insertLayout(0, speed, stretch=1)
        self.controls = QWidget()
        column(
            self.trim_bar,
            row(self.toggle, self.time, None, self.start_here, self.end_here),
            options,
            parent=self.controls,
        )
        self.filler = QWidget()
        parts = (top, self.empty, self.view, self.controls, self.filler, bottom)
        layout = column(*parts, parent=self, margin=24)
        for part in (self.empty, self.view, self.filler):
            layout.setStretchFactor(part, 1)

    def connect_signals(self) -> None:
        self.open.clicked.connect(self.choose_file)
        self.toggle.clicked.connect(self.play_or_pause)
        self.trim_bar.sought.connect(self.seek)
        self.trim_bar.trimmed.connect(self.follow_handle)
        self.start_here.clicked.connect(lambda: self.trim_to_position("start"))
        self.end_here.clicked.connect(lambda: self.trim_to_position("end"))
        self.speed_slider.valueChanged.connect(self.use_slider)
        self.bpm_field.textEdited.connect(self.use_target_bpm)
        self.find_bpm.clicked.connect(self.look_for_bpm)
        self.turn.clicked.connect(self.turn_right)
        self.reset.clicked.connect(self.undo_all)
        self.save.clicked.connect(self.save_or_cancel)
        self.media.positionChanged.connect(self.show_position)
        self.media.playbackStateChanged.connect(self.show_state)
        self.media.errorOccurred.connect(
            lambda *_: self.notice.say("This file can't be played here, but it can still be saved")
        )
        self.loading.reported.connect(self.use_length)
        self.loading.finished.connect(self.trim_bar.show_wave)
        self.loading.failed.connect(self.refuse)
        self.finding.finished.connect(self.use_bpm)
        self.finding.failed.connect(self.report_problem)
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
        if not file.is_file() or kind_of(file) not in (Kind.VIDEO, Kind.MUSIC):
            self.notice.say(f"{file.name} isn't a video or a song")
            return
        self.release()
        self.file, self.is_video = file, kind_of(file) is Kind.VIDEO
        self.title.setText(file.name)
        self.notice.say("")
        self.trim_bar.reset(0)
        self.view.video.setSize(QSizeF())
        self.bpm = read_saved_bpm(file)
        self.set_up_speed_slider()
        self.rescale()
        self.undo_all()
        self.media.setSource(QUrl.fromLocalFile(str(file)))
        # Pausing shows the first picture without playing.
        self.media.pause()
        self.loading.start(load, file)
        self.refresh_controls()

    def use_length(self, seconds: float) -> None:
        self.trim_bar.reset(seconds)
        self.show_position(0)
        self.refresh_controls()

    def refuse(self, problem: str) -> None:
        self.release()
        self.notice.say(problem)

    def release(self) -> None:
        """Closes the file, because Windows can't rename one that is open."""
        for task in (self.loading, self.finding, self.saving):
            task.cancel()
        self.media.stop()
        self.media.setSource(QUrl())
        self.file = None
        self.refresh_controls()

    # Playing

    def play_or_pause(self) -> None:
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
        if self.media.isPlaying() and seconds >= self.trim_bar.end:
            self.media.pause()
            self.seek(self.trim_bar.start)
        kept = (self.trim_bar.end - self.trim_bar.start) / self.speed
        self.time.setText(f"{precise_clock(seconds)}   ·   {precise_clock(kept)} after editing")

    def show_state(self) -> None:
        self.toggle.setIcon(style.icon("pause" if self.media.isPlaying() else "play"))

    # Editing

    def follow_handle(self, seconds: float) -> None:
        self.media.pause()
        self.seek(seconds)
        self.show_changes()

    def trim_to_position(self, handle: str) -> None:
        self.trim_bar.move_handle(handle, self.trim_bar.position)

    def set_up_speed_slider(self) -> None:
        self.speed_slider.blockSignals(True)
        if self.is_video:
            steps = (round(SLOWEST / SPEED_STEP), round(FASTEST / SPEED_STEP))
        else:
            steps = (round(SLOWEST_TEMPO * 100), round(FASTEST_TEMPO * 100))
        self.speed_slider.setRange(*steps)
        self.speed_slider.setPageStep(1 if self.is_video else 5)
        self.speed_slider.blockSignals(False)
        self.speed_name.setText("Speed" if self.is_video else "Tempo")

    def use_slider(self, value: int) -> None:
        self.change_speed(value * SPEED_STEP if self.is_video else value / 100)

    def use_target_bpm(self, text: str) -> None:
        speed = float(text or 0) / self.bpm
        if SLOWEST_TEMPO <= speed <= FASTEST_TEMPO:
            self.change_speed(speed)

    def change_speed(self, speed: float) -> None:
        self.speed = speed
        self.media.setPlaybackRate(speed)
        self.speed_slider.blockSignals(True)
        self.speed_slider.setValue(round(speed / SPEED_STEP if self.is_video else speed * 100))
        self.speed_slider.blockSignals(False)
        self.speed_text.setText(f"{speed:g}x" if self.is_video else f"{speed:.0%}")
        if self.bpm and not self.bpm_field.hasFocus():
            self.bpm_field.setText(bpm_text(self.bpm * speed))
        self.show_changes()

    def look_for_bpm(self) -> None:
        self.finding.start(lambda file, *_: find_tempo(file), self.file)
        self.refresh_controls()

    def use_bpm(self, bpm: float) -> None:
        self.bpm = bpm
        self.change_speed(self.speed)

    def choose_shape(self, shape: str) -> None:
        self.shape = shape
        self.view.show_crop(shape != "Off", SHAPES[shape])
        self.show_changes()

    def turn_right(self) -> None:
        self.view.turn(self.view.quarter_turns + 1)
        if SHAPES[self.shape]:
            self.choose_shape(self.shape)
        self.show_changes()

    def undo_all(self) -> None:
        self.trim_bar.move_handle("start", 0)
        self.trim_bar.move_handle("end", self.trim_bar.length)
        self.seek(0)
        self.view.turn(0)
        self.choose_shape("Off")
        self.bpm_field.clearFocus()
        self.change_speed(1.0)

    def edit(self) -> Edit:
        return Edit(
            self.trim_bar.start,
            self.trim_bar.end,
            self.speed,
            self.view.crop_box.crop(),
            self.view.quarter_turns,
        )

    # Saving

    def save_or_cancel(self) -> None:
        if self.saving.is_running:
            self.saving.cancel()
            self.notice.say("")
        else:
            self.media.pause()
            self.notice.say("Saving")
            self.saving.start(save_edit, self.file, self.edit())
        self.refresh_controls()

    def show_progress(self, progress: Progress) -> None:
        self.notice.say(progress.describe())

    def report_saved(self, saved: Path) -> None:
        self.notice.say(f"Saved {saved.name}", saved.parent)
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
        is_song = is_open and not self.is_video
        self.view.setVisible(is_open and self.is_video)
        self.empty.setVisible(not is_open)
        self.controls.setVisible(is_open)
        self.filler.setVisible(is_song)
        self.controls.setEnabled(not is_saving)
        self.view.setEnabled(not is_saving)
        self.title.setVisible(is_open)
        for widget in (self.bpm_name, self.bpm_field):
            widget.setVisible(is_song and self.bpm is not None)
        self.find_bpm.setVisible(is_song and self.bpm is None)
        self.find_bpm.setEnabled(not self.finding.is_running)
        self.find_bpm.setText("Finding BPM" if self.finding.is_running else "Find BPM")
        for widget in (self.crop, self.turn):
            widget.setVisible(is_open and self.is_video)
        self.crop.setText("Crop" if self.shape == "Off" else f"Crop: {self.shape}")
        full_length = Edit(0, self.trim_bar.length)
        is_changed = is_open and self.trim_bar.length > 0 and self.edit() != full_length
        self.reset.setVisible(is_changed and not is_saving)
        self.save.setVisible(is_open)
        self.save.setEnabled(is_changed or is_saving)
        self.save.setText("Cancel" if is_saving else "Save as new file")

    def rescale(self) -> None:
        self.trim_bar.rescale(is_tall=not self.is_video)
        self.speed_text.setMinimumWidth(style.px(48))
        self.bpm_field.setFixedWidth(style.px(84))
        self.view.setMinimumHeight(style.px(140))

    def shut_down(self) -> None:
        self.release()
        for task in (self.loading, self.finding, self.saving):
            task.shut_down()


def read_saved_bpm(file: Path) -> float | None:
    try:
        return read_bpm(read_tags(file)) if file.suffix.lower() in SUFFIXES else None
    except (OSError, TagError):
        return None


def load(file: Path, report: Callable[[object], None], _: Event) -> object:
    seconds = read_length(file)
    report(seconds)
    return read_wave(file, seconds, WAVE_COLUMNS)


def precise_clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{clock(whole)}.{int((seconds - whole) * 10)}"
