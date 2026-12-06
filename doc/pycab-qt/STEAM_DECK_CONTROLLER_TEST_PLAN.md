# Steam Deck controller verification and manual test plan

Updated December 6, 2026 after fixing the December 5 audit findings. Application:
**PyCab Qt**, branch `qt-ui-rearchitecture` (controller fixes following
`07c320e02`). This is the source/Conda installation, not the legacy Tk GUI or
Flatpak launcher. Record the actual pulled commit when running the plan.

## Start here: a short check

After pulling the committed fixes and restarting PyCab, select a stationary
engine and use these seven checks.
The detailed tables below are reference material for later testing.

1. **Admin:** swipe the body, then scroll using that pane's vertical joystick.
   Try a swipe starting on a button; it must not run a maintenance action.
2. **Roster:** press Menu to open it. Use Up/Down to navigate and A to select.
   From the cab, Menu opens the roster and a second Menu returns to the cab.
3. **Joystick preview:** hold Up gently. The number should progress without
   skipping units. The locomotive should wait while the stick is held.
4. **Release and reverse:** select a modest target such as 17, then let the
   stick center. The engine must receive 17, not the intermediate reported
   speed. Immediately move Down; the target must decrease from 17 and take
   effect on release without a long pause. Check TMCC and Legacy when available.
   Confirm TARGET stays inside the thumb, directly above the number.
5. **Finger drag:** verify the throttle still drags and commits normally.
6. **Smoke, on Controls:** Right raises/on and Left lowers/off. TMCC sends
   `SMOKE_ON`/`SMOKE_OFF`; Legacy selects the next level from current reported
   Off/Low/Medium/High. In a roster, Right selects the entry instead.
7. **All Stop:** press once from the cab, then with Search/Sort or Help open.
   It must act on the first press. Repeat while holding a throttle gesture;
   releasing that gesture must not restart the engine. Center the stick before
   beginning a fresh gesture. Also check the L1 + R1 emergency-stop chord.

Report the step number, Engine/Train ID and control type, and what differed.
You do not need to finish every detailed case before reporting a problem.

## Verification status

The bundled profile is the assignment authority:
`src/pytrain/gui/controller/steam_deck_default.json`. The physical labels come
from `control_labels.py`; input decoding and semantic routing come from
`steam_deck_input.py`. Qt behavior additionally depends on
`src/pytrain_ui/qt/deck.py` and `qml/CabWorkspace.qml`.

Software verification cannot certify the physical Deck, Steam Input setup, HID
permissions, or commands reaching actual locomotives and LCS hardware. Run the
manual cases below on the device. Use **Pass / Fail / Not available** for results;
record unavailable equipment rather than treating it as a pass.

The seven audit gaps are fixed in software. The regression checks use real Qt
components and mocked hardware command sends; physical acceptance remains open.

| ID | Fixed behavior | Regression coverage |
| --- | --- | --- |
| G1 | Search/Sort and other recognized overlays block underlying navigation, confirmation, and operations. | Both panes and all five roster scopes reject D-pad, A/Y, triggers, and direct navigation/confirmation while Search/Sort is open. |
| G2 | Address keypads and search touch keyboards report modal state. X closes the top overlay first. | Nested keypad/keyboard closes without dismissing Search/Sort; a second X closes Search/Sort. Standalone keypads also close with X. |
| G3 | A or D-pad Right operates the highlighted switch (Thru) or route (Fire); Y sets a highlighted switch Out and does nothing on Route. | Actual Switch/Route operation-controller calls are checked on each pane. Sticks and D-pad Up/Down remain roster navigation controls. |
| G4 | Sensor Track stepping visibly previews the pending Sequence without sending a command, and brings it into view. | Real Sensor Track metadata, visible selected key, list position, and absence of writes are checked. |
| G5 | Sensor Track revert writes the sequence preceding the most recent select, once. Leaving a Sensor Track clears its pending selection and undo history. | Multiple selects followed by X restore the previous applied value; repeating X does not write again. Leaving/reopening clears pending state. Touch selection also resets controller history. |
| G6 | Controller help names physical buttons, triggers, trackpads, rear paddles, all chords, and context-dependent behavior. | Every bundled physical button/chord and the roster/accessory help sections are checked. Loaded-profile assignment labels are generated from the shared label helpers. |
| G7 | BPC2/ASC2 trigger commands act immediately on squeeze; release adds no command. Engine/Train short/long-trigger behavior stays intact. | Real LCS metadata and the input provider's actual trigger callback verify On/Off timing in both panes. |

