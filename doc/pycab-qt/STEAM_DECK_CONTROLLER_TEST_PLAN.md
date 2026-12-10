# Steam Deck controller verification and manual test plan

Updated December 9, 2026 for the consolidated input/delivery behavior, profile-driven Help, editor conflict protection, current roster actions, fixed LCS module chooser, and the ee421f25a relative-control, Info, footer, and feedback refinements. Application: **PyCab Qt**, branch `qt-ui-rearchitecture`. This plan covers the source/Conda installation. Record the actual pulled commit and controller profile when running it.

The current acceptance instructions appear above **Historical verification notes**. The dated notes below that heading preserve earlier device reports and superseded implementations; use the current instructions and loaded Controls & Bindings guide for today's assignments.

## Start here: a short check

After pulling the committed changes and restarting PyCab, select a stationary
engine and run key-feedback step 8 before using the joystick. The user reported
Reset freezing input before any throttle use. Then continue with the joystick
and panel checks below.
The detailed tables below are reference material for later testing.

1. **Joystick while held:** from a stationary engine, hold Up steadily. The
   selected number should increase smoothly, and the engine should begin moving
   while the stick is still held (after roughly 0.35 seconds of steady deflection).
   Keep holding through several ramp updates; on Legacy, pass the previously
   reported 19, 24, and 50 points when within your normal operating range. TARGET
   must keep moving without needing a pause or a fresh gesture. Hold Down and
   confirm deceleration starts before release too.
2. **Release and reverse:** select a modest target such as 17, then let the
   stick center. The ramp must finish at 17, not its intermediate speed.
   Immediately move Down; selection should decrease from 17 and the ramp should
   respond without a long pause. Repeat with TMCC and Legacy when available.
   Repeat center/restart gestures and reverse immediately after each release.
   TARGET must keep the final selection visible while delivery is delayed and
   restart from that selection. TARGET stays inside the thumb above the number.
3. **Reset and All Stop:** compare their press/release behavior with Bell and
   Smoke in each pane. Reset uses the shared key lifecycle and ordinary background command delivery. All Stop must remain pressable with a popup displayed on Pi, Mac, and Deck and sends system HALT; also check L1 + R1. It cancels queued ordinary requests and active held inputs across panes. Keep a stick held through HALT: release it to neutral before a new deliberate gesture can issue another command. Confirm the current selected target and record actual engine behavior.
4. **Info choices:** open an Engine/Train choice field. Up/Down highlights,
   A/Right confirms; B, X, or Left cancels without applying the highlighted choice. A in an ordinary Save editor must activate Save when A has no specialized action. Route Builder retains A=Thru. Check the same controls in each pane.
5. **LCS configuration:** Up/Down highlights a row, Right marks, Left restores
   the previous choice, A invokes the displayed Next/Configure action, and B goes back. A must preserve the selected setting when the controller highlight is on a different unmarked option. The first page shows all five types, the selected module warning, and Cancel/My Modules/Next without scrolling. Confirm BPC2's warning is readable. Stick/trackpad must not pan that first page; My Modules, details, Options, and Review still scroll if needed, with the footer visible. Configure uses the existing programming/readback flow; use a module you intend to configure.
6. **Route Builder:** in Add to Route, Up/Down highlights candidates, A/Right
   adds the highlighted one, Y clears the selection highlight, and B/X/Left
   cancels back to the builder without adding it. Stick/trackpad scrolls candidates and the builder
   component list. Search and its keyboard must retain input priority.
7. **Other controls:** confirm Admin swipe/stick scrolling, Engine/Train Menu roster/cab toggling, accessory Menu Options return, and finger throttle behavior remain intact. Smoke Left lowers/off
   and Right raises/on; Legacy Smoke Up at High cycles to Low, matching the old
   GUI. TMCC still sends SMOKE_ON/SMOKE_OFF.


8. **Key feedback and response:** press/release Reset. Its face must release
   when your finger lifts, even if the engine response takes longer. Compare
   its response with Bell and the coupler keys. All Stop must visibly depress
   while pressed and release immediately, including with a popup displayed.
   Popup drafts stay open. Reset/Bell/Smoke retain normal ordering. All Stop must invalidate commands queued before it; after releasing held inputs, a new deliberate command must work.
9. **Scope and car state:** on Pi, Mac, and Deck, a scope key changes scope on
   the first completed release. Double-tap still opens its keypad and hold
   retains the shortcut. Select a
   standalone passenger car: its throttle is visibly gray and the +/- keys are
   disabled. Selecting an engine restores touch dragging. Check this appearance
   in Pi, PyCab/Mac, and Deck profiles.

