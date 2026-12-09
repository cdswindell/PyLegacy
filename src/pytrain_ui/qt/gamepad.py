"""Small pygame/SDL gamepad bridge for the Qt cab."""

from __future__ import annotations

import logging
import os
import time

from PySide6.QtCore import QObject, QTimer

from ..input import CabInputSink, RateThrottle, RepeatGate

log = logging.getLogger(__name__)


class QtCabInputSink:
    """Adapt CabController's Qt slots to the toolkit-neutral input contract."""

    def __init__(self, cab) -> None:
        self._cab = cab

    def change_speed(self, delta: int) -> None:
        self._cab.changeSpeed(delta)

    def bell(self) -> None:
        self._cab.bell()

    def horn(self, active: bool) -> None:
        self._cab.horn(active)

    def boost(self, active: bool) -> None:
        self._cab.boost(active)

    def brake(self, active: bool) -> None:
        self._cab.brake(active)


class QtGamepadInput(QObject):
    """Poll a single SDL gamepad and translate it into semantic cab actions.

    The left stick is intentionally a *rate* throttle: deflecting it upward repeatedly
    increases the current target rather than treating the spring-centered stick as an
    absolute speed position.
    """

    POLL_MS = 20
    DEAD_ZONE = 0.25
    THROTTLE_REPEAT_SECONDS = 0.11
    HORN_REPEAT_SECONDS = 0.10
    DPAD_REPEAT_SECONDS = 0.22

    def __init__(self, cab: CabInputSink, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cab = cab
        self._pygame = None
        self._joystick = None
        self._horn_down = False
        self._halted_throttle = False
        self._last_throttle_delta = 0
        self._hat = (0, 0)
        self._throttle = RateThrottle(dead_zone=self.DEAD_ZONE, min_step=1, max_step=5)
        self._throttle_repeat = RepeatGate(self.THROTTLE_REPEAT_SECONDS)
        self._horn_repeat = RepeatGate(self.HORN_REPEAT_SECONDS)
        self._dpad_repeat = RepeatGate(self.DPAD_REPEAT_SECONDS)

        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_MS)
        self._timer.timeout.connect(self._poll)

        self._initialize()

    @property
    def connected(self) -> bool:
        return self._joystick is not None

    @property
    def name(self) -> str:
        return self._joystick.get_name() if self._joystick is not None else ""

    def emergencyStop(self) -> None:
        self._halted_throttle = bool(self._last_throttle_delta)
        self._horn_down = False
        self._hat = (0, 0)
        self._throttle_repeat.reset()
        self._horn_repeat.reset()
        self._dpad_repeat.reset()

    def close(self) -> None:
        self._timer.stop()
        if self._joystick is not None:
            try:
                self._joystick.quit()
            except Exception:
                pass
            self._joystick = None

    def _initialize(self) -> None:
        sdl_environment = {
            key: os.environ.get(key) for key in ("SDL_VIDEODRIVER", "SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS")
        }
        # Qt owns native window events. SDL only supplies background gamepad input,
        # just as in the legacy cab; its Cocoa event pump must not compete with Qt.
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
        try:
            import pygame

            self._pygame = pygame
            # SDL events require the video subsystem even though Qt owns the window.
            pygame.display.init()
            pygame.joystick.init()
            pygame.event.set_blocked(None)
            pygame.event.set_allowed(
                [
                    pygame.JOYDEVICEADDED,
                    pygame.JOYDEVICEREMOVED,
                    pygame.JOYBUTTONDOWN,
                    pygame.JOYBUTTONUP,
                    pygame.JOYHATMOTION,
                ]
            )
            self._attach_first_controller()
            self._timer.start()
        except Exception as exc:
            log.info("Gamepad input unavailable: %s", exc)
            self._pygame = None
        finally:
            for key, previous in sdl_environment.items():
                if previous is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = previous

    def _attach_first_controller(self) -> None:
        pygame = self._pygame
        if pygame is None or self._joystick is not None or pygame.joystick.get_count() == 0:
            return
        joystick = pygame.joystick.Joystick(0)
        joystick.init()
        self._joystick = joystick
        log.info("Qt cab controller connected: %s", joystick.get_name())

    def _poll(self) -> None:
        pygame = self._pygame
        if pygame is None:
            return

        try:
            pygame.event.pump()
            for event in pygame.event.get():
                if event.type == pygame.JOYDEVICEADDED:
                    self._attach_first_controller()
                elif event.type == pygame.JOYDEVICEREMOVED:
                    if self._joystick is not None and event.instance_id == self._joystick.get_instance_id():
                        log.info("Qt cab controller disconnected")
                        self._joystick.quit()
                        self._joystick = None
                        self._horn_down = False
                        self._hat = (0, 0)
                elif event.type == pygame.JOYBUTTONDOWN:
                    self._button_down(event.button)
                elif event.type == pygame.JOYBUTTONUP:
                    self._button_up(event.button)
                elif event.type == pygame.JOYHATMOTION:
                    self._hat = tuple(event.value)

            if self._joystick is None:
                self._attach_first_controller()
                return

            now = time.monotonic()
            self._poll_throttle(now)
            self._poll_horn(now)
            self._poll_dpad(now)
        except Exception as exc:
            log.debug("Gamepad poll failed: %s", exc)

    def _button_down(self, button: int) -> None:
        # SDL B = 1 in the existing Steam Deck profile.
        if button == 1:
            self._cab.bell()
        # SDL Y = 3; horn repeats while held.
        elif button == 3:
            self._horn_down = True
            self._horn_repeat.reset()

    def _button_up(self, button: int) -> None:
        if button == 3:
            self._horn_down = False
            self._cab.horn(False)

    def _poll_throttle(self, now: float) -> None:
        joystick = self._joystick
        if joystick is None or joystick.get_numaxes() < 2:
            return

        # SDL left-stick Y is negative upward. Convert upward to positive rate.
        delta = self._throttle.delta(-float(joystick.get_axis(1)))
        self._last_throttle_delta = delta
        if self._halted_throttle:
            if not delta:
                self._halted_throttle = False
            return
        if delta == 0:
            self._throttle_repeat.reset()
            return
        if self._throttle_repeat.ready(now):
            self._cab.change_speed(delta)

    def _poll_horn(self, now: float) -> None:
        if self._horn_down and self._horn_repeat.ready(now):
            self._cab.horn(True)

    def _poll_dpad(self, now: float) -> None:
        _x, y = self._hat
        if y == 0:
            self._dpad_repeat.reset()
            return
        if not self._dpad_repeat.ready(now):
            return
        if y > 0:
            self._cab.boost(True)
        else:
            self._cab.brake(True)