An additional regression verifies that changing the highlighted accessory does
not cancel a held joystick scroll. Previously the highlight's key was mistaken
for a change of operating target.

## Setup and result record

1. Close PyCab before updating. In Konsole:

   ```sh
   cd "$HOME/dev/PyLegacy-Qt"
   git pull --ff-only
   git branch --show-current
   git rev-parse --short HEAD
   source "$HOME/miniforge3/etc/profile.d/conda.sh"
   conda activate "$HOME/Applications/PyTrain/env"
   PYTRAIN_PLATFORM=steamdeck pycab-qt -client -deck
   ```

2. Start with Admin scrolling cases **M07–M09** before the longer operating
   checks. Record the commit, SteamOS version, Desktop or Gaming Mode, Steam Input
   setting, launch method, PyTrain server, and any custom controller profile.
   This plan assumes the bundled profile, with no `--controller-profile` override.
3. Select two different stationary locomotives, one per pane. Note their TMCC
   IDs and control types. Use a roster with enough entries to scroll.
4. First complete navigation and button identification. Test movement on a clear
   section of track at low speed. Keep the on-screen ALL STOP reachable.
5. Repeat the short acceptance run in Gaming Mode using the Non-Steam entry.
   Keep Steam Input disabled for this direct-controller setup. A difference
   between launch modes is a result to record, not an application pass.

Record each case as:

| Case | Mode | Pane / scope / TMCC ID | Result | Observed behavior / log time |
| --- | --- | --- | --- | --- |
| Example: E04 | Desktop | Right / Engine / 2 | Pass | Horn repeats while held; stops on release |

## Complete default assignment chart

“Focused” means the pane with the bright outer frame. Touching a pane, View,
L3, and R3 change focus. Sticks and trackpads remain tied to their own pane,
regardless of focus. The initial focus is the right pane.

### Engine and Train Controls screens

Repeat each engine case in Train scope; verify the command uses the Train ID
rather than a previously selected engine ID. For unsupported locomotive features,
record Not available and verify the UI remains responsive.

| Case | Physical control | Target | Expected result |
| --- | --- | --- | --- |
| E01 | A | Focused | Automatic sequence control: an approximately 3.1-second burst of AUX1 Option One commands, not one burst per poll for as long as A is held. |
| E02 | B | Focused | Bell command once per press; no continuous repeat while held. |
| E03 | X | Focused | Reset immediately, repeating about every 100 ms while held. With a recognized popup open, closes it instead. |
| E04 | Y | Focused | Horn immediately, repeating about every 100 ms while held; release stops further requests. |
| E05 | L1 | Focused | Rear coupler once per press. |
| E06 | R1 | Focused | Front coupler once per press; it becomes a jump modifier in a roster. |
| E07 | L2, short squeeze/release | Focused | Immediate shutdown on release before 0.75 seconds. |
| E08 | L2, hold longer than 0.75 seconds | Focused | Delayed shutdown once when the threshold is reached; release adds no immediate shutdown. Falls back to immediate where delayed is unsupported. |
| E09 | R2, short squeeze/release | Focused | Immediate startup on release before 0.75 seconds. |
| E10 | R2, hold longer than 0.75 seconds | Focused | Delayed startup once at the threshold; release adds no immediate startup. Falls back to immediate where delayed is unsupported. |
| E11 | D-pad Up / Down | Focused | Boost / brake immediately, repeating about every 100 ms while held; release stops repeats. |
| E12 | D-pad Left / Right | Focused | Smoke down / up once per press. Legacy steps available levels; non-Legacy uses off/on. |
| E13 | R4, upper right rear paddle | Focused | Volume up immediately, repeating about every 200 ms while held. |
| E14 | L4, upper left rear paddle | Focused | Volume down immediately, repeating about every 200 ms while held. |
| E15 | R5, lower right rear paddle | Focused | Tower chatter once per press. |
| E16 | L5, lower left rear paddle | Focused | Engineer chatter once per press. |
| E17 | Left stick Up / Down | Left pane | Increase / decrease the left target's requested speed. More deflection changes it faster. Returning to center settles the request. |
| E18 | Right stick Up / Down | Right pane | Same behavior for the right target, even when the left pane has focus. |
| E19 | Left / right stick Left / Right | Its own pane | Request Reverse / Forward near 75% travel. One request per deflection; return near center to rearm. Test stationary first. |
| E20 | Left / right trackpad, touch and slide downward | Its own pane | Quilling horn intensity increases toward the bottom; top is off/soft. Lifting the last finger stops requests. Non-Legacy horn support may be less expressive. |