10. **Admin chords:** in each pane, open Admin and verify L1+X Quit,
    L1+A Shutdown, L1+B Reboot, and L1+Y Update. These invoke real system actions;
    run each only when you intend that action. First release before three seconds
    and confirm cancellation. Holding through three seconds must run only the
    selected command. Check cancellation on disconnect, switching panes, and
    leaving Admin. No engine action may leak through either chord edge.

11. **Roster filters and scrollbars:** explicitly check Train with a short type-tab/list result, then restore an overflowing Train roster. Repeat in Engine, Switch, Route, and Accessory. A fitting list must hide its vertical scrollbar and release the gutter; overflowing rows remain fully inside their viewport. Check a roster that fits and one that overflows. Space for the scrollbar appears only for overflow. Highlight a middle row, then change category. If that entry is absent, the first visible row becomes highlighted. A/Right, X/Left, B Hold, and Y Edit must act only on the visible highlighted entry; an empty category must have no stale target. Repeat under live feedback and after returning from Options.
12. **Panel defaults:** in each pane, edit a State Info field, Switch identity, and a numeric value. A uses the enabled Save/Apply action; X uses Cancel; B uses Back. Confirm B cancels an Info choice or Route picker without applying its highlight. Y clears the Route picker highlight. A nested keyboard/keypad takes priority over its parent. Route Builder A stays Thru, Info choices A stays Select, Route picker A stays Add, and LCS A stays Next/Configure.
13. **LCS from a port:** highlight an LCS-backed Accessory or Switch entry and press LCS…. Verify the selected port resolves to the whole owning module at its base ID. If more than one module owns the address, choose from the matching modules. No unrelated module is silently selected.
14. **Draft conflicts:** keep an unsaved Info/Switch/Route draft open and change that record from another client. The draft stays, and only externally changed editable fields turn red. Save/Clear must not overwrite it. Keep Editing retains the draft; Reload uses the latest values. Deletion/replacement uses Reopen. Ordinary speed/direction updates must not conflict. Repeat in both panes; the other pane remains usable.

15. **Relative keys and trough:** on a CAB-1 engine, generic TMCC accessory, and Smoke Fluid Loader, tap −/+ in both directions. Try one, two, and four quick same-direction taps followed by a hold; after 150 ms the held magnitude should follow the streak, capped at five. Pause over 750 ms or change direction and verify the streak restarts. Keep holding while moving inside the key, then leave it: repetition stops and the thumb centers. Press/hold and drag the trough at nonzero values; release must center immediately and stop repetition without a RELATIVE_SPEED 0 packet. Repeat with Pi/Deck touch and mouse. On Deck, test joystick-first then finger takeover and an idle stick during the finger hold.
16. **Info, LCS, and footer fit:** open Engine and Train Info in both Deck panes from Controls and from a roster. Fields fill the available width; tabs and artwork stay at the Controls top edge. Keep State Info non-scrolling. Open Momentum, Speed Limit, and a touch keyboard: heading and footer stay reachable without clipping. Scroll a long LCS page with a finger; its controller highlight stays on the chosen control inside the viewport. Check the displayed road number matches the accessory badge, and late module discovery fills untouched settings without replacing a draft. Use B and Menu from every AMC2 tab and confirm the expected Back/Options return.
17. **On-screen feedback:** restart the app after updating. With Button Haptics enabled on supported hardware, accept buttons, icon-only keys, tabs, checkboxes, combo choices, and touch-keyboard/keypad keys. Each accepted gesture requests one pulse; a canceled drag, disabled key, held repeat, physical keyboard action, or ordinary physical controller button adds none. Turn the local setting off and repeat. Check / immediately left of Space and , immediately right on both Pi and Deck, plus complete Front/Rear/Shutdown captions and smaller upper-right decorators.
18. **Quantized feedback:** drag Horn/Momentum/State Value through integer steps, then within one step. Only distinct dragged steps request ticks. Relative ±1…±5 requests grow by distance from center; neutral and release are silent. On Deck, move each quilling trackpad through its levels and stop moving: feedback must not continue on a timer. Record left/right pad selection and perceived differences across the 16 requested gains. Faster movement may drop requests at the 20-per-second channel cap; do not require every intermediate gain to feel distinct. Pi screens without actuators and the Mac generic fallback cannot establish Deck level spacing.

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
| G3 | A/Right sets the highlighted switch Thru or aligns the highlighted route. X/Left sets a switch Out. Y opens the highlighted Switch/Route editor. | Real operation-controller and editor calls are checked in both panes; sticks and D-pad Up/Down navigate. |
| G4 | Sensor Track stepping visibly previews the pending Sequence without sending a command, and brings it into view. | Real Sensor Track metadata, visible selected key, list position, and absence of writes are checked. |
| G5 | Sensor Track previews remain separate from applied state; cancel returns to the roster without committing the preview. | Applying uses the explicit selection path; cancel/back and leaving the track clear its pending preview and history. |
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

