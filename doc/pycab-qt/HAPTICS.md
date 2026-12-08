# Local button haptics

Button Haptics is enabled by default. Turn it off under **Manage PyTrain →
Local Feedback → Button Haptics**. The choice is saved on this device and shared
by its cab panes; it never changes a server or another client's preferences.

A left mouse, trackpad, stylus, or touchscreen press on an enabled on-screen
button requests one brief pulse. Release, held repeats, keyboard activation,
programmatic activation, and ordinary physical Deck/controller input add no
pulse. Each completed press of a double tap has its own feedback. A press that
becomes a scroll can have its initial pulse, but scrolling produces no further
feedback and retains command cancellation. Disabled buttons and blank areas
remain silent. Engine/Train/Accessory roster entries and Switch/Route rows also
pulse on each accepted tap; they remain silent when a drag cancels the gesture.
Row double-tap/hold rules and nested action-key exclusions are preserved. Active
target cards and train-linked car selections use the same accepted-tap feedback.
Haptics acknowledge an interaction, not command delivery or a train's physical
response.

## Hardware

On a Linux Steam Deck install (`PYTRAIN_PLATFORM=steamdeck`), the helper first
requests a native single impulse on both trackpads: 2,000 microseconds at +6 dB.
This uses the pulse format documented in the
[Linux hid-steam driver](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-steam.c),
including its documented gain limit. It aims for a sharper click than generic
rumble. This is not a claim to reproduce Steam's exact keyboard waveform.

The endpoint must match Valve's Deck vendor/product IDs and USB gamepad interface
2. Its identity is checked again after opening. The helper writes only finite
haptic feature reports; it does not read input, grab the controller, change its
settings, or change trackpad/horn bindings. Missing permissions or a disconnected
endpoint fall back to SDL, with rescans throttled to once every two seconds.

SDL uses the first controller that accepts rumble. Its Deck fallback now requests
180 ms at 100% strength on both channels. Other platforms keep 20 ms at 25%.
Unsupported devices are skipped; hotplug refreshes handles, and SDL updates keep
finite rumble expiry running. The app does not change Steam settings. The native
HID request uses the app's local toggle and per-pulse gain; it does not promise to
follow Steam's per-game rumble strength setting.

The user confirmed that the previous 70% Deck rumble was faint and localized to
the pads. Steam's touchscreen keyboard produces a sharper audible pad click.
The user also confirmed that the 2 ms / +6 dB native pulse is fainter than the
keyboard click, and changing Steam's Medium setting to High made no difference.
The native success log identifies `/dev/hidraw3` with the intended pulse
parameters. This rules out the old SDL profile as the explanation for that
specific result, but does not certify the physical waveform or effective gain.

On macOS, when no SDL controller accepts rumble, AppKit's native generic Force
Touch pattern is requested immediately. AppKit chooses the performer using the
current input device, accessibility settings, and user preferences. A compatible
trackpad must be touched for its feedback to be felt. There is no added PyObjC
or platform package dependency. Pi touchscreens and ordinary mice without a
haptic actuator cannot vibrate; their buttons continue to work normally.

## Implementation and responsiveness

`ButtonHaptics.qml` is one shared passive PointHandler attached to FunctionButton
(and thus CabButton) and the remaining native Qt button/tab components. It does
not grab input exclusively, dispatch commands, or implement gestures. The shared
FunctionButton command path remains unchanged. `TapHaptics.qml` observes the
existing roster TapHandler signals and honors their nested-control exclusions.
Controller-generated Admin pointer events suppress feedback so physical-button
operation does not accidentally produce screen-press pulses.

The QObject preference/press service in `haptics.py` merges duplicate notifications
within 30 ms and submits feedback without waiting for device I/O. A daemon output
thread forwards timestamps to an output-only helper process. Native rumble calls
can hold Python's interpreter lock, so a GUI-process worker thread alone would
not isolate that cost. The helper never opens a train connection or routes input.
Bounded queues and a 150 ms freshness limit discard accumulated/stale feedback.
Turning haptics off stops the helper and pending output; headless Qt runs never
start it. Cleanup is best effort, with no GUI-thread join or process wait.

The regression tests cover preference persistence, failures, shutdown with blocked
output, queue limits, EOF, stale requests, native pulse bytes/endpoint validation,
disconnect/retry/cleanup, native-to-SDL fallback, controller selection/hotplug, Mac
fallback, and real mouse/touch button gestures. Test output is injected so the
native suite never activates hardware. Physical strength/readability/feel still
requires device testing; successful API calls cannot certify perceived feedback.

## Design guidance

There is no universal requirement to vibrate for every physical button. For this
cab, physical controls retain their own tactile click, while screen presses get
brief additional feedback. Task outcomes or warnings could use controller haptics
in a separate future design. Avoid continuous buzzing during throttle ramps or
100 ms Reset/Horn repeats. Apple's guidance recommends consistent, short,
optional haptics and avoiding overuse:

- [Apple: Playing haptics](https://developer.apple.com/design/human-interface-guidelines/playing-haptics)
- [Apple: NSHapticFeedbackManager](https://developer.apple.com/documentation/appkit/nshapticfeedbackmanager)
- [Pygame: Joystick rumble](https://www.pygame.org/docs/ref/joystick.html#pygame.joystick.Joystick.rumble)
- [Qt: Passive PointHandler](https://doc.qt.io/qt-6/qml-qtquick-pointhandler.html)

## Diagnosing absent feedback

On the Deck, from the checkout in Konsole, run `bash scripts/deck-haptics.sh`.
It uses the app environment at `~/Applications/PyTrain/env` and prints SDL's
version, device names/GUIDs, and whether each finite rumble request was accepted.
Hold the Deck and compare the ordinary 20 ms / 25% pulse with a diagnostic
180 ms / 70% pulse. Report the printed results and which pulse was felt. The
app can stay open; the diagnostic starts no GUI or train connection. Set
`PYTRAIN_PYTHON` to use a different interpreter if needed.

The helper now logs its discovered devices, first received request, and first
accepted or rejected SDL result. Parent launch/forwarding messages use PyTrain's
normal logging; helper messages go to the launcher's stderr log. These identify
where a request stops without logging every press. Periodic faulthandler thread
dumps from an earlier startup-debug wrapper are not haptic device results.

Successful SDL calls do not clear earlier error strings. The probe and backend
now clear the old message before rumble and report an SDL error only when the
request fails. An accepted request accompanied by an old `/dev/input/event17`
message is not evidence that the rumble failed. See
[SDL_GetError](https://wiki.libsdl.org/SDL2/SDL_GetError).

After pulling the native-pulse update, restart the app or turn Button Haptics off
and on to reload its helper. Try an on-screen key while holding the Deck normally,
with fingers off both trackpads. For an output-only comparison in Konsole, run:

```bash
bash scripts/deck-haptics.sh native
```

It announces a 1,200-microsecond / 0 dB native tap, then a stronger
2,000-microsecond / +6 dB tap. Each follows a two-second countdown. It sends no
train commands and never requires touching a trackpad. Report which tap was
heard/felt. The helper's first native success log includes its endpoint and pulse
parameters; unavailable endpoints log the SDL fallback reason.


## Research and firmware-effect comparison, December 8, 2026

Current sources distinguish effect type, explicit intensity, and gain:

- [Valve's Steam Input API](https://partner.steamgames.com/doc/api/isteaminput?l=english#TriggerSimpleHapticEvent)
  documents a dedicated haptic event with separate intensity and gain. Its gain
  is limited to 0 dB and combined with the user's strength preference. The same
  page distinguishes traditional rumble. These are public Steam Input API rules,
  not a guarantee that direct raw HID commands follow Steam's settings.
- [SDL's current protocol definitions](https://github.com/libsdl-org/SDL/blob/SDL2/src/joystick/hidapi/steam/controller_structs.h)
  define firmware tick and click effects and separate intensity presets. The
  native comparison uses these self-contained effects with no tone, script,
  sweep, or continuous-duration parameters.
- [Deck-as-controller PR 12](https://github.com/jmedina21/deck-as-controller/pull/12),
  created October 4 and merged October 6, 2026, reports capturing native Steam
  traffic on a Deck. Its author found that changing tick gain did not produce
  distinct strengths, while explicit intensity levels 1 and 3 did. Its raw
  command uses a 13-byte payload and zero gain. This is a recent third-party
  hardware observation, not Valve's guarantee or proof of the keyboard waveform.

There is a concrete protocol uncertainty: SDL's header describes raw side values
1/2/3 for left/right/both, while that Deck capture reports 0/1/2. The public Steam
Input location enum also uses 1/2/3, but cannot settle the raw Deck firmware
mapping. The comparison labels raw selectors 2 and 3 explicitly and tests each.
No claim that either selector reaches both pads is made until device testing.

Run this output-only comparison after pulling:

```bash
bash scripts/deck-haptics.sh effects
```

Hold the Deck normally with fingers off both trackpads and compare each sample
with a key on Steam's touchscreen keyboard. It takes about 21 seconds:

| Sample | Request |
| --- | --- |
| A | Current app pulse: 2 ms, +6 dB |
| B | Tick, explicit intensity 3, raw selector 2 |
| C | Click, explicit intensity 3, raw selector 2 |
| D | Click, explicit intensity 4, raw selector 2 |
| E | Tick, explicit intensity 3, raw selector 3 |
| F | Click, explicit intensity 3, raw selector 3 |
| G | Click, explicit intensity 4, raw selector 3 |

All firmware-effect comparisons use gain 0, the measured 13-byte command prefix,
and zero tone/modulation/script fields. The same identity-validated descriptor
and failure/cleanup path is used. Each sample is announced two seconds before
sending it, with a one-second gap afterward. A successful write confirms only
report submission. Report the strongest letter and whether it approaches the
keyboard's click. The app's normal on-screen pulse remains A pending the result;
no GUI gestures, horn bindings, train commands, or global Steam settings change.