In Steam Deck mode and its Mac Deck preview, both slider thumbs are 25% shorter
than the preceding version: throttle 59 to 44.25 logical pixels, secondary 58 to
43.5. Their widths and full-lane pointer interaction stay intact. Pi and normal
Mac profiles retain their existing thumb heights. Verify drag/release at the
center and both ends of each slider.

Stick dead zone is 15%, with hysteresis. Default Qt Deck joystick updates use
its approximately 20 ms polling cadence, capped at one visible speed unit per
update. The range-scaled rate gives TMCC (31 steps) and Legacy (199 steps) roughly
the same 5.5-second full-deflection travel time. Partial deflection is slower.

While held, the joystick updates a visible local preview and sends no speed
target. Centering/releasing sends the final absolute-speed target once, without a new
software ramp or ownership claim. A recent unacknowledged selection seeds the
next gesture before a lagging local ramp; otherwise it starts from an active
local ramp or current speed rather than a stale database target. A short
TMCC tap should change approximately zero or one unit, rather than six.

These defaults apply to PyCab Qt on the Deck. An explicit custom controller
profile keeps its configured commit policy. The shared legacy GUI policy and
Pi/normal Mac interaction are unchanged. Finger dragging remains unchanged.

### Navigation, global actions, and reserved controls

| Case | Physical control | Expected result |
| --- | --- | --- |
| N01 | View (two rectangles) | Toggle focus left/right; do not change the selected locomotive. |
| N02 | L3 / R3, individual stick clicks | Focus left / right respectively. |
| N03 | Menu (three lines) | Open the focused scope's roster. Press again in an unobstructed Engine/Train roster to return to its retained cab; Accessory returns to its retained operating accessory when available. An open panel closes through the unsaved-edit flow first. Switch/Route remains in its roster because it has no separate operating page. |
| N04 | L1 + R1 | Global HALT regardless of focused scope, help, roster, or popup. Release/repress to rearm. Verify both targets stop, not just the focused one. |
| N05 | L3 + R3 | Toggle controller help. D-pad Up/Down scrolls help; X closes it. Engine/accessory controls must not operate hardware while help is open. HALT remains available. |
| N06 | Steam | No PyCab assignment; Steam/system behavior depends on launch mode. |
| N07 | Quick Access (…) | No PyCab assignment; reserved for Steam's Quick Settings. |
| N08 | Trackpad clicks | No dedicated PyCab button assignment. Pad contact still invokes the analog pad behavior. |
| N09 | Hardware volume buttons / Power | System controls, not PyCab bindings. The rear-paddle volume assignments affect the locomotive. |

Chord handling suppresses the individual action of the button that completes
the chord. It does not undo an action already emitted by the first button.
Test L1/R1 in both press orders; note any coupler action preceding HALT. For
L3+R3, a first-click focus change can precede help opening.

### All five rosters

Run these cases in Engine, Train, Switch, Accessory, and Route, on each pane.
Use two different selected rows so misrouting is obvious.

