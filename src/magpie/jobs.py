from enum import Enum, auto
from threading import Event, Thread

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from magpie.cards import CardItem, CardView
from magpie.widgets import push_button, run_in_background
from magpie.work import Failed, Progress

CLOSE_TIMEOUT_SECONDS = 5


class State(Enum):
    PREPARING = auto()
    WAITING = auto()
    RUNNING = auto()
    DONE = auto()
    FAILED = auto()


class Job(CardItem):
    state = State.WAITING
    detail = ""
    fraction = 0.0

    def waiting_detail(self) -> str:
        return ""


class JobPage(QWidget):
    """A list of jobs that run one at a time, with one button to start or cancel them."""

    progressed = Signal(object, object)
    finished = Signal(object, object)
    queue_finished = Signal(int, int)
    verb = ""
    stop_word = "Cancel"

    def __init__(self) -> None:
        super().__init__()
        self.view = CardView(reorderable=True)
        self.jobs = self.view.cards
        self.primary = push_button(self.verb, "primary")
        self.running = False
        self.succeeded = self.failed = 0
        self.active: Job | None = None
        self.cancelled = Event()
        self.threads: list[Thread] = []
        self.primary.clicked.connect(self.start_or_cancel)
        self.progressed.connect(self.receive_progress)
        self.finished.connect(self.receive_result)

    def work(self, job: Job, cancelled: Event) -> object:
        """Runs on a worker thread and returns the result for complete()."""
        raise NotImplementedError

    def complete(self, job: Job, result: object) -> None:
        raise NotImplementedError

    def in_state(self, *states: State) -> list:
        return [job for job in self.jobs.items if job.state in states]

    def start_or_cancel(self) -> None:
        self.running = not self.running
        if self.running:
            self.succeeded = self.failed = 0
            self.start_next()
        else:
            self.stop_active()

    def start_next(self) -> None:
        waiting = self.in_state(State.WAITING)
        if self.running and not self.active and waiting:
            self.start(waiting[0])
        elif not self.active and not self.in_state(State.WAITING, State.PREPARING):
            if self.running and self.succeeded + self.failed:
                self.queue_finished.emit(self.succeeded, self.failed)
            self.running = False
        self.refresh_controls()

    def start(self, job: Job) -> None:
        self.active = job
        self.cancelled = Event()
        job.state, job.detail, job.fraction = State.RUNNING, "Starting", 0
        self.view.start_gliding(job)
        self.threads = [thread for thread in self.threads if thread.is_alive()]
        self.threads.append(run_in_background(self.run, job, self.cancelled))

    def run(self, job: Job, cancelled: Event) -> None:
        try:
            self.finished.emit(cancelled, self.work(job, cancelled))
        except Exception as error:
            self.finished.emit(cancelled, error)

    def report_to(self, cancelled: Event) -> object:
        return lambda progress: self.progressed.emit(cancelled, progress)

    def receive_progress(self, run_id: Event, progress: Progress) -> None:
        if run_id is not self.cancelled or not self.active:
            return
        self.active.detail = progress.describe()
        if progress.fraction is not None:
            self.active.fraction = progress.fraction

    def receive_result(self, run_id: Event, result: object) -> None:
        if run_id is not self.cancelled or not self.active:
            return
        job, self.active = self.active, None
        self.view.stop_gliding()
        if isinstance(result, Exception):
            self.failed += 1
            self.fail(job, result)
        else:
            self.succeeded += 1
            self.complete(job, result)
        self.jobs.refresh(job)
        self.start_next()

    def stop_active(self) -> None:
        if self.active:
            self.cancelled.set()
            self.view.stop_gliding()
            self.active.state = State.WAITING
            self.active.detail = self.active.waiting_detail()
            self.jobs.refresh(self.active)
            self.active = None
        self.refresh_controls()

    def fail(self, job: Job, error: Exception) -> None:
        job.state = State.FAILED
        job.detail = str(error) if isinstance(error, Failed) else f"Unexpected problem: {error}"
        self.jobs.refresh(job)

    def remove(self, job: Job) -> None:
        if job is self.active:
            self.stop_active()
        self.jobs.remove(job)
        self.start_next()

    def refresh_controls(self) -> None:
        pending = len(self.in_state(State.WAITING, State.PREPARING))
        self.primary.setEnabled(self.running or pending > 0)
        start_label = f"{self.verb} {pending}" if pending > 1 else self.verb
        self.primary.setText(self.stop_word if self.running else start_label)

    def rescale(self) -> None:
        self.view.scheduleDelayedItemsLayout()

    def shut_down(self) -> None:
        self.cancelled.set()
        for thread in self.threads:
            # Gives the worker time to remove its partial files.
            thread.join(timeout=CLOSE_TIMEOUT_SECONDS)
