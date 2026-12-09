"""Output-only haptic helper. It never routes input or sends train commands."""

from __future__ import annotations

import ctypes
import logging
import os
import queue
import struct
import sys
import threading
import time

from pytrain.utils.host_info import is_steam_deck

from . import deck_haptics

log = logging.getLogger(__name__)
PULSE_MS = 20
PULSE_STRENGTH = 0.25
DECK_PULSE_MS = 180
DECK_PULSE_STRENGTH = 1.0
MAX_PRESS_AGE = 0.15


class MacHaptics:
    """Use AppKit's generic pattern, respecting the current device and preferences."""

    def __init__(self):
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

    def press(self) -> None:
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
        self._unsupported = set()
        self._reported = set()
        pygame.display.init()
        pygame.joystick.init()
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
        log.debug(
            "Haptic SDL controller: instance=%s name=%s guid=%s", instance_id, device.get_name(), device.get_guid()
        )

    def poll(self) -> None:
        # SDL updates also expire the finite rumble; no buttons or axes are consumed.
        for event in self._pygame.event.get():
            if event.type == self._pygame.JOYDEVICEADDED:
                self._add(event.device_index)
            elif event.type == self._pygame.JOYDEVICEREMOVED:
                device = self._devices.pop(event.instance_id, None)
                self._unsupported.discard(event.instance_id)
                self._reported.discard(event.instance_id)
                if device is not None:
                    device.quit()

    def press(self) -> bool:
        for instance_id, device in self._devices.items():
            if instance_id in self._unsupported:
                continue
            try:
                self._pygame.set_error("")
                if device.rumble(self._pulse_strength, self._pulse_strength, self._pulse_ms):
                    if instance_id not in self._reported:
                        log.debug(
                            "SDL accepted button haptics: instance=%s strength=%s duration_ms=%s",
                            instance_id,
                            self._pulse_strength,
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
    """Keep only the newest complete timestamp; EOF takes priority over feedback."""
    while True:
        payload = stream.read(8)
        pressed_at = struct.unpack("!d", payload)[0] if len(payload) == 8 else None
        try:
            pending.get_nowait()
        except queue.Empty:
            pass
        pending.put(pressed_at)
        if pressed_at is None:
            return


def run(stream) -> None:
    pending = queue.Queue(maxsize=1)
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
    try:
        while True:
            if controller is not None:
                try:
                    controller.poll()
                except Exception as exc:
                    log.debug("Controller haptics stopped: %s", exc)
                    controller = None
            try:
                pressed_at = pending.get(timeout=0.01)
            except queue.Empty:
                continue
            if pressed_at is None:
                return
            if not 0 <= time.monotonic() - pressed_at <= MAX_PRESS_AGE:
                continue
            if not reported:
                log.debug("First button haptic request received by output helper")
                reported = True
            if native_enabled:
                try:
                    if native.press():
                        continue
                except Exception as exc:
                    log.debug("Native Deck haptics stopped; using SDL fallback: %s", exc)
                    native_enabled = False
            try:
                if controller is not None and controller.press():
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
    run(sys.stdin.buffer)
