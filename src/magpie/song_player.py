from pathlib import Path
from tempfile import TemporaryFile
from threading import Event, Lock, Thread

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

from magpie.ffmpeg import start_reading_sound
from magpie.stretch import Stretcher

CHANNELS = 2
USUAL_SAMPLE_RATE = 48000
BYTES_PER_FRAME = 2 * CHANNELS
READ_SIZE = 1 << 18
# Long enough to survive a busy window, short enough to hear a new tempo at once.
BUFFER_SECONDS = 0.2
FILL_EVERY_MILLISECONDS = 20
CLOSE_TIMEOUT_SECONDS = 5


class SongPlayer(QObject):
    """Plays a song whose tempo can change without a gap, which QMediaPlayer can't do.

    It has the same methods as QMediaPlayer, so the editor can use either.
    """

    positionChanged = Signal(int)
    playbackStateChanged = Signal()
    errorOccurred = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.sound: SoundFile | None = None
        self.sink: QAudioSink | None = None
        self.volume = 1.0
        self.is_playing = False
        self.timer = QTimer(self, interval=FILL_EVERY_MILLISECONDS)
        self.timer.timeout.connect(self.fill)

    def open(self, file: Path) -> None:
        self.close()
        device = QMediaDevices.defaultAudioOutput()
        rate = USUAL_SAMPLE_RATE if device.isNull() else device.preferredFormat().sampleRate()
        self.sample_rate = rate
        self.sound = SoundFile(file, rate)
        self.stretcher = Stretcher(self.sound.read, rate)
        self.waiting = np.zeros((0, CHANNELS), np.float32)

    def close(self) -> None:
        self.pause()
        if self.sound:
            self.sound.close()
        self.sound = None

    def wait_until_read(self) -> None:
        if self.sound:
            self.sound.wait_until_read()

    def isPlaying(self) -> bool:
        return self.is_playing

    def play(self) -> None:
        if self.is_playing or not self.sound:
            return
        # Made anew each time, so the sound follows when headphones are plugged in.
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            self.errorOccurred.emit()
            return
        self.sink = QAudioSink(device, self.sound_format())
        self.sink.setBufferSize(int(self.sample_rate * BUFFER_SECONDS) * 4 * CHANNELS)
        self.sink.setVolume(self.volume)
        self.output = self.sink.start()
        if not self.output:
            self.sink = None
            self.errorOccurred.emit()
            return
        self.is_playing = True
        self.fill()
        self.timer.start()
        self.playbackStateChanged.emit()

    def pause(self) -> None:
        if not self.is_playing:
            return
        frame = self.heard_frame()
        self.timer.stop()
        self.sink.reset()
        self.sink = None
        self.is_playing = False
        self.move_to(frame)
        self.playbackStateChanged.emit()

    def position(self) -> int:
        return round(self.heard_frame() * 1000 / self.sample_rate) if self.sound else 0

    def setPosition(self, milliseconds: int) -> None:
        if not self.sound:
            return
        self.move_to(round(milliseconds * self.sample_rate / 1000))
        if self.is_playing:
            self.sink.reset()
            self.output = self.sink.start()
            self.fill()
        self.positionChanged.emit(milliseconds)

    def setPlaybackRate(self, speed: float) -> None:
        if self.sound:
            self.stretcher.speed = speed

    def setVolume(self, volume: float) -> None:
        self.volume = volume
        if self.sink:
            self.sink.setVolume(volume)

    def sound_format(self) -> QAudioFormat:
        sound = QAudioFormat()
        sound.setSampleRate(self.sample_rate)
        sound.setChannelCount(CHANNELS)
        sound.setSampleFormat(QAudioFormat.SampleFormat.Float)
        return sound

    def move_to(self, frame: int) -> None:
        self.stretcher.move_to(frame)
        self.waiting = self.waiting[:0]

    def heard_frame(self) -> int:
        """Where the song is now, which is a little before what was prepared last."""
        prepared = len(self.waiting)
        if self.sink:
            prepared += (self.sink.bufferSize() - self.sink.bytesFree()) // (4 * CHANNELS)
        return max(round(self.stretcher.wanted - prepared * self.stretcher.speed), 0)

    def fill(self) -> None:
        room = self.sink.bytesFree() // (4 * CHANNELS)
        while len(self.waiting) < room and self.sound.has(self.stretcher.following_start):
            self.waiting = np.concatenate([self.waiting, self.stretcher.next_piece()])
        self.output.write(self.waiting[:room].tobytes())
        self.waiting = self.waiting[room:]
        self.positionChanged.emit(self.position())
        is_over = self.sound.is_complete and not self.sound.has(self.stretcher.following_start)
        if is_over and not len(self.waiting) and self.sink.bytesFree() >= self.sink.bufferSize():
            self.pause()
            self.setPosition(0)


class SoundFile:
    """The samples of a song, unpacked into a temporary file that can be read right away."""

    def __init__(self, song: Path, sample_rate: int) -> None:
        self.file = TemporaryFile()  # noqa: SIM115
        self.lock = Lock()
        self.frames = 0
        self.is_complete = False
        self.closing = Event()
        self.process = start_reading_sound(song, sample_rate, CHANNELS)
        self.reader = Thread(target=self.unpack, daemon=True)
        self.reader.start()

    def unpack(self) -> None:
        while not self.closing.is_set() and (data := self.process.stdout.read(READ_SIZE)):
            with self.lock:
                self.file.seek(self.frames * BYTES_PER_FRAME)
                self.file.write(data)
                self.frames += len(data) // BYTES_PER_FRAME
        self.process.stdout.close()
        self.process.wait()
        self.is_complete = True

    def has(self, frame: int) -> bool:
        return frame < self.frames

    def read(self, start: int, count: int) -> np.ndarray:
        """The asked samples, with silence after the end."""
        with self.lock:
            self.file.seek(start * BYTES_PER_FRAME)
            data = self.file.read(count * BYTES_PER_FRAME)
        samples = np.zeros((count, CHANNELS), np.float32)
        found = np.frombuffer(data, np.int16).reshape(-1, CHANNELS)
        samples[: len(found)] = found / np.float32(32768)
        return samples

    def wait_until_read(self) -> None:
        self.reader.join(CLOSE_TIMEOUT_SECONDS)

    def close(self) -> None:
        self.closing.set()
        if self.process.poll() is None:
            self.process.kill()
        self.reader.join(CLOSE_TIMEOUT_SECONDS)
        self.file.close()