| Case | Action | Expected result / current limitation |
| --- | --- | --- |
| R01 | D-pad Up/Down, tap | Move the focused roster highlight by one row; bright blue border follows the row and remains visible. No layout command just from navigation. |
| R02 | Hold D-pad Up/Down, then release | After 0.5 seconds, repeat selection movement about every 0.2 seconds; stop on release. Clamp at the first/last entry. |
| R03 | Hold R1, press D-pad Up / Down | Jump to first / last entry without confirming it. R1 does not uncouple anything in a roster. |
| R04 | Left/right vertical stick | Navigate that stick's own roster, independent of focus; larger deflection scrolls faster. Horizontal/diagonal motion must not change locomotive direction. |
| R05 | Left/right trackpad vertical stroke | Navigate that pad's own roster; no horn. Lift and repeat strokes, including reversal. |
| R06 | A or D-pad Right | Engine/Train opens the highlighted target's cab; Accessory opens its controls. Switch sets the highlighted row Thru; Route fires it. Switch/Route stays in its roster. |
| R07 | D-pad Left or Menu again | Engine/Train returns to its retained cab when available. Accessory returns to its retained operating accessory when available. Switch/Route has no separate operating page to return to. |
| R08 | Open Search/Sort, operate sticks and D-pad | No underlying roster movement, confirmation, or operation. Repeat with A, Right, Y, triggers, and sticks. Search/Sort stays open; X closes it. |
| R09 | Open address keypad; press X | Close the keypad without resetting, selecting, or operating a target. If Search/Sort is underneath, leave it open. A second X closes Search/Sort. Repeat with the touch keyboard. |
| R10 | Open Options or title menu; try A, D-pad, sticks, triggers | No operation or navigation behind the overlay. X should dismiss through the panel-exit flow. Test unsaved edits with Keep Editing and Discard separately. |
| R11 | Change scope or focus while holding a scrolling control | No stale movement in the newly shown pane/scope. Return to neutral before starting another gesture. |
| R12 | Empty roster / one row / filtered roster / live rename or refresh | Clamp selection, retain a visible valid highlight, and confirm the highlighted displayed target rather than a stale row. |

Joystick Left/Right is intentionally ignored while navigating a roster.
**A or D-pad Right confirms the highlighted entry**; joystick Right does not.
Menu is a separate roster/cab toggle as described in N03.

There are no dedicated hardware keys for changing scope, opening Search/Sort,
entering text, or changing the sort order. Use the visible controls for those.

### Switch and Route operations

On the Qt roster, A or D-pad Right sets a switch Thru or fires a route. Y sets
a switch Out and does nothing on Route. L2/R2 set Switch Thru/Out, and either
trigger fires a Route. These are one-shot operations. Sticks and D-pad Up/Down
remain navigation controls; they never throw or fire hardware just by moving
the highlight.

| Case | Qt roster action | Expected result |
| --- | --- | --- |
| O01 | Highlight a switch; squeeze L2 | Thru on that highlighted switch, once per squeeze. |
| O02 | Highlight a switch; squeeze R2 | Out on that highlighted switch, once per squeeze. |
| O03 | Highlight a route; squeeze L2, then R2 | Each squeeze fires that route once. No repeated firing during a hold. |
| O04 | Press A / Y, then navigate with sticks | Switch: A = Thru, Y = Out. Route: A = Fire, Y = no operation. Sticks navigate; holding an operation key does not repeat the hardware operation. |
| O05 | Repeat with Search/Sort, Options, and route/switch editors open | No hardware operation behind a panel. Verify server/device state, not just tile color. |

### Accessory operating panels

Run after leaving the accessory roster and opening a specific device. Controls
not assigned in a device context must not affect a previously selected engine.