2. Run the short checks above before the longer operating tables. Record the commit, SteamOS version, Desktop or Gaming Mode, Steam Input setting, launch method, PyTrain server, and any custom controller profile.
   This plan assumes the bundled profile, with no `-controller-profile` override.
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

Stick dead zone is 15%, with hysteresis. The Qt Deck joystick preserves the
legacy profile's 36-speed-step-per-second rate at full deflection; partial
travel is slower. Its preview updates every approximately 20 ms and is capped
at one visible unit per update to avoid skipped target values.

The default dwell policy sends a software-ramp target after approximately
0.35 seconds of steady stick deflection and refreshes it while held. The engine
therefore accelerates/decelerates before release. Centering sends the final
selected target to the same ramp. A recent unacknowledged selection seeds the
next gesture before lagging feedback. The software ramp handles physical speed
progression; its internal step size need not equal the preview's one-unit steps.

These defaults apply to PyCab Qt on the Deck. An explicit custom controller
profile keeps its configured commit policy. The shared legacy GUI policy and
Pi/normal Mac interaction are unchanged. Finger dragging remains unchanged.

### Navigation, global actions, and reserved controls

| Case | Physical control | Expected result |
| --- | --- | --- |
| N01 | View (two rectangles) | Toggle focus left/right; do not change the selected locomotive. |
| N02 | L3 / R3, individual stick clicks | Focus left / right respectively; another click of the already-focused pane opens contextual Help. |
| N03 | Menu (three lines) | Toggle the Engine/Train roster and its retained cab. On Switch, Route, or Accessory rosters, toggle Options and the previous filter (All if none is retained). From an operating accessory, open Options over its roster. Menu or B closes Options and restores the same accessory tab; Options opened from a roster returns to that roster. Navigation and operations behind Options stay blocked. Guard unsaved drafts before leaving an editor. |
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
| R06 | A or D-pad Right | Engine/Train opens the highlighted cab. Ordinary Accessory opens its controls; BPC2/ASC2 sends On. Switch sends Thru; Route aligns. Operating roster actions leave the roster visible. |
| R07 | Back/Options controls | Engine/Train Back returns to its retained cab when available. Menu toggles Options on Switch/Route/Accessory rosters and restores the previous filter. Switch X/Left means Out; BPC2/ASC2 X/Left means Off. |
| R08 | Open Search/Sort, operate sticks and D-pad | No underlying roster movement, confirmation, or operation. Repeat with A, Right, Y, triggers, and sticks. Search/Sort stays open; X closes it. |
| R09 | Open address keypad; press X | Close the keypad without resetting, selecting, or operating a target. If Search/Sort is underneath, leave it open. A second X closes Search/Sort. Repeat with the touch keyboard. |
| R10 | Open Options or title menu; try A, D-pad, sticks, triggers | No operation or navigation behind the overlay. X should dismiss through the panel-exit flow. Test unsaved edits with Keep Editing and Discard separately. |
| R11 | Change scope or focus while holding a scrolling control | No stale movement in the newly shown pane/scope. Return to neutral before starting another gesture. |
| R12 | Empty roster / one row / filtered roster / live rename or refresh | Keep a valid visible highlight. If category selection hides the old entry, highlight the first visible entry. Empty categories have no target. Confirm/operate/edit must never use an entry hidden by the filter. |
| R13 | Highlight an ASC2 port; send On/Off/Hold repeatedly while feedback arrives | Keep the same address, highlight, and viewport position. Reordering retains identity; removing the entry clears selection. |
| R14 | Y on Switch, Route, ordinary TMCC Accessory, and relay rows | Open the corresponding existing editor. Ordinary TMCC Save stays on its Info tab. No duplicate row-body operation. |

Joystick Left/Right is intentionally ignored while navigating a roster.
**A or D-pad Right confirms the highlighted entry**; joystick Right does not.
Menu is a separate roster/cab toggle as described in N03.

There are no dedicated hardware keys for changing scope, opening Search/Sort,
entering text, or changing the sort order. Use the visible controls for those.

### Switch and Route operations

On the Qt roster, A or D-pad Right sets a switch Thru or aligns a route. X or D-pad Left sets a switch Out. Y opens the highlighted Switch or Route editor. L2/R2 set Switch Thru/Out, and either trigger aligns a Route. These are one-shot operations. Sticks and D-pad Up/Down
remain navigation controls; they never throw or fire hardware just by moving
the highlight.

