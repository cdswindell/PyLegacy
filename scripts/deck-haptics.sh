#!/bin/bash
# Output-only diagnostic: never starts PyTrain or sends a train command.
set -eu
if [[ "${1:-}" == "clicks" ]]; then
    exec "${PYTRAIN_PYTHON:-$HOME/Applications/PyTrain/env/bin/python}" -m pytrain_ui.qt.deck_haptics --compare-clicks
fi
if [[ "${1:-}" == "bursts" ]]; then
    exec "${PYTRAIN_PYTHON:-$HOME/Applications/PyTrain/env/bin/python}" -m pytrain_ui.qt.deck_haptics --compare-bursts
fi
if [[ "${1:-}" == "effects" ]]; then
    exec "${PYTRAIN_PYTHON:-$HOME/Applications/PyTrain/env/bin/python}" -m pytrain_ui.qt.deck_haptics --compare-effects
fi
if [[ "${1:-}" == "native" ]]; then
    exec "${PYTRAIN_PYTHON:-$HOME/Applications/PyTrain/env/bin/python}" -m pytrain_ui.qt.deck_haptics
fi
exec "${PYTRAIN_PYTHON:-$HOME/Applications/PyTrain/env/bin/python}" - <<'PY'
import os
import time

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
import pygame

pygame.display.init()
pygame.joystick.init()
print("SDL:", pygame.get_sdl_version(), "controllers:", pygame.joystick.get_count(), flush=True)
if not pygame.joystick.get_count():
    print("No SDL controller is visible to this process.", flush=True)
for index in range(pygame.joystick.get_count()):
    pad = pygame.joystick.Joystick(index)
    print("Device:", pad.get_name(), "GUID:", pad.get_guid(), flush=True)
    for name, strength, duration in (("short", 0.25, 20), ("stronger", 0.7, 180)):
        try:
            pygame.set_error("")
            accepted = pad.rumble(strength, strength, duration)
            error = pygame.get_error() if not accepted else ""
            print(name, "accepted:", accepted, "SDL error:", error, flush=True)
            end = time.monotonic() + 0.6
            while time.monotonic() < end:
                pygame.event.pump()
                time.sleep(0.01)
        except Exception as exc:
            print(type(exc).__name__, str(exc), flush=True)
    pad.stop_rumble()
pygame.quit()
print("Done. Report whether you felt the short pulse, the stronger pulse, or neither.", flush=True)
PY
