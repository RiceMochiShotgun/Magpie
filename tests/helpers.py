import time
from collections.abc import Callable

from PySide6.QtWidgets import QApplication


def wait_until(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not is_done():
        QApplication.processEvents()
        assert time.monotonic() < deadline
        time.sleep(0.005)
