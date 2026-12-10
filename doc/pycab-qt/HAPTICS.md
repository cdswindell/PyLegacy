# Local button haptics

Button Haptics is enabled by default. Turn it off under **Manage PyTrain →
Local Feedback → Button Haptics**. The choice is saved on this device and shared
by its cab panes; it never changes a server or another client's preferences.

A left mouse, trackpad, stylus, or touchscreen action on an enabled on-screen
button requests one brief pulse when its gesture is accepted. Press-activated
actions acknowledge before navigation can remove the key; release-activated
keys and native buttons acknowledge accepted release, and hold actions
acknowledge when the hold fires. Held repeats, keyboard activation, and
programmatic activation add no pulse. Each completed press of a double tap has
its own feedback. Drags canceled before activation stay silent. Disabled buttons
and blank areas remain silent. Engine/Train/Accessory roster entries and Switch/Route rows also
pulse on each accepted tap; they remain silent when a drag cancels the gesture.
Row double-tap/hold rules and nested action-key exclusions are preserved. Active
target cards and train-linked car selections use the same accepted-tap feedback.
Haptics acknowledge an interaction, not command delivery or a train's physical
response.

Coverage includes on-screen text and icon buttons, keyboards and numeric keypads, tabs, checkboxes, combo controls and their choices, roster entries, active targets, and linked-car tiles. A physical keyboard key remains distinct from an on-screen keyboard key: physical Space/Return/Enter activation stays silent. Ordinary physical Deck buttons and joystick commands also stay silent; the quilling-trackpad movement described below is the explicit level-feedback exception.

Restart the application after pulling this update so the GUI and output helper
use the same message protocol; toggling the preference does not upgrade an
already running Qt process.

## Discrete movement and level gain

These are requested feedback levels, not measured actuator output. A software render cannot verify sound, force, pad selection on a device, or perceptual spacing.

Horn, Momentum, and the other discrete cab sliders tick only when a pointer
drag reaches another integer value. The native State Value slider follows the
same rule. Programmatic values, received state, keyboard changes, controller
echoes, release, and cancellation do not generate these ticks.

Spring-return relative sliders acknowledge nonzero dragged steps with gain
increasing by distance from neutral. For the −5…+5 controls, magnitudes 1…5
request −11, −7, −3, +1, and +5 dB respectively; both directions use the same
mapping, and zero is silent. Physical Deck trackpads acknowledge distinct
quilling positions using 16 requested gains across levels 0…15, from −15 to
+5 dB. Trackpad provenance is carried separately from command identity, so
joystick/trigger actions mapped to the same command do not impersonate pad
movement. The source pad is selected for native output; idle horn-repeat ticks
produce no additional feedback.

