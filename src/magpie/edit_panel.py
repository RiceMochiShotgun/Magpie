from time import monotonic

from PySide6.QtCore import QRegularExpression, QTimer, Signal
from PySide6.QtGui import QRegularExpressionValidator, QWheelEvent
from PySide6.QtWidgets import QLabel, QLineEdit, QWidget

from magpie import style
from magpie.player import SnapSlider
from magpie.tags import bpm_text
from magpie.widgets import column, menu_button, plain_label, push_button, row

SLOWEST, FASTEST = 25, 300
SLOWEST_TEMPO, FASTEST_TEMPO = 50, 200
LOUDEST = 125
# Qt counts a wheel in eighths of a degree. One notch changes the tempo by one beat a minute.
DEGREES_PER_NOTCH = 120
GLIDE_MILLISECONDS = 16
GLIDE_SHARE = 0.2
SMALLEST_GLIDE = 0.02
SECONDS_UNTIL_SETTLED = 0.35
SHAPES = {"Off": None, "Free": None, "16:9": 16 / 9, "9:16": 9 / 16, "4:3": 4 / 3, "1:1": 1}


class ScrollField(QLineEdit):
    """A number that glides along with the mouse wheel and then settles.

    That is on a whole number, unless one with a decimal was typed. Then it keeps the decimal.
    """

    scrolled = Signal(float)

    def __init__(self) -> None:
        super().__init__(toolTip="Type a number or scroll here")
        self.value = self.goal = 0.0
        self.last_scroll = 0.0
        self.decimal = 0.0
        self.timer = QTimer(self, interval=GLIDE_MILLISECONDS)
        self.timer.timeout.connect(self.glide)

    def keep_decimal_of(self, number: float) -> None:
        self.timer.stop()
        self.decimal = number % 1

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.isReadOnly() or not self.text():
            return
        if not self.timer.isActive():
            self.value = self.goal = float(self.text())
            self.timer.start()
        self.goal += event.angleDelta().y() / DEGREES_PER_NOTCH
        self.last_scroll = monotonic()
        event.accept()

    def glide(self) -> None:
        has_stopped = monotonic() - self.last_scroll > SECONDS_UNTIL_SETTLED
        if has_stopped:
            self.goal = round(self.goal - self.decimal) + self.decimal
        self.value += (self.goal - self.value) * GLIDE_SHARE
        if has_stopped and abs(self.goal - self.value) < SMALLEST_GLIDE:
            self.value = self.goal
            self.timer.stop()
        self.scrolled.emit(self.value)


