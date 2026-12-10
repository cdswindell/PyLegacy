"""Output-only haptic helper. It never routes input or sends train commands."""

from __future__ import annotations

import ctypes
import logging
import os
from pathlib import Path
import plistlib
import queue
import subprocess
import sys
import threading
import time

from pytrain.utils.host_info import is_steam_deck

from . import deck_haptics
from .haptic_protocol import BUTTON_GAIN, MAX_LEVEL_GAIN, REQUEST, valid_request_gain

log = logging.getLogger(__name__)
PULSE_MS = 20
PULSE_STRENGTH = 0.25
DECK_PULSE_MS = 180
DECK_PULSE_STRENGTH = 1.0
MAX_PRESS_AGE = 0.15
CAPABILITY_REFRESH_SECONDS = 2.0


def mac_actuation_available() -> bool:
    """Require an attached actuator, rather than treating AppKit alone as hardware."""
    try:
        result = subprocess.run(
            ["/usr/sbin/ioreg", "-a", "-r", "-l", "-c", "AppleMultitouchDevice"],
            capture_output=True,
            timeout=1,
            check=True,
        )
        pending = [plistlib.loads(result.stdout)] if result.stdout else []
        while pending:
            value = pending.pop()
            if isinstance(value, dict):
                flag = value.get("ActuationSupported")
                if isinstance(flag, (bool, int)) and flag:
                    return True
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
    except (OSError, subprocess.SubprocessError, ValueError, plistlib.InvalidFileException) as exc:
        log.debug("Unable to inspect Mac haptic hardware: %s", exc)
    return False


class SDLRumbleSupport:
    """Query the SDL instance used by Pygame without starting or stopping an effect."""

    def __init__(self, pygame):
        self._library = None
        self._joystick = self._has_rumble = None
        try:
            paths = [pygame.base.__file__, str(Path(pygame.base.__file__).parent / "SDL2.dll")]
        except AttributeError:
            paths = []
        for path in paths:
            try:
                library = ctypes.CDLL(path)
                joystick = library.SDL_JoystickFromInstanceID
                joystick.argtypes = [ctypes.c_int32]
                joystick.restype = ctypes.c_void_p
                has_rumble = library.SDL_JoystickHasRumble
                has_rumble.argtypes = [ctypes.c_void_p]
                has_rumble.restype = ctypes.c_int
            except (OSError, AttributeError):
                continue
            self._library, self._joystick, self._has_rumble = library, joystick, has_rumble
            break

    def __call__(self, instance_id) -> bool:
        if self._joystick is None:
            return False
        joystick = self._joystick(instance_id)
        return bool(joystick and self._has_rumble(joystick))


class MacHaptics:
    """Use AppKit's generic pattern, respecting the current device and preferences."""

    def __init__(self):
        self._available = False
        self._next_scan = 0.0
        self._appkit = ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
        self._objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        self._objc.objc_getClass.argtypes = [ctypes.c_char_p]
        self._objc.objc_getClass.restype = ctypes.c_void_p
        self._objc.sel_registerName.argtypes = [ctypes.c_char_p]
        self._objc.sel_registerName.restype = ctypes.c_void_p
        self._objc.objc_autoreleasePoolPush.argtypes = []
        self._objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p
        self._objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
        self._objc.objc_autoreleasePoolPop.restype = None
        self._manager = self._objc.objc_getClass(b"NSHapticFeedbackManager")
        if not self._manager:
            raise RuntimeError("AppKit haptic feedback is unavailable")
        self._default = self._objc.sel_registerName(b"defaultPerformer")
        self._perform = self._objc.sel_registerName(b"performFeedbackPattern:performanceTime:")
        self._get_performer = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(
            ("objc_msgSend", self._objc)
        )
        self._feedback = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.c_ulong)(
            ("objc_msgSend", self._objc)
        )

    @property
    def available(self) -> bool:
        if time.monotonic() >= self._next_scan:
            self._next_scan = time.monotonic() + CAPABILITY_REFRESH_SECONDS
            self._available = mac_actuation_available()
        return self._available

    def press(self) -> None:
        if not self.available:
            return
        pool = self._objc.objc_autoreleasePoolPush()
        try:
            performer = self._get_performer(self._manager, self._default)
            if performer:
                # NSHapticFeedbackPatternGeneric = 0; PerformanceTimeNow = 1.
                self._feedback(performer, self._perform, 0, 1)
        finally:
            self._objc.objc_autoreleasePoolPop(pool)