| Case | Device and controls | Expected result / limitation |
| --- | --- | --- |
| A01 | Generic TMCC accessory: L1/R1 | Rear/front coupler commands to this accessory. |
| A02 | Generic TMCC accessory: vertical stick | Relative speed in the supported -5 to +5 range. |
| A03 | Generic TMCC accessory: horizontal stick | Toggle direction once per deflection in either direction; neutral rearms. |
| A04 | Generic TMCC accessory: D-pad Up/Down | Boost/brake with repeats while held. Unassigned face keys must not operate the retained engine. |
| A05 | BPC2 track power: R2 or D-pad Right; L2 or Left | On; Off. Both triggers act immediately on squeeze. Hold past 0.75 seconds, then release: neither hold nor release adds a duplicate command. D-pad actions are immediate. |
| A06 | BPC2 horizontal stick Right/Left | On/Off once per deflection. Vertical stick has no operating assignment. |
| A07 | ASC2: BPC2 controls plus A, D-pad Up, vertical stick | On/Off as above; the extra controls hold the momentary output while held/deflected. Release, focus/scope change, or input loss releases the held output. |
| A08 | Sensor Track: D-pad Up/Down | Visibly step a pending Sequence choice without writing it; scroll the chosen option into view. Clamp at both ends. |
| A09 | Sensor Track: A or D-pad Right | Write the pending choice once. Verify the actual Sensor Track state refreshes. |
| A10 | Sensor Track: X or D-pad Left | Restore the sequence preceding the most recent select, once. Repeat X/Left: no additional write. Before any select, cancel the pending preview without writing. |
| A11 | Sensor Track: change devices after stepping | Pending choice and undo history clear. No selection from one Sensor Track may leak into another, including after leaving and reopening the same track. A touch selection clears the hardware preview too. |
| A12 | AMC2 or another unsupported device type | No dedicated motor/light gamepad bindings; use its touch controls. Hard controls must not drive the old engine. |
| A13 | Any accessory: Menu, then D-pad and A | Open its roster; navigation and confirmation belong to the roster, not the device underneath. |

### Manage PyTrain chords

Open Manage PyTrain using the title menu. Select the intended maintenance scope
(Local for the first check). These chords press the existing guarded buttons;
they do not bypass their enabled state or approximately three-second hold.
Run completion tests only when you intend to perform the named maintenance
operation; do Quit, Reboot, and Shutdown last.

| Case | Chord, held together | Expected result |
| --- | --- | --- |
| M01 | L1 + X | Quit hold-progress begins; releasing early cancels. Completing the hold requests Quit. |
| M02 | L1 + Y | Update hold-progress begins; early release cancels. Completing it requests Update. |
| M03 | L1 + B | Reboot hold-progress begins; early release cancels. Completing it requests Reboot. |
| M04 | L1 + A | Shutdown hold-progress begins; early release cancels. Completing it requests Shutdown. |
| M05 | Any maintenance chord outside Manage | No maintenance action. A first button may already perform its normal action; test with stationary equipment. |
| M06 | Begin a maintenance hold; change focus or lose application focus | Hold cancels and cannot complete later in the background. |
| M07 | Swipe the Admin body up/down with a finger, starting on blank space and on buttons | The body scrolls to all controls; swiping across buttons must not run maintenance or start a lasting hold. Header, ALL STOP, and Close remain reachable. Repeat after using a mouse or hardware chord. |
| M08 | Move each vertical stick while Admin is open | Its own pane scrolls continuously; reverse travel scrolls back. Neutral stops scrolling. The other pane remains still. No engine or maintenance command is sent by scrolling. |
| M09 | Stroke each trackpad while Admin is open, then lift | Its own pane scrolls; lifting stops further scroll input. No horn or maintenance action. |


Use L1 first for maintenance chords so a face button does not fire its normal
command before the chord forms. Test both early release and full hold. On a
disabled maintenance action, the chord must not run it.

## Release, mode-change, and recovery checks

- **F01:** Hold Y, volume, Boost, or Brake; release. Further commands stop.
  Repeat while switching focus, opening help, opening a roster, and opening an editor.
- **F02:** Deflect each stick, return to neutral, and wait two seconds. No drift
  or delayed command should appear. Test both axes and diagonals.
- **F03:** Open Steam/system overlays during a held action. Application focus
  loss cancels repeats and held outputs. After return, neutral/release then
  press again; there should be no stale action.
- **F04:** Suspend/resume and relaunch. Verify all hard controls return. A
  disconnect cancellation stops *new input requests*; it is not a global HALT
  and does not promise to stop a locomotive already ramping.
- **F05:** Repeat View, L3/R3, Menu, A, D-pad, all four rear paddles, triggers,
  HALT, and help in both Desktop/Konsole and Gaming Mode. Record missing,
  duplicated, delayed, or differently numbered controls.
- **F06:** With an unsaved draft, attempt controller navigation away. Keep Editing
  retains the draft; Discard exits. The controller must not operate hardware
  behind the confirmation dialog.