class EditPanel(QWidget):
    """Speed and volume for every file, tempo by BPM for songs, and the picture of videos."""

    changed = Signal()
    shape_chosen = Signal(str)
    default_set = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.is_video = False
        self.speed = self.volume = 1.0
        self.bpm: float | None = None
        self.shape = "Off"

        self.speed_name = QLabel("Speed")
        self.speed_slider = SnapSlider(SLOWEST, FASTEST, 25)
        self.speed_text = plain_label()
        self.volume_slider = SnapSlider(0, LOUDEST, 25)
        self.volume_text = plain_label()
        self.bpm_name = QLabel("BPM")
        self.bpm_field = ScrollField()
        number = QRegularExpression(r"\d{1,3}(\.\d?)?")
        self.find_bpm = push_button("Find BPM", hint="Set the tempo by BPM instead")
        self.normal_speed = push_button("Back to 100%", "quiet", hint="Undo the change of tempo")
        hint = "The BPM of the song at 100%. Decimals are fine."
        self.default_button = push_button("", "quiet", hint=hint)
        self.default_field = QLineEdit(placeholderText="Default")
        for field in (self.bpm_field, self.default_field):
            field.setValidator(QRegularExpressionValidator(number))
        self.crop = menu_button("Crop", SHAPES, self.choose_shape)
        self.turn = push_button("Rotate")
        self.frame = push_button("Save frame", hint="Save the shown picture")

        speed = row(self.speed_name, self.speed_slider, self.speed_text)
        volume = row(QLabel("Volume"), self.volume_slider, self.volume_text)
        speed.setStretchFactor(self.speed_slider, 1)
        volume.setStretchFactor(self.volume_slider, 1)
        sliders = row(gap=24)
        sliders.addLayout(speed, 3)
        sliders.addLayout(volume, 2)
        column(
            sliders,
            row(
                self.bpm_name,
                self.bpm_field,
                self.find_bpm,
                self.normal_speed,
                self.default_button,
                self.default_field,
                self.crop,
                self.turn,
                self.frame,
                None,
            ),
            parent=self,
        )
        self.speed_slider.valueChanged.connect(lambda value: self.change_speed(value / 100))
        self.volume_slider.valueChanged.connect(self.change_volume)
        self.bpm_field.textEdited.connect(self.use_target_bpm)
        self.bpm_field.scrolled.connect(self.scroll_to_bpm)
        self.normal_speed.clicked.connect(self.use_normal_speed)
        self.default_button.clicked.connect(self.type_default)
        self.default_field.editingFinished.connect(self.use_default)

    def open_for(self, is_video: bool, bpm: float | None) -> None:
        self.is_video, self.bpm = is_video, bpm
        self.bpm_field.keep_decimal_of(bpm or 0)
        self.default_field.hide()
        self.speed_slider.blockSignals(True)
        limits = (SLOWEST, FASTEST) if is_video else (SLOWEST_TEMPO, FASTEST_TEMPO)
        self.speed_slider.setRange(*limits)
        self.speed_slider.blockSignals(False)
        self.speed_name.setText("Speed" if is_video else "Tempo")
        self.reset()

    def reset(self) -> None:
        self.choose_shape("Off")
        self.bpm_field.clearFocus()
        self.volume_slider.setValue(100)
        self.change_volume(100)
        self.change_speed(1.0)

    def restore(self, speed: float, volume: float, shape: str) -> None:
        self.choose_shape(shape)
        self.bpm_field.keep_decimal_of((self.bpm or 0) * speed)
        self.bpm_field.clearFocus()
        self.volume_slider.setValue(round(volume * 100))
        self.change_speed(speed)

    def use_bpm(self, bpm: float) -> None:
        """Takes the BPM of the song at 100% and leaves the speed alone."""
        self.bpm = bpm
        self.bpm_field.keep_decimal_of(bpm)
        self.bpm_field.clearFocus()
        self.change_speed(self.speed)

    def use_normal_speed(self) -> None:
        self.bpm_field.keep_decimal_of(self.bpm or 0)
        self.bpm_field.clearFocus()
        self.change_speed(1.0)

    def use_target_bpm(self, text: str) -> None:
        self.bpm_field.keep_decimal_of(float(text or 0))
        if self.bpm:
            speed = float(text or 0) / self.bpm
            if SLOWEST_TEMPO <= speed * 100 <= FASTEST_TEMPO:
                self.change_speed(speed)

    def scroll_to_bpm(self, bpm: float) -> None:
        slowest, fastest = (self.bpm * limit / 100 for limit in (SLOWEST_TEMPO, FASTEST_TEMPO))
        self.bpm_field.clearFocus()
        self.change_speed(min(max(bpm, slowest), fastest) / self.bpm)

    def type_default(self) -> None:
        self.default_field.setText(bpm_text(self.bpm) if self.bpm else "")
        self.default_field.show()
        self.default_field.setFocus()
        self.default_field.selectAll()
        self.refresh()

    def use_default(self) -> None:
        # Hiding the field takes its focus, which finishes the editing a second time.
        if self.default_field.isHidden():
            return
        self.default_field.hide()
        bpm = float(self.default_field.text() or 0)
        if bpm and bpm != self.bpm:
            self.use_bpm(bpm)
            self.default_set.emit(bpm)
        self.refresh()

    def change_speed(self, speed: float) -> None:
        self.speed = speed
        self.speed_slider.blockSignals(True)
        self.speed_slider.setValue(round(speed * 100))
        self.speed_slider.blockSignals(False)
        self.speed_text.setText(f"{speed:.4g}x" if self.is_video else f"{speed:.0%}")
        if not self.bpm_field.hasFocus():
            self.bpm_field.setText(bpm_text(self.bpm * speed) if self.bpm else "")
        self.refresh()
        self.changed.emit()

    def change_volume(self, percent: int) -> None:
        self.volume = percent / 100
        self.volume_text.setText(f"{percent}%")
        self.changed.emit()

    def choose_shape(self, shape: str) -> None:
        self.shape = shape
        self.crop.setText("Crop" if shape == "Off" else f"Crop: {shape}")
        self.shape_chosen.emit(shape)

    def refresh(self) -> None:
        is_song, is_typing = not self.is_video, not self.default_field.isHidden()
        self.bpm_name.setVisible(is_song)
        self.bpm_field.setVisible(is_song and self.bpm is not None)
        self.find_bpm.setVisible(is_song and self.bpm is None)
        self.normal_speed.setVisible(is_song and self.speed != 1)
        self.default_button.setText(f"Default: {bpm_text(self.bpm)}" if self.bpm else "Set default")
        self.default_button.setVisible(is_song and not is_typing)
        for widget in (self.crop, self.turn, self.frame):
            widget.setVisible(self.is_video)

    def rescale(self) -> None:
        for label in (self.speed_text, self.volume_text):
            label.setMinimumWidth(style.px(44))
        for field in (self.bpm_field, self.default_field):
            field.setFixedWidth(style.px(84))