Level requests are capped at 20 per second per pad/output channel. Faster
changes can be dropped; no timer keeps pulsing after movement ends. These
requests retain the finite native Click waveform, intensity 3, with signed gain
as the amplitude control. Ordinary button clicks retain their existing +5 dB
request. The current [SDL/Valve packet definition](https://github.com/libsdl-org/SDL/blob/SDL2/src/joystick/hidapi/steam/controller_structs.h)
declares a signed gain and warns that positive gain can clip or be limited.
This establishes a control field, not linear perceived strength or a guarantee
that all 16 requests will feel different on a particular Deck.

The SDL fallback scales finite rumble amplitude, without treating its low/high
frequency channels as left/right pad selectors. macOS AppKit exposes only the
generic pattern used here, so it cannot reproduce the Deck's fine gain steps.
Physical confirmation of pad selection and perceived level spacing remains
necessary; no persistent controller settings are changed.

## Hardware

On a Linux Steam Deck install (`PYTRAIN_PLATFORM=steamdeck`), the helper first
requests a finite native `0xEA` Click on both trackpads, with waveform intensity
3 and signed gain +5 dB. The previous default was a single `0x8F` impulse lasting
2,000 microseconds at +6 dB. These are different firmware commands: the old
impulse's +6 dB did not increase the gain of the earlier zero-gain Click trials.
The new Click uses the keyboard's High waveform with additional amplitude gain.
Its physical prominence and exact match to the keyboard remain device tests.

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
The new +5 dB Click has not yet been physically compared on that Deck.

On macOS, when no SDL controller accepts rumble, AppKit's native generic Force
Touch pattern is requested immediately. AppKit chooses the performer using the
current input device, accessibility settings, and user preferences. A compatible
trackpad must be touched for its feedback to be felt. There is no added PyObjC
or platform package dependency. Pi touchscreens and ordinary mice without a
haptic actuator cannot vibrate; their buttons continue to work normally.

## Implementation and responsiveness

`ButtonHaptics.qml` shares one-shot acceptance state. FunctionButton (and thus
CabButton, dialog skins, keyboards, and keypads) calls it from the existing
pointer lifecycle before accepted command callbacks. Native Qt buttons and tabs
use passive pointer ownership plus accepted release/click/hold signals; native
checkboxes and combo choices retain their own input and appearance. The helper
does not grab input exclusively or dispatch commands. `TapHaptics.qml` observes the
existing roster TapHandler signals and honors their nested-control exclusions.
Controller-generated Admin pointer events suppress feedback so physical-button
operation does not accidentally produce screen-press pulses.

The QObject preference/press service in `haptics.py` merges duplicate notifications
within 30 ms and submits feedback without waiting for device I/O. A daemon output
thread forwards timestamps, optional signed gain, and pad selection to an output-only helper process. Native rumble calls
can hold Python's interpreter lock, so a GUI-process worker thread alone would
not isolate that cost. The helper never opens a train connection or routes input.
Queues are bounded to three pending messages for the two pads and shared output;
a 150 ms freshness limit discards stale feedback, and EOF discards all pending messages.
Turning haptics off cancels pending output and restarts a quiet capability
monitor so supported hardware can still expose the setting. Headless Qt runs
never start it. Cleanup is best effort, with no GUI-thread join or process wait.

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

All haptic diagnostics use DEBUG, including device discovery, helper startup,
first received/forwarded requests, accepted or rejected output, and cleanup
failures. Start PyCab with `-debug` to see them. At launch, the output helper
inherits the parent's debug mode through its internal `--debug` flag; helper
messages go to the launcher's stderr log. The Pygame startup banner is unchanged.
These messages identify where a request stops without logging every press.
Periodic faulthandler thread dumps from an earlier startup-debug wrapper are not
haptic device results.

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

SDL's side comment conflicts with actual Deck implementations. The
[current InputPlumber Deck report](https://github.com/ShadowBlip/InputPlumber/blob/dbcd6c06918037f3ad406fb6e9aded4c194f7e58/src/drivers/steam_deck/hid_report.rs)
and the captured Deck implementation agree: raw `0xEA` sides are 0 left, 1 right,
2 both. Rechecked December 9 against InputPlumber's October 21, 2026 revision,
`PackedTriggerHapticPulse` uses `PadSide` with those exact values. Its separate
`TriggerSide` explicitly documents that `0x8F` reverses left/right. Physical
input pad 0 therefore maps to `0xEA` side 0, and pad 1 to side 1; the legacy
pulse numbering is not reused. The former selector-3 comparison samples were
unsupported and have been removed. Public Steam Input enums are not the raw
Deck report layout.

Run this output-only comparison after pulling:

```bash
bash scripts/deck-haptics.sh effects
```

Hold the Deck normally with fingers off both trackpads and compare each sample
with a key on Steam's touchscreen keyboard. It now takes about 12 seconds:

| Sample | Request |
| --- | --- |
| A | Previous legacy pulse: 2 ms, +6 dB |
| B | Tick, explicit intensity 3, raw selector 2 |
| C | Click, explicit intensity 3, raw selector 2 |
| D | Click, explicit intensity 4, raw selector 2 |

All firmware-effect comparisons use gain 0, the measured 13-byte command prefix,
and zero tone/modulation/script fields. The same identity-validated descriptor
and failure/cleanup path is used. Each sample is announced two seconds before
sending it, with a one-second gap afterward. A successful write confirms only
report submission. Report the strongest letter and whether it approaches the
keyboard's click. These are the earlier zero-gain waveform trials; use the
`clicks` comparison below to test the new app default. No GUI gestures, horn
bindings, train commands, or global Steam settings change.

The physical A–G result on December 8 was that only A, C, and D were noticeable,
and all three were minimal. B and the selector-3 samples E–G were not felt.
Selector 3's unsupported value explains E–G's silence. B used a different Tick
waveform; its silence does not identify a malformed report. A/C/D's weak physical
response remains an observation, not a measured amplitude limit. The original
firmware-click comparison did not achieve the desired keyboard-like feedback.

## Finite pulse-burst comparison, December 8, 2026

This retained diagnostic increases the duration of a brief pattern while keeping the
same peak gain. [Valve's repeated-pulse documentation](https://partner.steamgames.com/doc/api/isteaminput?language=english#Legacy_TriggerRepeatedHapticPulse)
explicitly supports Steam Deck, explains that repetition improves noticeability,
and identifies on/off timing as a way to change the sensation. The
[Linux driver wire format](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-steam.c#L698-L738)
provides unsigned 16-bit on-time, off-time, and repeat-count fields in the same
`0x8F` command used by the previous app default. Its documented gain limit remains +6 dB.
The diagnostic uses smaller limits: at most 2 ms on, 4 ms off, five repeats, and
30 ms including a final rest. Each pattern is one output report executed by
firmware, with no host-side output loop or persistent controller setting.

```bash
bash scripts/deck-haptics.sh bursts
```

Hold the Deck normally with fingers off both trackpads. The four samples take
about 12 seconds, including the announced countdowns and gaps:

| Sample | Request, all at +6 dB | Conservative maximum time |
| --- | --- | --- |
| A | Previous legacy pulse: 2 ms once | 2 ms |
| B | Three 2 ms pulses, 2 ms gaps | 12 ms |
| C | Five 2 ms pulses, 2 ms gaps | 20 ms |
| D | Five 2 ms pulses, 4 ms gaps | 30 ms |

Report which letter is most noticeable. The app now uses the separate +5 dB
Click described below. A longer pattern can change the sensation;
it is not a promise of greater peak force or an exact Steam keyboard click.
The diagnostic initializes no SDL controller, reads no input, and sends no train
commands. The existing descriptor identity, failure, retry, and cleanup paths
still apply.

The earlier explanation of the keyboard's audio guard was incorrect. The current
[touchscreen handler](https://github.com/SteamTracking/SteamTracking/blob/34e0b2c437ed804a4bed8afb0a0f3d60aa7b45ff/ClientExtracted/steamui/virtualkeyboard.js#L2046)
always requests haptics, but its separate Typing sound is skipped on SteamOS.
The imported guard is used as `bSteamOS` in the
[current UI bundle](https://github.com/SteamTracking/SteamTracking/blob/34e0b2c437ed804a4bed8afb0a0f3d60aa7b45ff/ClientExtracted/steamui/ui.js#L170029).
It is not a non-VR check. This source does not justify attributing the Deck's
touchscreen-keyboard click to speaker audio; the user's pad-localized observation
is consistent with mechanical haptic sound.

A [July 10, 2026 Linux driver patch](https://lore-kernel.gnuweeb.org/linux-input/20260710022741.B56271F000E9@smtp.kernel.org/T/)
reports that repeated rumble packets can reset the Deck's haptic pattern. The
native app path sends no SDL rumble when its HID report succeeds. In
[SDL 2.32.10's update loop](https://github.com/libsdl-org/SDL/blob/release-2.32.10/src/joystick/SDL_joystick.c#L2025-L2073),
rumble expiry/resending requires an earlier SDL rumble request. Ordinary polling
therefore is not evidence of a continuous stop-rumble interruption. Other
software's output has not been captured, so interference is not ruled out.

## Native Click gain change, December 9, 2026

Current source provides a concrete amplitude control in addition to waveform
selection:

- [Steam's current keyboard presets](https://github.com/SteamTracking/SteamTracking/blob/34e0b2c437ed804a4bed8afb0a0f3d60aa7b45ff/ClientExtracted/steamui/ui.js#L299254)
  use Click intensity 4 / −5 dB for Medium and intensity 3 / −3 dB for High.
  A larger intensity number therefore does not mean greater amplitude. The
  [same build's keyboard custom controls](https://github.com/SteamTracking/SteamTracking/blob/34e0b2c437ed804a4bed8afb0a0f3d60aa7b45ff/ClientExtracted/steamui/ui.js#L306788)
  distinguish waveform selection from amplitude gain, with a −5 to +5 dB range.
  The tracked client update is commit `34e0b2c437ed804a4bed8afb0a0f3d60aa7b45ff`,
  published December 9, 2026 at 02:16 UTC.
- [SDL's Deck protocol definition](https://github.com/libsdl-org/SDL/blob/0000a4b07a9cf42ec8327bc2a5e466253a432b49/src/joystick/hidapi/steam/controller_structs.h#L106)
  defines a signed gain for `0xEA` and allows positive gain with firmware limiting.
  The Click command is a self-contained firmware effect; tone duration,
  modulation, sweep, and script fields are unnecessary.
- [InputPlumber's Deck layout](https://github.com/ShadowBlip/InputPlumber/blob/400d42c39fef529f5608fc16525f17314f74429d/src/drivers/steam_deck/hid_report.rs#L840)
  confirms command, side, intensity, signed gain, and the 13-byte payload length.
  [Deck-as-controller's captured implementation](https://github.com/jmedina21/deck-as-controller/blob/236b0b55534cc05c53497b5fa14aad096be8bb70/py_modules/sdcd/deck.py#L134)
  independently uses that layout and trims the unused fields for ordinary effects.
- [HandheldCompanion's actual Deck button-haptic path](https://github.com/Valkirie/HandheldCompanion/blob/047ce1b6b649e2b057c0eceaecca5cef6415cd0d/HandheldCompanion/Controllers/Steam/NeptuneController.cs#L461)
  chooses Strong/Click and signed +5 for High. This supports the gain choice;
  its unverified C# packet padding is not used as the wire-format reference.

The new app request is a 65-byte HID feature report beginning
`00 ea 0d 02 02 03 05`, followed by zeros. It selects both Deck pads, Click,
waveform 3, and +5 dB. All optional fields stay zero; no continuous effect or
controller setting is requested. The identity checks, capability gating, helper
process, failure fallback, and cleanup are unchanged.

Run the output-only comparison in Konsole:

```bash
bash scripts/deck-haptics.sh clicks
```

| Sample | Request |
| --- | --- |
| A | Previous legacy `0x8F` pulse: 2 ms, +6 dB |
| B | `0xEA` Click waveform 3, both pads, gain 0 dB |
| C | New app default: same Click waveform, gain +5 dB |

Each sample follows a two-second announcement and a one-second gap, taking about
nine seconds total. Hold the Deck normally with fingers off both trackpads and
report whether C is clearly noticeable. This command initializes no SDL input,
opens no GUI or train connection, changes no settings, and needs no `sudo`.
After pulling, restart the app or turn Button Haptics off and on before testing
on-screen keys.

The source verifies a supported request and amplitude control, not a guarantee
of perceived force. The earlier zero-gain Click trials were weak on this Deck;
the +5 dB variant needs physical confirmation. If C remains weak, a filtered
capture of Steam's actual keyboard output and relevant haptic settings is the
next diagnostic, rather than raising gain beyond this supported range or copying
unexplained packet bytes from other projects.


## State-value sliders

Momentum, Train Brake, Effort, RPM, and Speed Limit share the cab-style value grip and dark trough. Distinct dragged steps request the existing click effect; repeated motion within one step, programmatic value changes, and release are silent. Deck joystick stepping requests the same per-step feedback. Support and the user's Button Haptics setting still gate output.

These editors retain the chosen absolute value after release. They do not adopt the relative throttle's spring-return or increasing-strength behavior. Set applies a Brake/Effort/RPM/Speed Limit draft; Close/X cancels it. Momentum applies only through its Low/Medium/High choices.
