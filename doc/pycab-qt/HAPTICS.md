# Local button haptics

Button Haptics is enabled by default. Turn it off under **Manage PyTrain →
Local Feedback → Button Haptics**. The choice is saved on this device and shared
by its cab panes; it never changes a server or another client's preferences.

A left mouse, trackpad, stylus, or touchscreen press on an enabled on-screen
button requests one light pulse. Release, held repeats, keyboard activation,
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

The output helper uses the first SDL controller that accepts rumble, including
the built-in Deck controller when exposed by its current Steam/SDL driver. It
requests 180 ms at 70% strength on both channels for a Steam Deck install
(`PYTRAIN_PLATFORM=steamdeck`). Other platforms keep 20 ms at 25% strength.
The stronger Deck setting is a candidate adjustment after the user felt only
one of the two diagnostic pulses; screen-press acceptance is still pending.
Unsupported devices are skipped;
hotplug removal/reconnection refreshes the handles. SDL updates continue so
finite pulses expire even when no further buttons are pressed. Existing Steam
controller/haptics settings remain in control; the app does not change them.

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
output, queue limits, EOF, stale requests, controller selection/hotplug, Mac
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
