from collections.abc import Callable
from threading import Event, Thread

from PySide6.QtCore import QObject, Signal

from magpie.widgets import run_in_background
from magpie.work import Failed

CLOSE_TIMEOUT_SECONDS = 5


class Task(QObject):
    """Does one slow thing at a time without freezing the window."""

    reported = Signal(object)
    finished = Signal(object)
    failed = Signal(str)
    arrived = Signal(object, object, object)

    def __init__(self) -> None:
        super().__init__()
        self.cancelled = Event()
        self.is_running = False
        self.thread: Thread | None = None
        self.arrived.connect(self.receive)

    def start(self, function: Callable[..., object], *arguments: object) -> None:
        """Calls function(*arguments, report, cancelled) on a worker thread."""
        self.cancel()
        self.cancelled = Event()
        self.is_running = True
        self.thread = run_in_background(self.run, self.cancelled, function, arguments)

    def run(self, cancelled: Event, function: Callable[..., object], arguments: tuple) -> None:
        def report(value: object) -> None:
            self.arrived.emit(cancelled, self.reported, value)

        try:
            self.arrived.emit(cancelled, self.finished, function(*arguments, report, cancelled))
        except Failed as error:
            self.arrived.emit(cancelled, self.failed, str(error))
        except Exception as error:
            self.arrived.emit(cancelled, self.failed, f"Unexpected problem: {error}")

    def receive(self, run_id: Event, signal: object, value: object) -> None:
        if run_id is not self.cancelled or run_id.is_set():
            return
        self.is_running = signal is self.reported
        signal.emit(value)

    def cancel(self) -> None:
        self.cancelled.set()
        self.is_running = False

    def shut_down(self) -> None:
        self.cancel()
        if self.thread:
            # Gives the worker time to finish or remove a partial file.
            self.thread.join(timeout=CLOSE_TIMEOUT_SECONDS)