| Case | Qt roster action | Expected result |
| --- | --- | --- |
| O01 | Highlight a switch; squeeze L2 | Thru on that highlighted switch, once per squeeze. |
| O02 | Highlight a switch; squeeze R2 | Out on that highlighted switch, once per squeeze. |
| O03 | Highlight a route; squeeze L2, then R2 | Each squeeze fires that route once. No repeated firing during a hold. |
| O04 | Press A / X / Y, then navigate with sticks | Switch: A = Thru, X = Out, Y = Edit. Route: A = Align, Y = Edit. Sticks navigate; holding an operation key does not repeat it. |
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
| A07 | ASC2 operating controls versus roster controls | The operating page retains its device bindings. In the roster, A/Right = On, X/Left = Off, B = supported Hold, and Y = Edit. The Hold key is visibly selected/depressed and the tile previews On; release raises the key and previews Off. A held release retains its original pane/address if focus or highlight changes; disconnect releases the original output once. |
| A08 | Sensor Track: D-pad Up/Down | Visibly step a pending Sequence choice without writing it; scroll the chosen option into view. Clamp at both ends. |
| A09 | Sensor Track: A or D-pad Right | Apply the pending choice once and return to the roster. Verify the actual Sensor Track state refreshes. |
| A10 | Sensor Track: X or D-pad Left; B | Cancel and return to the roster without changing the previously applied option. B uses Back. No engine command may leak through. |
| A11 | Sensor Track: change devices after stepping | Pending choice and undo history clear. No selection from one Sensor Track may leak into another, including after leaving and reopening the same track. A touch selection clears the hardware preview too. |
| A12 | AMC2 or another unsupported device type | No dedicated motor/light gamepad bindings; use its touch controls. AMC2 B uses Back and Menu uses Options with the existing tab return. Hard controls must not drive the old engine. |
| A13 | Any accessory operating tab: Menu, then D-pad, A, triggers, Menu or B | Open Options over the accessory roster. Navigation and operations behind Options stay blocked. Menu or B closes Options and restores the previous accessory and tab; repeat from Controls, ACC, Info, and AMC2 Motors/Lights/Info. |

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

The current source verification is recorded in the [handoff](STEAM_DECK_HANDOFF.md) and [consolidation review](QT_CONSOLIDATION_REVIEW.md). Software captures use sample data and intercepted command delivery; they do not establish physical-device acceptance. The [user manual](README.md) shows the current Pi and Deck interface. [Local button haptics](HAPTICS.md) describes the enabled local feedback setting and remaining hardware feel checks.

## Historical verification notes

The notes below document earlier fixes, test runs, and user reports. Their assignments and implementation descriptions may be superseded by the current instructions above.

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

## Restored legacy controller behavior

The current Deck default is the shared legacy dwell policy, replacing the
previous release-only/direct-speed workaround. Existing custom profiles retain
their chosen policy. Reset/direction/stop invalidate joystick intent without
replacing the live state subscription. Info choice lists, LCS configuration,
and Route Builder candidates now expose the existing router's modal contracts.
The native Deck scenarios exercise these paths in both panes. The real-ramp
regression verifies motion before release, final settling, immediate reversal,
and cancellation; ordinary finger and Pi/Mac behavior remains separate.

## Restored-controller verification, December 6

All 11,207 unit tests passed (35 skipped; 58 native scenarios deselected).
All 58 native Qt scenarios passed. All six Deck scenarios were rerun against
the final source and passed, including real ramp acceleration/deceleration
while held, final settling, immediate reversal, cancellation after preview
feedback, preserved state subscriptions, and modal navigation in both panes.
Ruff formatting, patch whitespace checks, and PyCharm inspections of the final
modified test file (including warnings and weak warnings) passed. Physical
Deck acceptance remains necessary; begin with the short joystick checks.

## December 7 sustained-hold follow-up

The Deck adapter preserves held intent through its own completed ramp's pending
claim release. It waits for the core ownership guard to clear before sending
the newest target. Final release settles at the selection; HALT/reset/navigation
cancel deferred commands. A real foreign claim still cancels the gesture and
requires neutral before rearming. The old GUI command route, dwell timing, and
ramp behavior remain the reference; Qt's smoother preview cadence is retained.

### Key responsiveness follow-up

Deck engine-command socket waits run off the UI thread, following the old GUI's
queued-send model. HALT has an independent lane and drops older queued ordinary
requests. The key face follows pointer/keyboard state without a post-action
flash. Intercepted All Stop presses have explicit press/release feedback. Deck
scope single taps navigate immediately; double-tap/hold keypad shortcuts remain.
Normal Pi/Mac scope timing and transport dispatch are unchanged. Disabled car
throttle appearance and immediate key-face release apply across profiles.

