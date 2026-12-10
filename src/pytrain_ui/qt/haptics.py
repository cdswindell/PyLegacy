"""Optional local button feedback with device I/O isolated from Qt and commands."""

from __future__ import annotations

from contextlib import contextmanager
import logging
import queue
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot

from .haptic_protocol import BOTH_PADS, BUTTON_GAIN, REQUEST, gain_for_level

log = logging.getLogger(__name__)
MAX_PRESS_AGE = 0.15


class HapticOutput:
    """Keep native rumble calls, including their interpreter locks, outside Qt."""

    def __init__(self):
        self._pending = queue.Queue(maxsize=3)
        self._closed = threading.Event()
        self._process = None
        self._available = None
        self._availability_callback = None
        self._reader = None
        self._thread = threading.Thread(target=self._run, name="button-haptics", daemon=True)
        self._thread.start()

    @property
    def cleanup_complete(self) -> bool:
        return (
            not self._thread.is_alive()
            and (self._reader is None or not self._reader.is_alive())
            and (self._process is None or self._process.returncode is not None)
        )

    @property
    def available(self):
        """Return the helper's last capability report; None means it is still probing."""
        return self._available

    def set_availability_callback(self, callback) -> None:
        self._availability_callback = callback
        callback()

    def _set_available(self, available: bool) -> None:
        if available != self._available:
            self._available = available
            if self._availability_callback is not None:
                try:
                    self._availability_callback()
                except Exception as exc:
                    # Qt may already have destroyed the receiver during shutdown.
                    log.debug("Unable to report button haptic availability: %s", exc)

    def _read_availability(self) -> None:
        try:
            while not self._closed.is_set():
                line = self._process.stdout.readline()
                if not isinstance(line, bytes) or not line:
                    return
                if line in (b"0\n", b"1\n"):
                    self._set_available(line == b"1\n")
        except (OSError, ValueError) as exc:
            log.debug("Button haptic capability reporting stopped: %s", exc)
        finally:
            self._set_available(False)

    def press(self) -> None:
        self.press_gain(BUTTON_GAIN)

    def press_gain(self, gain_db: int, selector: int = BOTH_PADS) -> None:
        if not self._closed.is_set():
            try:
                self._pending.put_nowait((time.monotonic(), gain_db, selector))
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
                stdout=subprocess.PIPE,
                bufsize=0,
            )
            log.debug("Button haptic output helper started: pid=%s", self._process.pid)
            self._reader = threading.Thread(target=self._read_availability, name="haptic-capability", daemon=True)
            self._reader.start()
            reported = False
            while not self._closed.is_set():
                try:
                    pressed_at, gain_db, selector = self._pending.get(timeout=0.1)
                except queue.Empty:
                    continue
                if time.monotonic() - pressed_at <= MAX_PRESS_AGE and not self._closed.is_set():
                    self._process.stdin.write(REQUEST.pack(pressed_at, gain_db, selector))
                    if not reported:
                        log.debug("First button haptic request forwarded to output helper")
                        reported = True
        except Exception as exc:
            log.debug("Button haptics unavailable; controls remain active: %s", exc)
        finally:
            self._closed.set()
            self._set_available(False)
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
            if self._process is not None and self._process.stdout is not None:
                try:
                    self._process.stdout.close()
                except OSError as exc:
                    log.debug("Unable to close haptic capability pipe: %s", exc)


class HapticFeedback(QObject):
    """One light pulse per pointer press, independent of command repetition."""

    changed = Signal()
    availabilityChanged = Signal()
    _availabilityReported = Signal()
    SETTINGS_KEY = "cab/button_haptics"
    MIN_PRESS_INTERVAL = 0.03
    MIN_LEVEL_INTERVAL = 0.05

    def __init__(self, settings=None, parent=None, *, headless=False, output_factory=None, clock=None):
        super().__init__(parent)
        self._settings = settings if settings is not None else QSettings()
        self._enabled = self._settings.value(self.SETTINGS_KEY, True, type=bool)
        self._available = False
        self._clock = clock or time.monotonic
        self._last_press = float("-inf")
        self._last_level_press = {}
        self._closed = False
        self._suppressed = 0
        self._headless = headless
        self._output_factory = output_factory or HapticOutput
        self._output = None
        self._retired_outputs = []
        self._availabilityReported.connect(self._refresh_available)
        # A disabled preference still needs a quiet capability report so its
        # setting can be shown again when compatible hardware is connected.
        self._start_output()

    def _start_output(self) -> None:
        if not self._headless and not self._closed and self._output is None:
            try:
                self._output = self._output_factory()
                callback = getattr(self._output, "set_availability_callback", None)
                if callable(callback):
                    callback(self._availabilityReported.emit)
                self._refresh_available()
            except Exception as exc:
                log.debug("Button haptics unavailable; controls remain active: %s", exc)

    @Slot()
    def _refresh_available(self) -> None:
        available = getattr(self._output, "available", False)
        if self._headless or self._closed:
            available = False
        if available is not None and bool(available) != self._available:
            self._available = bool(available)
            self.availabilityChanged.emit()

    @Property(bool, notify=availabilityChanged)
    def available(self) -> bool:
        return self._available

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
                # Cancel queued feedback, then keep a quiet hotplug monitor.
                self._start_output()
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
        if not self._ready() or now - self._last_press < self.MIN_PRESS_INTERVAL:
            return
        self._last_press = now
        self._submit()

    @Slot(result=bool)
    def pointerFeedbackAllowed(self) -> bool:
        """Capture pointer provenance before an accepted hold can run later."""
        return not self._closed and not self._suppressed

    @Slot(int, int)
    @Slot(int, int, int)
    def pressLevel(self, level: int, maximum: int, selector: int = BOTH_PADS) -> None:
        """Request one finite, rate-limited level click; buttons retain their fixed gain."""
        if not self._ready() or selector not in (0, 1, BOTH_PADS):
            return
        try:
            gain = gain_for_level(level, maximum)
        except ValueError:
            return
        now = self._clock()
        if now - self._last_level_press.get(selector, float("-inf")) < self.MIN_LEVEL_INTERVAL:
            return
        self._last_level_press[selector] = now
        self._submit(gain, selector)

    def _ready(self) -> bool:
        return (
            not self._closed and not self._suppressed and self._enabled and self._available and self._output is not None
        )

    def _submit(self, gain=None, selector=BOTH_PADS) -> None:
        try:
            pressure = getattr(self._output, "press_gain", None)
            if gain is not None and callable(pressure):
                pressure(gain, selector)
            else:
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
        self._refresh_available()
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