## Identifying a missing physical button

Close PyCab, activate its Conda environment, and run the diagnostic from the
source directory:

```sh
python -u scripts/deckinfo.py 2>&1 | tee "$HOME/Applications/PyTrain/deckinfo.log"
```

Press one control at a time, including all four rear paddles; exercise the
triggers and D-pad, then stop with Ctrl+C. The diagnostic opens the SDL
controller subsystem in the same way as PyTrain and also reports raw HID input.
Its **joystick** indices correspond to this profile; SDL game-controller enum
numbers are a different numbering scheme. Preserve the log and note the control
and time of each missing/duplicate event. Run separately from PyCab so the probe
does not compete for input. This script is a live event loop, not a pass/fail test.

## Acceptance and software evidence

Accept Engine/Train controls only after every available E/N case passes on the
physical device, repeats stop correctly, pane isolation holds, and HALT works in
every tested context. Accept accessory types independently. Run the repaired G1–G7
cases on the physical device before marking overall controller behavior complete. A passing software suite
alone does not establish physical acceptance.

December 6 software verification passed:

- Full unit suite: 11,207 passed, 35 skipped, 54 native scenarios deselected;
  two existing pytest fixture warnings.
- Controller suite: 1,206 passed (included in the full unit count).
- Full native Qt suite: 54 passed, 583 non-native scenarios deselected (254 seconds).
- The final expanded button scenario was rerun and passed after adding the
  sustained accessory-scrolling assertion.
- Ruff formatting and patch whitespace checks passed.
- PyCharm inspections of `tests/ui/test_qt_deck.py` were clean, including warnings
  and weak warnings. Test names, comments, and assertions were reviewed for
  American English.

No physical Deck or layout hardware was operated by these automated checks.

Button-press haptics were investigated separately; see
[Steam Deck haptic feedback](STEAM_DECK_HAPTICS.md). Haptics are not enabled by
these controller fixes. Physical rumble support must be checked on the installed
Deck SDL device before enabling application feedback.

### Admin scrolling follow-up

The December 6 follow-up adds Deck-only mouse-style drag handling alongside
Admin's existing touch scroller. The normal Pi/Mac scroller remains unchanged.
The controller adapter routes each pane's vertical stick and trackpad to its
Admin scroller while continuing to block layout commands. A native regression
checks both input styles, drags beginning on buttons, continuous/reverse joystick
scrolling, trackpad scrolling, pane isolation, neutral release, and absence of
maintenance operations. The Admin-only follow-up passed 55 native scenarios and all 11,207 unit tests.
Menu toggle and Deck thumb-height checks also passed. Joystick preview/rate/release and smoke routing are included in the final
verification below.

### Smoke command follow-up

The Qt Deck command bridge now uses the same smoke-step action as the visible
keys: TMCC sends `SMOKE_ON`/`SMOKE_OFF`, while Legacy chooses the next explicit
smoke-level command from its current reported value. The native regression
checks both directions at every Legacy level, including clamping, and TMCC
On/Off. This does not change roster Right-confirm behavior.

## Final morning-fix verification

All 11,207 unit tests passed (35 skipped; 56 native scenarios deselected). The
full native suite passed all 56 scenarios. The four affected Deck scenarios were
then rerun against the final source and all passed, including the single-unit
throttle progression, release-only command, current-speed seeding, both smoke
directions, Menu toggle, thumb/profile sizing, and Admin touch/mouse/analog
scrolling checks. Ruff formatting, patch whitespace checks, and PyCharm
inspections of the final test file (including warnings and weak warnings) were
clean. Hardware validation starts with the short checks at the top.

## Release/stop verification, December 6

All 11,207 unit tests passed (35 skipped; 57 native scenarios deselected), and
all 57 native Qt scenarios passed. Ruff formatting and patch whitespace checks
passed. PyCharm inspections of the changed test file were clean, including
warnings and weak warnings. The complete Deck test file ran in the native suite.
The haptic diagnostic now saves its script before running so the interactive
device prompt has standard input available. No application haptics are enabled.
Physical Deck joystick, stop, and haptic acceptance remains outstanding.