## December 7 final verification

All 11,209 unit tests passed (35 skipped; 61 native scenarios deselected).
All 61 native Qt scenarios passed, including sustained real-time holds,
delayed local claim release, foreign takeover, deferred-settle cancellation,
passenger-car throttle disabling across profiles, and blocked-server key/scope
responsiveness with independent HALT and visible press/release feedback.
The mouse/touch scroll-button scenarios verify immediate visual release while
retaining delayed tap, double-tap, hold, repeat, and scroll-cancellation actions.
Ruff formatting and patch whitespace checks passed. PyCharm inspections of
all three changed/new test files were clean, including warnings and weak
warnings. Physical Deck confirmation of this build remains necessary.

The user confirmed that All Stop's existing visual feedback worked on Pi/Mac,
while the missing feedback was on Deck. The explicit feedback covers the Deck
interception path; the normal Pi/Mac button handler remains in use.


## December 8 verification

All 11,214 unit tests passed (35 skipped; 62 native scenarios deselected).
All 62 native Qt scenarios passed against the final source. The release/stop
scenario also passed five consecutive isolated runs after its background Base 3
refresh isolation and cleanup ordering were corrected. Both modified test files
passed PyCharm inspections, including warnings and weak warnings. Ruff formatting
and patch whitespace checks passed. The suites retain two existing fixture-order
warnings in unrelated tests. Physical Deck confirmation remains outstanding.


## December 8 device feedback and requested simplification

Admin L1 chords are confirmed working on the physical Deck. The user reports
that Reset and throttle remain defective on build `f284f72a1`; prior native
passes do not establish device acceptance. At the user's request, Reset and
All Stop now use ordinary delivery alongside Bell and Smoke. Dedicated Deck
stop interception, forced press feedback, priority delivery, and extra
Reset/HALT cancellation have been removed. Earlier test cases that require
those special paths are superseded by this request. Begin with step 8 on a
fresh launch, before moving a throttle.


### Popup access clarification before the Codex update

The user requires All Stop to remain pressable even with a popup displayed.
This supersedes the preceding references to ordinary modal blocking for that
key. The shared QML control now presents the ordinary All Stop button above
popups on Pi, Mac, and Deck, while Reset and command delivery keep their normal
paths. Verify mouse/touch access, normal press/release appearance, and preserved
popup drafts in every profile. Work resumed after the Codex update; final verification is recorded below.


## Final verification after resuming, December 8

All 11,213 unit tests passed (35 skipped; 65 native scenarios deselected), and
all 65 native Qt scenarios passed against the final source. The suites retain
two existing fixture-order warnings in unrelated tests. Ruff formatting and
patch whitespace checks passed. PyCharm inspections, including warnings and
weak warnings, were clean for all four changed/new test files:
`test_qt_command_sender.py`, `test_qt_deck.py`,
`test_qt_gui_startup_window.py`, and `test_qt_list_scroll_bar.py`.

Native verification includes ordinary ordered Reset/Bell/Smoke/All Stop delivery,
All Stop access through popups in both panes and every scope on Pi/Mac/Deck,
Help, normal press/release feedback, preserved popup drafts, exactly one active
stop key per pane, original header dimensions/alignment through resizing and
scaled previews, immediate scope taps with double-tap/hold preserved, stable
roster gutters while switching visibility, and the retained Admin chord flow.
Populated Pi, Mac, and Deck preview renders were reviewed for stop-key placement.

These changes are complete for the authorized commit/push. The earlier Codex
update stopping-point notes are historical. No further software work remains
for the requested simplification, popup access, scope-tap timing, or scrollbar
correction. Physical confirmation of this build remains required. In particular,
the previously reported Deck throttle pauses and frozen Reset are not certified
fixed by these software checks. Admin L1 chords were already confirmed on-device.


## Shared button-input build, December 8

Reset and the other plain CabButton keys now inherit FunctionButton's input
implementation. CabButton retains only the existing plain appearance preset;
engine action keys such as Bell and Front/Rear Coupler already used
FunctionButton. See `BUTTON_INPUT.md` for the complete source inventory and
shared gesture behavior. Source-declaration counts do not count runtime keys.

