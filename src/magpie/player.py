from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QMouseEvent
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QFrame, QSizePolicy, QSlider, QStyle

from magpie import style
from magpie.style import px
from magpie.widgets import column, plain_label, push_button, row
from magpie.work import clock

HANDLE_WIDTH = 12
SNAP_DISTANCE = 5


class ClickSlider(QSlider):
    """Jumps to where it is clicked instead of moving one step."""

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        value = QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), round(event.position().x()), self.width()
        )
        self.setSliderPosition(value)
        self.sliderMoved.emit(value)
        super().mousePressEvent(event)


class SnapSlider(QSlider):
    """Moves freely, but settles on round values when it gets close to one."""

    def __init__(self, lowest: int, highest: int, step: int) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.step = step
        self.setRange(lowest, highest)
        self.setPageStep(step)

    def value_at(self, x: float) -> int:
        handle = px(HANDLE_WIDTH)
        room = max(self.width() - handle, 1)
        value = QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), round(x - handle / 2), room
        )
        nearest = round(value / self.step) * self.step
        pixels_away = abs(nearest - value) * room / (self.maximum() - self.minimum())
        return nearest if pixels_away <= px(SNAP_DISTANCE) else value

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setValue(self.value_at(event.position().x()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.setValue(self.value_at(event.position().x()))


class Player(QFrame):
    def __init__(self, shows_video: bool = True) -> None:
        super().__init__(objectName="panel")
        self.shows_video = shows_video
        self.file: Path | None = None
        self.sound = QAudioOutput()
        self.media = QMediaPlayer()
        self.media.setAudioOutput(self.sound)

        self.video = QVideoWidget()
        self.video.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.media.setVideoOutput(self.video)
        self.title = plain_label(name="title")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.toggle = push_button("", "quiet", "pause", "Play or pause")
        self.seek = ClickSlider()
        self.time = plain_label()
        self.volume_icon = push_button("", "quiet", "volume", "Mute")
        self.volume = ClickSlider()
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.close_button = push_button("", "quiet", "remove", "Close the player")

        heading = row(self.title, self.close_button)
        heading.setStretchFactor(self.title, 1)
        layout = column(
            self.video,
            heading,
            row(self.toggle, self.seek, self.time, self.volume_icon, self.volume),
            parent=self,
            gap=6,
            margin=12,
        )
        layout.setStretchFactor(self.video, 1)
        self.connect_signals()
        self.change_volume(self.volume.value())
        self.hide()

    def connect_signals(self) -> None:
        self.toggle.clicked.connect(self.play_or_pause)
        self.close_button.clicked.connect(self.release)
        self.seek.sliderMoved.connect(self.media.setPosition)
        self.volume.valueChanged.connect(self.change_volume)
        self.volume_icon.clicked.connect(lambda: self.sound.setMuted(not self.sound.isMuted()))
        self.media.durationChanged.connect(lambda length: self.seek.setRange(0, length))
        self.media.positionChanged.connect(self.show_position)
        self.media.playbackStateChanged.connect(self.show_state)
        self.media.hasVideoChanged.connect(self.show_video)
        self.media.tracksChanged.connect(self.show_subtitles)
        self.media.errorOccurred.connect(lambda _, message: self.title.setText(message))

    def play(self, file: Path) -> None:
        self.file = file
        self.title.setText(file.stem)
        self.show_video(False)
        self.show()
        self.media.setSource(QUrl.fromLocalFile(str(file)))
        self.media.play()

    def show_video(self, has_video: bool) -> None:
        has_video = has_video and self.shows_video
        self.video.setVisible(has_video)
        height = QSizePolicy.Policy.Expanding if has_video else QSizePolicy.Policy.Maximum
        self.setSizePolicy(QSizePolicy.Policy.Expanding, height)

    def play_or_pause(self) -> None:
        if self.media.isPlaying():
            self.media.pause()
        else:
            self.media.play()

    def release(self) -> None:
        """Closes the file, because Windows can't rename one that is open."""
        self.media.stop()
        self.media.setSource(QUrl())
        self.file = None
        self.hide()

    def change_volume(self, percent: int) -> None:
        # Squared, because loudness is not heard in even steps.
        self.sound.setVolume((percent / 100) ** 2)
        self.sound.setMuted(False)

    def show_position(self, position: int) -> None:
        if not self.seek.isSliderDown():
            self.seek.setValue(position)
        self.time.setText(f"{clock(position / 1000)} / {clock(self.media.duration() / 1000)}")

    def show_state(self) -> None:
        self.toggle.setIcon(style.icon("pause" if self.media.isPlaying() else "play"))

    def show_subtitles(self) -> None:
        if self.media.subtitleTracks():
            self.media.setActiveSubtitleTrack(0)

    def rescale(self) -> None:
        self.volume.setFixedWidth(style.px(80))
        self.video.setMinimumHeight(style.px(180))
