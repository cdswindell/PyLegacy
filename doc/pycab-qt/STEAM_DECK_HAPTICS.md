# Steam Deck button haptic feedback investigation

Investigated December 6, 2026 for the source/Conda PyCab Qt application.

## Feasibility

Yes: there is an existing pygame/SDL output API suitable for a brief button
confirmation pulse. Whether the installed controller device accepts that call
must still be verified on the physical Steam Deck in both launch modes.

- [pygame Joystick.rumble](https://www.pygame.org/docs/ref/joystick.html#pygame.joystick.Joystick.rumble)
  accepts two strengths from 0 to 1 and a duration in milliseconds. It returns
  false when the selected device/backend does not support rumble.
- The [SDL2 Steam Deck HIDAPI driver](https://github.com/libsdl-org/SDL/blob/SDL2/src/joystick/hidapi/SDL_hidapi_steamdeck.c)
  implements joystick rumble with a Deck feature report and advertises rumble
  capability. Its trigger-rumble and arbitrary-effect methods are unsupported;
  use ordinary joystick rumble first.
- [Valve's Steam Input documentation](https://partner.steamgames.com/doc/api/isteaminput#TriggerVibration)
  also describes translating rumble into Deck haptics. The Steamworks API is an
  alternative integration, not a dependency currently used by PyCab.

This would provide tactile feedback through the device's haptics; it does not
add an actuator to each physical face button.

## Current application

PyCab already owns pygame joystick/controller handles in
`SteamDeckInputProvider`. It currently sends no rumble requests. Its separate
raw HID readers open device files read-only and only decode incoming input.
They cannot produce haptic feedback in their current form.

The first implementation should use the existing joystick handle's `rumble`
method, leaving the current input enumeration and mappings intact. Do not
change SDL HIDAPI hints automatically: selecting a different driver may change
which device or numbering the application sees. A working read-only HID input
path alone does not prove that its SDL device supports output.

## Physical capability check

Close PyCab and activate its Conda environment. Run this from the source
checkout in Konsole. It initializes pygame without opening a graphical window,
opens the SDL controller subsystem in the same order used for input, then asks
you which enumerated device to pulse. Save the script first so its prompt can
read the keyboard; running it with `python -` consumes standard input and makes
`input()` fail with EOF. It sends no PyTrain/layout commands.

```sh
cat > /tmp/pycab-rumble-check.py <<'PY'
import importlib
import os
import time

os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS'] = '1'
import pygame

pygame.display.init()
pygame.joystick.init()
controllers = []
joysticks = []
try:
    controller_api = importlib.import_module('pygame._sdl2.controller')
    controller_api.init()
    for index in range(pygame.joystick.get_count()):
        if controller_api.is_controller(index):
            controllers.append(controller_api.Controller(index))
        joystick = pygame.joystick.Joystick(index)
        joysticks.append(joystick)
        print(index, joystick.get_name(), joystick.get_guid())
    print('pygame:', pygame.version.ver, 'SDL:', pygame.get_sdl_version())
    if joysticks:
        selected = int(input('Device number for one short pulse: '))
        joystick = joysticks[selected]
        pygame.event.pump()
        print('Rumble accepted:', joystick.rumble(0.15, 0.15, 40))
        time.sleep(0.1)
        joystick.stop_rumble()
    else:
        print('No SDL joystick is available.')
finally:
    for joystick in joysticks:
        joystick.stop_rumble()
        joystick.quit()
    for controller in controllers:
        controller.quit()
    pygame.quit()
PY
python /tmp/pycab-rumble-check.py
```

Record the device name, GUID, pygame/SDL versions, returned boolean, and whether
you actually felt a pulse. A true return is API acceptance, not proof of a
perceptible pulse. If a 40 ms low-strength pulse is imperceptible, test a modest
increase while retaining a short finite duration. Repeat in Gaming Mode with
the diagnostic launched as a Non-Steam entry and the same Steam Input setting
as PyCab. If output is unsupported, investigate the installed SDL/device route
before changing application input settings.

## Suggested button-feedback behavior

After the capability check, add an optional, short pulse on an accepted button
press, including D-pad and rear paddles. Start around 20–40 ms with a low
strength, adjustable after physical testing. Provide an Off setting.

Generate feedback once for the accepted press or chord, not for each repeated
horn/volume command or polling tick. Avoid feedback for ignored/disabled input;
confirm maintenance actions only through their existing hold guard. Do not
pulse continuously while a stick or trackpad is moving. A blocked button should
not feel like a successfully executed layout command.

Unsupported hardware or an output error should disable feedback for that
device without interrupting input or GUI operation. Stop feedback during
shutdown and device removal. The manual acceptance check should verify no
perceptible delay in control dispatch, no duplicate pulses, working Off, and
unchanged input mappings in Desktop and Gaming Mode.

No application haptic output was enabled during this investigation. Native Mac
Qt tests cannot validate the Deck actuators or its installed SDL output path.