On the physical Deck, start from a fresh cab before moving a throttle. Compare
Reset press/release feedback with Bell, Smoke, and Front/Rear Coupler; repeat
Reset several times and confirm touch and controller input remain responsive.
Hold Reset and verify a repeat about every 100 ms and the visible ↻ indicator;
release it and verify repetition stops immediately. The initial press should
apply normal RESET dependencies; subsequent repeats should send only RESET_ONLY.
A fresh press must apply normal RESET again. Check both onscreen and physical
controller Reset holds with TMCC1 and TMCC2 engines/trains. Then verify All Stop through
an open popup without losing its draft. Check momentary accessory Hold, repeating keys, LCS double-tap choices, and normal
hold actions. The key shapes, dimensions, fonts, scope gestures, and command
semantics should remain unchanged except the explicitly requested Reset repeat.
Check scope switching on release, double-tap and hold to keypad, and rapid
switching between different scope keys. Local regression passes do not establish
physical acceptance of the previously reported Reset lag or throttle pauses.


## Shared-input release verification, December 8

The final build passed all 11,222 unit tests and all 67 native Qt scenarios.
Ruff lint/format checks pass across 639 files, and PyCharm inspections are clean
for all three changed/new test files. Held Reset now sends RESET_ONLY after
its initial normal RESET for both command generations. The native regression
checks actual command selection, 100 ms cadence, visible repeat decoration,
and immediate release on Pi, Mac, and Deck profiles with mouse and touch.
Continue the physical checks above; native results do not certify device
acceptance of the earlier Reset freeze or throttle pauses.


## Reset feedback and transport investigation, December 8

The user reported that Reset froze/redrew late on Pi and Deck and also lagged
on Mac. Linux mouse behavior is untested; the user clarified that those devices
have no mice. They requested a fresh direct FunctionButton Reset, normal RESET
on press, and RESET_ONLY on hold, and asked whether state updates blocked Qt.

A real TCP/feedback probe reproduced two GUI-thread costs: unconditional state
notifications rebuilt QML controls for duplicate Reset feedback (20–36 ms per
callback), and single-pane command delivery waited for TCP acknowledgments on
the GUI thread. See [RESET_LATENCY.md](RESET_LATENCY.md) for before/after timing,
method, implementation, and regression coverage. Earlier send-mocked tests did
not exercise this feedback/transport interaction.

Reset now uses direct FunctionButton and the standard triggerAction path; its
dedicated Qt controller, command adapter, and command-port Reset methods are gone.
Normal RESET dependency expansion, 100 ms RESET_ONLY repeats, decoration, gestures,
and All Stop popup access remain. Ordinary Qt cab transport now runs in the
background sender in every display mode, with FIFO requests on Pi/Mac and
unchanged Deck throttle coalescing. Feedback bursts present the latest cab snapshot, duplicate views do
not notify, and configuration models no longer rebuild for speed/direction alone.
Live gauges, capability updates, and preview retirement remain covered.

On each physical platform, pull and restart, then press/release Reset repeatedly
before moving a throttle. Compare release/redraw and Bell/Smoke response while
Reset feedback arrives. Hold Reset, confirm 100 ms repeats and the indicator,
release, and confirm a fresh press sends full RESET again. Check All Stop with
an open popup. Physical acceptance is still pending; local measured improvement
does not certify the separate historical Deck throttle pauses.


Final software verification: all 11,228 unit tests passed (35 skipped), and all
69 native Qt scenarios passed. The two existing fixture-order warnings remain
in unrelated tests. Ruff lint and format checks pass across 640 Python files.
Fresh-index PyCharm inspections, including warnings and weak warnings, are clean
for all six modified test files. Actual TCP Reset cases passed again after the
final American English review. Native tests retain the existing geometry,
gestures, popup access, throttle speed-rate checks, and ownership assertions;
the sustained test now stays below TMCC1's speed ceiling and waits for actual
ramp completion/claim release. Physical Pi/Deck confirmation is still pending.


## Engine/Train keypad power actions, December 8

Double-tap an Engine or Train scope key and enter another known roster address.
Check centered On/Off icons with lower-bezel captions. Start Up is under Delete;
Shut Down is under Return. Close/Set have equal Close-sized widths, are centered
as a pair, and have a 72-pixel gap. Check that the complete panel fits the Deck
and its Mac preview. Switch/Route/Accessory keypads must not show power keys.

Short-press Start Up: send the ordinary immediate command to the entered target,
then close the keypad and open its Controls. Hold Start Up for one second: send
the held variant, keep the keypad until release, then open its Controls. Repeat
both gestures for Shut Down: send to the entered target and return to the
previously selected engine/train and its Controls. Verify no second command is
sent on release and no click reaches the controls below. Check both TMCC1 and
Legacy Engine/Train addresses; TMCC1 uses its existing immediate held fallback.
Check validation errors for unknown addresses, and retain Set programming,
Return selection, Delete/hold-to-clear, Close, and All Stop popup access.