class ControllerHaptics:
    """Use the first rumble-capable SDL controller; keep hotplug and expiry alive."""

    def __init__(self):
        os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
        import pygame

        self._pygame = pygame
        self._pulse_strength, self._pulse_ms = (
            (DECK_PULSE_STRENGTH, DECK_PULSE_MS) if is_steam_deck() else (PULSE_STRENGTH, PULSE_MS)
        )
        self._devices = {}
        self._capable = set()
        self._unsupported = set()
        self._reported = set()
        pygame.display.init()
        pygame.joystick.init()
        self._rumble_support = SDLRumbleSupport(pygame)
        pygame.event.set_blocked(None)
        pygame.event.set_allowed([pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED])
        for index in range(pygame.joystick.get_count()):
            self._add(index)
        if not self._devices:
            log.debug("No SDL controllers available for button haptics")

    def _add(self, index) -> None:
        device = self._pygame.joystick.Joystick(index)
        instance_id = device.get_instance_id()
        self._devices[instance_id] = device
        if self._rumble_support(instance_id):
            self._capable.add(instance_id)
        log.debug(
            "Haptic SDL controller: instance=%s name=%s guid=%s", instance_id, device.get_name(), device.get_guid()
        )

    @property
    def available(self) -> bool:
        return bool(self._capable - self._unsupported)

    def poll(self) -> None:
        # SDL updates also expire the finite rumble; no buttons or axes are consumed.
        for event in self._pygame.event.get():
            if event.type == self._pygame.JOYDEVICEADDED:
                self._add(event.device_index)
            elif event.type == self._pygame.JOYDEVICEREMOVED:
                device = self._devices.pop(event.instance_id, None)
                self._unsupported.discard(event.instance_id)
                self._capable.discard(event.instance_id)
                self._reported.discard(event.instance_id)
                if device is not None:
                    device.quit()

    def press(self, gain_db=None) -> bool:
        strength = self._pulse_strength
        if gain_db is not None:
            strength *= 10 ** ((gain_db - MAX_LEVEL_GAIN) / 20)
        for instance_id, device in self._devices.items():
            if instance_id not in self._capable or instance_id in self._unsupported:
                continue
            try:
                self._pygame.set_error("")
                if device.rumble(strength, strength, self._pulse_ms):
                    if instance_id not in self._reported:
                        log.debug(
                            "SDL accepted button haptics: instance=%s strength=%s duration_ms=%s",
                            instance_id,
                            strength,
                            self._pulse_ms,
                        )
                        self._reported.add(instance_id)
                    return True
                log.debug("SDL rejected button haptics: instance=%s error=%s", instance_id, self._pygame.get_error())
            except RuntimeError as exc:
                log.debug("SDL button haptics failed: instance=%s error=%s", instance_id, exc)
            self._unsupported.add(instance_id)
        return False


def read_presses(stream, pending) -> None:
    """Bound pending feedback for both pads; EOF takes priority over every effect."""
    while True:
        payload = stream.read(REQUEST.size)
        request = REQUEST.unpack(payload) if len(payload) == REQUEST.size else None
        if request is None:
            while True:
                try:
                    pending.get_nowait()
                except queue.Empty:
                    break
            pending.put(None)
            return
        try:
            pending.put_nowait(request)
        except queue.Full:
            try:
                pending.get_nowait()
            except queue.Empty:
                pass
            pending.put_nowait(request)


def run(stream, status_stream=None) -> None:
    pending = queue.Queue(maxsize=3)
    threading.Thread(target=read_presses, args=(stream, pending), daemon=True).start()
    mac = controller = native = None
    native_enabled = False
    if is_steam_deck() and sys.platform == "linux":
        try:
            native = deck_haptics.DeckHaptics()
            native_enabled = True
        except Exception as exc:
            log.debug("Native Deck haptics unavailable: %s", exc)
    if sys.platform == "darwin":
        try:
            mac = MacHaptics()
        except Exception as exc:
            log.debug("Mac button haptics unavailable: %s", exc)
    try:
        controller = ControllerHaptics()
    except Exception as exc:
        log.debug("Controller button haptics unavailable: %s", exc)
    log.debug(
        "Haptic output initialized: native_deck=%s SDL=%s native_mac=%s",
        native_enabled,
        controller is not None,
        mac is not None,
    )
    reported = False
    last_available = None
    native_available = False
    next_native_probe = 0.0
    try:
        while True:
            if controller is not None:
                try:
                    controller.poll()
                except Exception as exc:
                    log.debug("Controller haptics stopped: %s", exc)
                    controller = None
            if native_enabled and time.monotonic() >= next_native_probe:
                next_native_probe = time.monotonic() + CAPABILITY_REFRESH_SECONDS
                try:
                    native_available = native.probe()
                except Exception as exc:
                    log.debug("Native Deck haptic capability probe failed: %s", exc)
                    native_available = False
            available = bool(native_available or (controller and controller.available) or (mac and mac.available))
            if status_stream is not None and available != last_available:
                status_stream.write(b"1\n" if available else b"0\n")
                status_stream.flush()
                last_available = available
            try:
                request = pending.get(timeout=0.01)
            except queue.Empty:
                continue
            if request is None:
                return
            pressed_at, gain_db, selector = request
            if not valid_request_gain(gain_db, selector):
                continue
            if not 0 <= time.monotonic() - pressed_at <= MAX_PRESS_AGE:
                continue
            if not reported:
                log.debug("First button haptic request received by output helper")
                reported = True
            if native_enabled:
                try:
                    accepted = native.press() if gain_db == BUTTON_GAIN else native.press(gain_db, selector)
                    if accepted:
                        continue
                except Exception as exc:
                    log.debug("Native Deck haptics stopped; using SDL fallback: %s", exc)
                    native_enabled = False
                    native_available = False
            try:
                accepted = controller is not None and (
                    controller.press() if gain_db == BUTTON_GAIN else controller.press(gain_db)
                )
                if accepted:
                    continue
                if mac is not None:
                    mac.press()
            except Exception as exc:
                log.debug("Button feedback unavailable: %s", exc)
    finally:
        if native is not None:
            try:
                native.close()
            except Exception as exc:
                log.debug("Native Deck haptic cleanup failed: %s", exc)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG if "--debug" in sys.argv[1:] else logging.INFO,
        format="[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s",
    )
    run(sys.stdin.buffer, sys.stdout.buffer)
