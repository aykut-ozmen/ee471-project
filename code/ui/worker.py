"""Runs a calculation in a background thread, so that the window stays responsive."""

import traceback
from time import perf_counter

from PySide6.QtCore import QThread, Signal


class Worker(QThread):
    """Calls function(progress) in its own thread and sends back what it returns.

    progress(done, total) is for the function to call now and then. It returns False once the
    user has pressed Stop, and the function should then return what it has so far.
    """
    result_ready = Signal(object)    # what the function returned
    crashed = Signal(str)            # traceback text of an unexpected exception
    progressed = Signal(int, int)    # done, total

    def __init__(self, function, parent=None):
        super().__init__(parent)
        self.function = function
        self.stopped = False
        self._last_report = 0.0

    def run(self):
        try:
            self.result_ready.emit(self.function(self._progress))
        except Exception:
            self.crashed.emit(traceback.format_exc())

    def stop(self):
        self.stopped = True

    def _progress(self, done, total):
        now = perf_counter()
        if done == total or now - self._last_report > 0.05:     # at most 20 updates a second
            self._last_report = now
            self.progressed.emit(done, total)
        return not self.stopped
