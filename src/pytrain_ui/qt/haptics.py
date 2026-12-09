"""Optional local button feedback with device I/O isolated from Qt and commands."""

from __future__ import annotations

from contextlib import contextmanager
import logging
import queue
import struct
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot

log = logging.getLogger(__name__)
MAX_PRESS_AGE = 0.15


class HapticOutput:
    """Keep native rumble calls, including their interpreter locks, outside Qt."""

    def __init__(self):
        self._pending = queue.Queue(maxsize=1)
        self._closed = threading.Event()
        self._process = None
        self._thread = threading.Thread(target=self._run, name="button-haptics", daemon=True)
        self._thread.start()

    @property
    def cleanup_complete(self) -> bool:
        return not self._thread.is_alive() and (self._process is None or self._process.returncode is not None)

    def press(self) -> None:
        if not self._closed.is_set():
            try:
                self._pending.put_nowait(time.monotonic())
            except queue.Full:
                pass  # Feedback never accumulates behind a busy device.

    def close(self) -> None:
        self._closed.set()
        self._terminate()

    def _terminate(self) -> None:
        process = self._process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError as exc:
                # Retain the process for an explicit cleanup retry; never wait on exit.
                log.debug("Unable to stop button haptics: %s", exc)

    def _run(self) -> None:
        try:
            command = [sys.executable, "-m", "pytrain_ui.qt.haptic_output"]
            if log.isEnabledFor(logging.DEBUG):
                command.append("--debug")
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                bufsize=0,
            )
            log.debug("Button haptic output helper started: pid=%s", self._process.pid)
            reported = False
            while not self._closed.is_set():
                try:
                    pressed_at = self._pending.get(timeout=0.1)
                except queue.Empty:
                    continue
                if time.monotonic() - pressed_at <= MAX_PRESS_AGE and not self._closed.is_set():
                    self._process.stdin.write(struct.pack("!d", pressed_at))
                    if not reported:
                        log.debug("First button haptic request forwarded to output helper")
                        reported = True
        except Exception as exc:
            log.debug("Button haptics unavailable; controls remain active: %s", exc)
        finally:
            self._closed.set()
            self._terminate()
            # Reap only on this daemon thread; Qt shutdown never joins it.
            if self._process is not None:
                try:
                    self._process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    try:
                        self._process.kill()
                        self._process.wait(timeout=0.25)
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        log.debug("Unable to reap button haptics; retaining helper for retry: %s", exc)
                except OSError as exc:
                    log.debug("Unable to reap button haptics; retaining helper for retry: %s", exc)
            if self._process is not None and self._process.stdin is not None:
                try:
                    self._process.stdin.close()
                except OSError as exc:
                    log.debug("Unable to close button haptics pipe: %s", exc)


class HapticFeedback(QObject):
    """One light pulse per pointer press, independent of command repetition."""

    changed = Signal()
    SETTINGS_KEY = "cab/button_haptics"
    MIN_PRESS_INTERVAL = 0.03

    def __init__(self, settings=None, parent=None, *, headless=False, output_factory=None, clock=None):
        super().__init__(parent)
        self._settings = settings if settings is not None else QSettings()
        self._enabled = self._settings.value(self.SETTINGS_KEY, True, type=bool)
        self._clock = clock or time.monotonic
        self._last_press = float("-inf")
        self._closed = False
        self._suppressed = 0
        self._headless = headless
        self._output_factory = output_factory or HapticOutput
        self._output = None
        self._retired_outputs = []
        if self._enabled:
            self._start_output()

    def _start_output(self) -> None:
        if not self._headless and not self._closed and self._output is None:
            try:
                self._output = self._output_factory()
            except Exception as exc:
                log.debug("Button haptics unavailable; controls remain active: %s", exc)

    @Property(bool, notify=changed)
    def enabled(self) -> bool:
        return self._enabled

    @Slot(bool)
    def setEnabled(self, enabled: bool) -> None:
        if enabled != self._enabled:
            self._enabled = enabled
            self._settings.setValue(self.SETTINGS_KEY, enabled)
            if enabled:
                self._start_output()
            else:
                self._close_output()
            self.changed.emit()

    @contextmanager
    def suppressed(self):
        """Do not turn controller-generated pointer events into extra vibration."""
        self._suppressed += 1
        try:
            yield
        finally:
            self._suppressed -= 1

    @Slot()
    def press(self) -> None:
        now = self._clock()
        if (
            self._closed
            or self._suppressed
            or not self._enabled
            or self._output is None
            or now - self._last_press < self.MIN_PRESS_INTERVAL
        ):
            return
        self._last_press = now
        try:
            self._output.press()
        except Exception as exc:
            log.debug("Button feedback unavailable; controls remain active: %s", exc)

    def _close_output(self) -> None:
        if self._output is not None:
            try:
                self._output.close()
            except Exception as exc:
                log.debug("Unable to close button haptics; retaining output for retry: %s", exc)
            else:
                self._retired_outputs.append(self._output)
                self._output = None

    def close(self) -> None:
        self._closed = True
        for output in self._retired_outputs:
            try:
                output.close()
            except Exception as exc:
                log.debug("Unable to close retired button haptics; retaining output for retry: %s", exc)
        self._close_output()
        self._retired_outputs = [
            output
            for output in self._retired_outputs
            if not isinstance(output, HapticOutput) or not output.cleanup_complete
        ]