Final keypad verification: all 11,248 unit tests and all 71 native Qt scenarios
passed. The suites retain two unrelated fixture-order warnings. Whole-repository
Ruff lint/format checks pass, and fresh-index PyCharm inspections are clean for
all three new/modified test files, including warnings and weak warnings. The
final 72-pixel footer gap and centered icon/bezel design are included. Physical
confirmation of the new keypad behavior remains a device acceptance check.


## Larger Deck artwork and aligned throttle, December 8

At native 1280 × 800, open populated Engine cabs in both panes with steam and
diesel artwork. Check the 76-pixel image band, six 70-pixel control rows, full
Aux bezel labels, and unchanged key widths. Aux text is two more font points
smaller than the previous release, four points below the original. Confirm
readability and accurate taps, holds, and repeated actions on the physical Deck.
The throttle panel top must align with the top of the Controls tab and retain
its previous bottom edge. Exercise the sliders over their full height. Check
Controls/Speed/Info navigation and Train scope. The explicit Mac Deck preview
must match; switching to Pi or ordinary Mac preview must restore the existing
image sizes, key geometry, fonts, and throttle placement.


## Optional local button feedback, December 8

On the physical Deck, enable Button Haptics under Manage PyTrain → Local Feedback.
Tap Bell, Reset, Aux, a scope key, a cab/roster tab, and a popup Close key. Expect
one short pulse on each press, with no second pulse on release. Hold Reset and
Horn: their command repeats must not become continuous vibration. Retain the
existing tap/hold/double-tap behavior, All Stop popup access, and scroll
cancellation. Drag over blank regions and press disabled controls: expect silence.
Physical buttons/sticks should retain their current behavior without extra
app-generated vibration. Steam may supply its own trackpad feedback independently.

Turn Button Haptics off, check silence, restart, and confirm the preference stays
off. Reenable it and confirm feedback resumes. Check hotplug with a rumble-capable
controller on another platform, and Mac Force Touch without an SDL controller.
An ordinary Pi touchscreen/mouse has no haptic actuator; unsupported output must
not delay commands or interfere with shutdown. See [HAPTICS.md](HAPTICS.md).

Accepted Engine/Train/Accessory roster taps and Switch/Route row taps also pulse.
Check mouse and touch, double-tap operation, and nested quick-action keys. Drag a
roster to scroll: the canceled row gesture must remain silent and send no command.

In each pane, focus Switch, Route, and Accessory and press physical Menu (☰).
Expect that pane's Options panel, with no command or app-generated vibration.
X closes it. Check Menu from Accessory controls, including unsaved-edit handling.
Menu must not replace an open editor or popup. Engine/Train retains its roster
switching behavior. X/Y/B assignments otherwise retain their existing meanings.

Open a new Route Builder, then edit an existing route. Add and Search/Sort must
both be disabled until the builder closes; controller/title shortcuts must not
open Search/Sort during the edit. After closing the builder, both keys must work.

Final verification: all 11,265 unit tests passed (35 skipped), and all 76 native
Qt scenarios passed. The same two unrelated fixture-order warnings remain. Ruff
lint and formatting checks pass across the repository. Fresh-index PyCharm
inspections are clean for both new test files, including warnings and weak
warnings. The actual Deck Manage-panel toggle was rendered and verified using
isolated preferences; native Mac feedback requests completed without API errors.
Physical Deck strength/feel and other actuators still require device acceptance.


## Accessory Back and Options return, December 8

In each Deck pane, open an Operating accessory and a generic TMCC accessory.
Press B: it must invoke the same Back action as the on-screen key and return
to the accessory roster. Check the existing unsaved-edit prompt separately with
Keep Editing and Discard. B must retain its existing role in Engine/Train, LCS
configuration, Sensor Track choices, and route pickers.

From each Operating tab (Controls, ACC when present, and Info), press Menu.
Options must open in that pane. Press Menu or B again: return to the same
accessory and the same tab. Repeat from TMCC Controls and Info. The on-screen
Options Close key and X must restore the same destination. Options opened from
the roster should close back to the roster. Changing scope while Options is
open must cancel the stored destination rather than reopening old controls.
No accessory command or extra physical-button haptic should be generated by
this navigation; the opposite pane must retain its selection and view.


## Shared stacked identities and Edit icons, December 8

On Pi, Mac, and Deck, open Engine, Train, Switch, Route, and Accessory rosters.
Check Small/Large where available. Category, TMCC ID, and #road number
should appear inside one badge, with leading zeros preserved and no separate
road label beside the title. Check a missing road number and the maximum 9999.
Retain Small and other roster row heights. Large Switch/Route rows are 156 pixels tall. A 32-character
title that does not fit must scroll except in Large Switch/Route rows, where it wraps beside the action keys without covering them.

Check category, On/Off/unknown state, active target, selected-key, and focused
row colors. Operating accessories should keep their artwork beside the badge.
On the Deck, check icon/caption centering on On/Off keys, 48-pixel minimum edit
targets, and the smaller gap beside the scrollbar. On Switch, Route, and
Accessory rosters, tap the pencil Edit key and verify it opens the same editor
as before; it must not operate the row or alter existing tap/hold/double-tap
and drag-cancellation behavior.


## Deck motor and panel refinements, December 8

- Open AMC2 Motors in either pane. Check smaller square power keys, Sync between
  channels, and longer sliders. Verify single/double power taps, slider release,
  matching-speed Sync disabling, and continued opposite-pane operation. Check
  Lights and ordinary Pi/Mac preview geometry separately.
- Check Engine and Train state tiles clear the scope frame after the one-pixel
  correction. The Active sidebar should align with throttle/tab tops. Check
  tighter one/two-line cards, dismiss keys, linked cars, and overflow scrolling.
- Check Aux 1/2/3 face captions are centered and clear their gesture decorators.
- Open keypads, keyboards, Info fields, LCS configuration, menus, confirmations,
  and controller help. Each must leave the existing All Stop exposed and
  pressable, with no second popup Stop key. Include Manage PyTrain's own header
  All Stop. Pane-local editors must leave the opposite pane usable.
- In Manage PyTrain, check the visible scrollbar and More below hint at the top
  and middle, then More above at the bottom. Touch and joystick scrolling should
  work. Physical X must invoke Close and restore the prior operating destination.
- On every platform, check larger badge category/road text, extra top clearance,
  unchanged badge/row sizes, four-digit IDs/road numbers, and scrolling titles.
- Verify unsupported haptic hardware hides both the setting and its otherwise
  empty section heading. Supported hardware should retain the saved toggle and
  allow it to be re-enabled after starting with feedback disabled.


The subsequent Info-header audit also covers standalone roster Info for Engine,
Train, and Accessory. Capture the original visible All Stop, open Info, and
verify the same key stays visible and active above the Info body. Press it
without closing Info. Check ordinary Info-tab entry separately. Admin remains
the sole Deck overlay/page exception with its own necessary header. The latest
Deck Aux captions should be two points larger than the shared fitted base,
identical across all three keys, and horizontally centered.


## Pending route requests, December 8

On Pi, Mac, and Deck, request an unaligned route through Align, a row double
tap, and physical selection. Its row must pulse immediately. Confirm real
feedback changes the state to Aligned and stops the pulse. Withhold alignment
feedback and verify the pulse stops after ten seconds while observed state
colors remain. Fire two routes and repeat one request: deadlines must remain
independent. Scroll/filter/switch scopes while pending, and check that expiry
or feedback clears pending status even while the row is hidden. A blocked send
must not stop repainting, scope navigation, or closing the app.


## December 10 panel polish

- Open Crew, Tower, and each category, including Acknowledge, Station, Speed, and lighting. Check complete choice rows and touch targets. Where content overflows, verify the right-hand gutter and one directional hint. B returns one level; X closes the entire dialog. Both original All Stop keys must remain usable.
- Open Road Name or Route Name. The Deck keyboard cursor starts at the end; typing appends, Cancel restores the original, and Save accepts it.
- Tap tiles and their operating/Edit buttons in all five rosters. Return to confirm the same light-blue selection border, with the original state colors retained. Repeat on Pi and Mac.
- On the Pi's 5-inch screen, check the larger upper-right decorators; Deck marks should retain their approved size.
- Open Momentum, Brake, Effort, RPM, and Speed Limit. Drag the cab-style grip and confirm one haptic tick for each distinct step, with the selected absolute value retained on release. Programmatic updates and release should be silent.
- Use the originating pane's horizontal joystick to adjust each slider. Hold to continue stepping, release to stop, A to Set when present, and X to cancel without applying. Momentum has no Set action; its choice buttons apply the preset. Repeat in both panes and with customized `ui.state_slider.adjust` / popup Save bindings. Cover a slider with another panel and verify stepping stops.

- In Engine scope, start/select an engine, switch away, then receive its shutdown. Its Active tile should disappear on every platform. A stopped engine without shutdown remains eligible. Confirm no active Train tiles appear in Engine scope.
- Select Train 20, then Train 53. Active Cars must show Train 53's operating cars followed by a purple Train 20 tile. Tap Train 20: its cars come first, followed by Train 53. The current train has no duplicate tile. Repeat on Deck, Pi, and Mac, including an empty consist. Tapping or dismissing a Deck Active tile should give one feedback click; scrolling should remain silent.
