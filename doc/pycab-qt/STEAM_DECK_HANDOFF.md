# Steam Deck GUI handoff

Updated December 8, 2026. Working branch: `qt-ui-rearchitecture`.

## Preserve the approved Pi GUI

The user is satisfied with the Raspberry Pi operating GUI. Treat its control layout as the approved baseline. Further operating-layout experiments belong to Steam Deck mode and the Mac's Steam Deck preview. Do not change the Pi's control placement, button sizes, or operating geometry to solve a Deck problem without a new explicit request.

On December 4, the user explicitly approved the roster whitespace, Engine/Train tile padding, Info Close-button changes, and beveled scope-key appearance described below for Pi and Mac as well as Deck where applicable. Those changes are now part of the approved baseline. They do not authorize replacing the Pi/Mac inline search and sort controls with the Deck popup.

The Pi baseline uses a 720 × 1280 portrait display. Its Engine cab keeps controls on the left, the throttle on the right, the six state readouts below them, and the horizontal Active Engines and Trains bar above the scope keys. Train scope keeps its horizontal Train-linked Cars bar. Existing PyCab desktop and Raspberry Pi preview layouts also retain their current geometry.

Keep shared behavior working across profiles: live discovery and renaming, roster scroll retention, touch cancellation, title-menu navigation with unsaved edits, and fixed State Info layouts. A shared bug fix may be appropriate; a Deck layout change must be gated by the Deck profile.

## Current Deck operating layout

The user approved implementing the operating-layout mockup. The real Deck uses one 1280 × 800 window with two independent panes, each approximately 639 pixels wide before pane borders. The screen is approximately 17 cm × 11 cm; one pane is approximately 8.5 cm × 11 cm. Judge usability at that physical size. A tall, enlarged Mac screenshot is insufficient evidence of usable touch controls.

The Deck profile and the Mac's Steam Deck preview use:

- A vertical target list to the right of the throttle, replacing the lower horizontal target bar.
- More vertical space for the operating keys and sliders, with a shorter scope bar.
- Larger throttle and secondary-slider thumbs and full-lane pointer interaction.
- Beveled action keys and scope keys, with larger Deck action-key captions. Existing key gestures and command semantics remain in place.
- Compact state readouts under the controls and throttle. Train-linked cars remain selectable from the target column when operating a train.

The target column scrolls when necessary. It is separate from the full roster; it does not replace roster search, sorting, filters, or address selection. Current target tiles favor identity, road name/number, direction, and speed. Do not interpret the compact tiles as approval of a final Deck roster design.

The profile switch is `CabWorkspace.steamDeckLayout`, derived from an actual Deck pane or the Mac's explicit Deck preview. Screen height alone must not select this layout. Switching back to Raspberry Pi or PyCab preview restores the existing layout.

Relevant files:

- `src/pytrain_ui/qt/qml/CabWorkspace.qml`: profile selection, scope navigation, and the retained Pi target bars.
- `src/pytrain_ui/qt/qml/CabView.qml`: Deck-only operating geometry and slider settings.
- `src/pytrain_ui/qt/qml/DeckTargetSidebar.qml`: compact active targets and train-linked cars.
- `src/pytrain_ui/qt/qml/ScopeBar.qml`: shorter Deck scope keys with the existing tap/double-tap/hold behavior.
- `src/pytrain_ui/qt/qml/VerticalCabControl.qml`: optional wider thumb for Deck secondary sliders.
- `tests/ui/test_qt_deck.py`: real Qt two-pane routing, geometry, slider interaction, and profile isolation checks.

## Approved roster layout and Info navigation

The user approved and reviewed the new roster model on December 4. Keep these profile boundaries:

- Deck and the explicit Mac Deck preview use a dedicated full-size beveled Search/Sort key in Engine, Train, Switch, Accessory, and Route rosters. Its lower bevel shows the selected sort order. The key opens a panel containing the existing search, address, Set, and sort controls; preserve each scope's original command semantics and address limits.
- An active search and its clear key appear below the roster title. The clear key must not activate the title menu. Closing Search/Sort retains the query and sort order. Done, Escape, and outside-tap dismissal work; opening a touch keyboard or address keypad must not dismiss the underlying panel.
- Center Deck roster titles across the pane, accounting for the keys on each side. Preserve Add, LCS, All Stop, filter tabs, and Options where present. Pi/Mac keep their inline search and sort controls.
- Deck filter tabs use two lines for long multiword labels when useful. Existing hardware labels keep their device-code second lines.
- Deck Engine/Train rows are 64 pixels tall with a 76 × 52 TMCC ID badge, 24-pixel title and ID text, and the original 6-pixel gaps between tiles.
- Pi/Mac Engine/Train rows are 94 pixels tall with a 132 × 78 TMCC ID badge. Keep their existing 28-pixel title, 36-pixel ID, and 20-pixel subtitle text. The user approved reducing internal vertical whitespace, not the gaps between tiles; those remain 6 pixels.
- Scope keys use the approved beveled appearance on every display. Preserve their 64-pixel Deck bar height and 84-pixel Pi/Mac bar height, and keep tap, double-tap, and hold semantics unchanged.
- All five roster scopes use 6-pixel gaps between tiles on every display.
- On every display, rosters have a 5-pixel gap below the tabs and extend down to the scope-button frame. Remove the former bottom padding and stack-to-scope gap only while a roster is showing. Operating-screen spacing stays unchanged.
- With realistic populated data, the 639 × 800 Deck pane and 720 × 1280 Pi / 800 × 1280 PyCab previews fit eight complete Engine/Train rows. The count still depends on actual window dimensions; do not claim eight rows for arbitrary smaller Mac windows.
- All Engine/Train Info screens include Close beside Clear. Close returns to Controls, including when Info was opened from Speed/Volume. Keep Editing preserves drafts; Discard permits navigation. New Engine-record forms retain Cancel and return to their roster. Accessory Info behavior is unchanged.

The shared roster components are `RosterSearchSortKey.qml`, `RosterSearchSortPanel.qml`, and `RosterSearchTitle.qml`. `CabWorkspace.steamDeckLayout` still selects Deck-only presentation; screen height alone must not select it. `CabWorkspace.rosterLayoutVisible` controls the shared roster-only space reclamation.

“Active” on Engine and Train roster backgrounds means started up and/or reported speed greater than zero. There is no recent-activity timeout. Do not add activity tracking to `EngineState`. Use the existing `ComponentState.is_user_defined` helper for Show Unnamed filtering; do not introduce another helper to work around server data.

Physical Deck validation of the new roster model remains necessary. The user compared the legacy GUI on a physical Deck with the new previews and approved the new model; that is not verification of touch precision or controller behavior in the new GUI.

## Verification and remaining manual checks

The approved December 4 implementation passed all 11,207 unit tests and all 53 native Qt scenarios, with eight affected scenarios rerun after the final gap and scope-key refinements. Ruff formatting passed. PyCharm inspections of both modified test files were clean, including warnings and weak warnings. Populated two-pane renders and the Pi/PyCab previews were reviewed. Physical Deck testing remains outstanding.

The user already verified the engine-discovery timing fix on the Pi and Mac, cross-app switch renaming, route updates after firing, hold/touch cancellation, live roster updates, and AMC2 motor synchronization. Keep those behaviors intact.

Before declaring further work ready, run the full unit suite, the changed native Qt scenarios, and PyCharm inspections on every changed test file, including warnings and weak warnings. The standard commands are:

```sh
../bin/python -m ruff format --check tests/ui/test_qt_deck.py tests/ui/test_qt_state_info.py
../bin/python -m pytest
../bin/python -m pytest -m qt_gui
```

Verify Search/Sort in every Deck roster, centered titles, retained queries and sort order, search clearing, address keypads, touch keyboards, dismissal, and profile switching. Confirm the shared roster gaps, unchanged inter-tile gaps, and eight-row density at the reference sizes. Check Close from Engine/Train Info, including unsaved edits and entry from Speed/Volume.

For the operating layout, verify the two-pane Deck layout and the Mac preview, switch back to Pi/PyCab preview, and confirm that only Deck receives its operating geometry. Check Engine and Train navigation from target tiles, target dismissal and overflow, linked-car selection, long titles, all six action rows, Speed/Volume and Info, and pointer drag/release/cancellation on both sliders. Scope keys must still support normal tap, double-tap, and hold despite their shorter height.

Physical Deck testing is still required for touch precision, controller bindings, Gamescope/Flatpak behavior, and practical tile density. Native Qt tests on a Mac do not verify those device-specific behaviors. The external Flatpak manifest is outside this checkout.

## Deferred issues and repository state

During investigation of an ACC record/name discrepancy, the user found an empty server-side accessory record. Restarting the server restored the name and Motors tab. The user will investigate initial server discovery separately. Do not revive the discarded cached-name workaround: `comp_data.road_name` is the identity source of truth. No exploratory core identity changes were committed.

The Pi later reported 21 empty Git objects. The user replaced that damaged checkout with a fresh clone and confirmed it runs again. This was local repository corruption; do not turn the recovery investigation into application changes.

Commit and push enhancements on `qt-ui-rearchitecture` after they are complete and verified. Keep temporary scripts, inspection reports, and exploratory mockups out of the implementation commit. When continuing at the user's next location, read this handoff and check the current Git status before editing.

## December 6 controller audit fixes

The controller audit findings and repaired manual cases are in
`STEAM_DECK_CONTROLLER_TEST_PLAN.md`. Modal roster overlays now block controller
navigation and operations; X dismisses nested keypads/keyboards before their
Search/Sort parent. Switch/Route face keys operate the highlighted row while
sticks and D-pad Up/Down navigate. Sensor Track Sequence preview is visible,
select writes explicitly, revert restores the last applied choice's predecessor,
and leaving the track clears its pending/undo state. BPC2/ASC2 triggers act on
squeeze; Engine/Train retains short/long-trigger behavior. Help now lists physical
controls, all chords, and context overrides. Accessory-roster highlight changes
no longer cancel a held scrolling gesture.

See `STEAM_DECK_HAPTICS.md` for the pygame/SDL feasibility investigation and a
physical capability check. Haptic output is not enabled in this change.

December 6 verification: all 11,207 unit tests, 1,206 controller tests (part of
the unit suite), and 54 native Qt scenarios passed. The final expanded button
scenario was also rerun. Ruff formatting, patch whitespace checks, and PyCharm
inspections of the modified test file (including warnings and weak warnings)
were clean. Physical Deck acceptance remains in the manual plan.

## Admin scrolling follow-up

Admin retains its existing ScrollView and fixed header/footer. Deck mode adds
a mouse-only DragHandler to bypass mouse-style drag filtering; normal touch
scrolling and scroll/hold guards remain. Non-Deck profiles retain their original
input handling.
The Qt Deck adapter also exposes Admin as a scroll destination for its pane's
vertical stick and trackpad; Admin remains blocked for layout commands. Cases
M07–M09 in the manual plan cover the physical check. The native Deck regression
includes touch/mouse drags over buttons, stick reversal/release, trackpads, and
pane isolation. Shared Pi/Mac Admin geometry remains covered by the full native
suite, including fixed behavior when the contents fit.

The user subsequently requested that Menu toggle from an open Engine/Train
roster back to its retained cab (and from an Accessory roster to its retained
operating accessory when available). A panel is closed through the guarded exit
flow before toggling. Joystick horizontal travel remains inert in a roster;
A or D-pad Right confirms the entry. Switch/Route has no separate operating page.

The user also approved reducing both Deck slider thumbs by 25%: the throttle is
44.25 logical pixels high (previously 59), and the secondary thumb is 43.5
(previously 58). Their widths and full-lane interaction stay unchanged. A separate
height scale preserves Pi/Mac and other component users' existing dimensions.

## Superseded joystick throttle follow-up

The user reported six-unit TMCC taps, immediate full speed on a hold, and skipped
Legacy values. Qt Deck now uses display-only joystick updates at its 20 ms poll
cadence, with a one-unit-per-update cap and range-scaled travel (approximately
5.5 seconds across either 0–31 or 0–199). The default Qt policy previews while
held and sends the selected absolute-speed command on release, without creating
a software ramp or ramp-ownership claim. Explicit
custom profiles retain their commit policy; the shared legacy default is not
changed. A live Qt preview and brief committed-value protection prevent stale
database targets from moving the thumb or seeding a new gesture. Finger dragging
and non-Deck behavior remain unchanged. The manual plan now starts with six
short checks instead of requiring the user to work through every table.

The user confirmed smoke semantics: TMCC uses SMOKE_ON/SMOKE_OFF; Legacy uses
the next explicit smoke-level command based on the current reported level.
The Qt Deck bridge now calls the existing smoke-step adapter action rather than
looking up the nonexistent Legacy SMOKE_ON name. Both directions and all Legacy
levels are covered in the native Deck throttle/command scenario.

Final morning-fix verification: 11,207 unit tests and all 56 native Qt scenarios
passed; all four affected Deck scenarios were rerun against the final source.
Ruff formatting and PyCharm inspections of the final modified test file,
including warnings and weak warnings, were clean. Physical behavior still needs
the short six-step check at the top of the manual plan.

## Superseded joystick release workaround and retained emergency-stop fixes

The user reported that a Legacy selection of 17 stopped at the intermediate
speed 3, followed by delayed response to another joystick gesture. The Qt Deck
joystick now sends its final absolute-speed selection directly on release.
A recent unacknowledged selection takes precedence over a lagging local ramp
when starting the next gesture. Touch throttle commands retain their existing
ramp path, and Pi/Mac and legacy GUI behavior remain unchanged. Release logging
records the selected target and reported speed for device diagnosis.

Deck ALL STOP presses are intercepted at the window before modal overlays can
consume them, including a second finger while a slider is held. HALT is sent
before canceling held controls in both panes. A held joystick must return to
neutral before it can issue another speed command. The physical HALT chord
uses the same cancellation path. The shortened Deck throttle thumb now fits
TARGET directly above its value inside the inset; other profiles retain their
original label layout.

The native release/stop regression checks the serialized four-digit Legacy
speed packet (17), an immediate lower selection (16) despite lagging ramp state,
caption bounds, emergency stop through modal overlays and help, a second-touch
stop, and prevention of a canceled gesture committing after HALT. Physical Deck
acceptance is still required; see the short checks in the manual test plan.

The legacy reference is `ControllerView.throttle_intent_base`,
`nudge_throttle_intent`, and `commit_throttle_intent`, reached through
`EngineGui`'s throttle facade. Its useful invariants are display-only pending
intent, a recent-commit seed before local-ramp/reported speed, and explicit
cancellation on HALT or target changes. Qt retains the shared
`SteamDeckInputProvider` and `DeckInputRouter`; its adapter implements those
intent/commit boundaries for QML. The legacy path still uses `RampSpeedReq`;
the direct Qt Deck release is a deliberate response to the reported release
failure, not a claim that the old implementation sent direct speed packets.

## Release/stop verification, December 6

All 11,207 unit tests passed (35 skipped; 57 native scenarios deselected), and
all 57 native Qt scenarios passed. Ruff formatting and patch whitespace checks
passed. PyCharm inspections of the changed test file were clean, including
warnings and weak warnings. The complete Deck test file ran in the native suite.
The haptic diagnostic now saves its script before running so the interactive
device prompt has standard input available. No application haptics are enabled.
Physical Deck joystick, stop, and haptic acceptance remains outstanding.

## Current joystick and panel controller behavior

The user prefers the legacy GUI's ramp-while-held operation. Qt Deck now uses
the shared profile unchanged: default dwell commits roughly every 0.35 seconds
of steady deflection and final release retargets the same software ramp. The
preview keeps its 20 ms cadence and one-unit cap, with the legacy 36-step/second
rate for both protocols. This supersedes the normalized-range and release-only
absolute-speed workarounds above. Recent committed intent remains the next
seed while feedback is in flight. Reset/direction/stop discard pending intent;
a separate controller-gesture generation preserves live snapshot subscriptions.
All Stop's first-press interception and held-input cancellation remain intact.

Qt now exposes Info chooser, LCS configuration, and Route Builder picker hooks
to the shared router. Info uses Up/Down, A/Right to save, Left to cancel. LCS
uses Up/Down, Right mark, Left undo, A Next/Configure, B Back, and stick/trackpad
scrolling, with visible controller focus. Long Options/Review pages have bounded
scrolling only in Deck layout; other profiles retain their existing size.
Route candidates use Up/Down, A/Right Add, B clear highlight, Left/X cancel;
analog scrolling also covers the builder's component list. Existing touch
handlers and validation perform saves/programming, rather than duplicate logic.
Deck Legacy smoke now matches the old GUI's High-to-Low cycle on Smoke Up.

No haptic application output is enabled. The user confirmed a felt pulse and
Rumble=True in the standalone physical capability test; haptics are deferred
until the rest of the interface works. Follow the short manual plan, beginning
with held acceleration/deceleration and final release, on the physical Deck.

## Restored-controller verification, December 6

All 11,207 unit tests passed (35 skipped; 58 native scenarios deselected).
All 58 native Qt scenarios passed. All six Deck scenarios were rerun against
the final source and passed, including real ramp acceleration/deceleration
while held, final settling, immediate reversal, cancellation after preview
feedback, preserved state subscriptions, and modal navigation in both panes.
Ruff formatting, patch whitespace checks, and PyCharm inspections of the final
modified test file (including warnings and weak warnings) passed. Physical
Deck acceptance remains necessary; begin with the short joystick checks.

## December 7 sustained-hold freeze

The user reported TARGET freezing at 19 and later 50, not merely a locomotive
lagging its preview. A real-time Qt poll/ramp probe reproduced the held-input
lockout. The same harness using the old 100 ms intent cadence reproduced it at
50 too; this comparison did not run the complete Tk GUI. A short ramp can finish
before the next dwell commit, leaving a matching local claim briefly installed
while its asynchronous release runs. The shared router interpreted that as a
foreign owner, discarded the lever, and required neutral before accepting input.

The Qt adapter now distinguishes its own normally finished ramp from a foreign
claim using the captured claim identity. A finishing local claim preserves
joystick intent and defers the newest speed command until the existing core
claim guard unlocks. Release preserves the final selection; reset, context exit,
HALT, or foreign takeover discard it. No command bypasses core ownership. The
router's optional owner-classification hook defaults to the original behavior
for legacy frontends; Pi/Mac touch and the core ramp/claim implementation are
unchanged. Held previews are retained across intermediate state feedback. The
adapter now also skips unchanged speed requests, matching the old facade.

The native sustained-hold regression forces delayed release on actual local
ramps in both panes/protocols, crosses 19 and 50 on Legacy, verifies final
settling and continued deceleration, and checks foreign takeover and HALT.
Haptics remain deferred.

## December 7 key responsiveness and disabled car throttle

The user clarified that the ungrabbable throttle belonged to a passenger car;
engine touch dragging worked. On every profile, standalone car throttles now
use a muted grip and dimmed lane, and their +/- keys remain disabled even for
CAB-1/RailSounds records. Selecting an engine restores enabled appearance.

The user then reported Reset release lag, missing All Stop press feedback, and
scope-switch lag. The old GUI's `GuiZeroBase.submit_request` queues transport
work; Qt's direct engine sends could wait for a client socket acknowledgment on
the GUI thread. Real Deck startup now supplies a queued sender to cab adapters
and linked-car controllers. Ordinary requests stay ordered on a worker; HALT
uses an independent worker and invalidates pending ordinary requests. Pure
local ramp startup remains synchronous for ownership validation; its existing
ramp worker sends the speed packets. Core transport and non-Deck dispatch are
unchanged. Shutdown discards pending work without joining a blocked worker.

Shared CabButton/FunctionButton faces now follow physical pointer/keyboard
state rather than an artificial 140 ms post-click flash. Delayed single-tap
callbacks no longer redepress an already released key. The Deck's intercepted
All Stop press sets explicit visual feedback until its matching release,
including mouse, touch, and modal-overlay cases. Its command dispatch still
bypasses the overlay and ordinary command queue.

Deck scope keys navigate on the first completed release. A second completed tap
within the same 400 ms window opens the existing keypad; hold behavior remains.
The normal Pi/Mac scope tap timing is unchanged. This immediate-single option
is restricted to the scope bar, leaving row/editor double-tap semantics intact.
A native regression blocks Reset's server reply while checking immediate Reset
release, visibly depressed All Stop and independent HALT, cancellation of an
older queued command, and immediate scope navigation.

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

## Stopping point for December 7; resume with the throttle redesign

The user asked to stop implementation work and summarize for tomorrow. The
latest pushed code is `75288b138` on `qt-ui-rearchitecture`. No implementation
changes have been made since that push; the investigation below is read-only.
The prior passing test counts do not establish that the physical Deck throttle
is usable: the user explicitly reports that it is not.

Confirmed unresolved physical Deck defects:

1. Joystick throttle still pauses: the selection moved smoothly to step 24,
   then stopped responding for several seconds. Earlier reports stopped at 19
   and 50. It must remain movable through ongoing delivery and ramp transitions.
2. Reset still has a visible release/refresh lag. Bell/coupler and other engine
   keys are the comparison; they should share a responsive delivery lifecycle.
3. Admin L1+X/A/B/Y bindings do not work. Expected mappings are X Quit,
   A Shutdown, B Reboot, Y Update, using the existing three-second hold guard
   with early-release cancellation and no leaked engine commands.

Confirmed working/improved on the device:

- Deck scope switching is better after the immediate-single-tap change.
- Passenger-car throttle is now visibly disabled. The user confirmed that the
  earlier finger-drag complaint involved a car without a throttle; dragging an
  engine throttle worked.
- The user clarified that working All Stop press appearance was on Pi/Mac;
  the missing feedback was on Deck. The Deck fix has native coverage, but the
  user has not confirmed its physical acceptance on the latest build.
- A standalone rumble probe produced Rumble=True and a felt pulse. Application
  haptics remain deliberately deferred.

Important implementation findings for the redesign (not confirmed causes of
this latest step-24 pause):

- Deck startup in app.py installs QueuedCommandSender only when CommBuffer is
  already built. This condition can leave the intended delivery path absent.
- QueuedCommandSender.submit explicitly runs pure local RampSpeedReq.send on
  the caller thread. This differs from the old GUI's queued request boundary
  and undermines the requirement that throttle movement never wait for ramp
  startup/retargeting. Remove synchronous work from the selector path rather
  than add more claim-specific UI exceptions.
- Current QtDeckPane mixes preview, cached selection, claim classification,
  deferred dispatch, and cancellation. The user explicitly requested a rethink
  rather than another patch around this implementation.
- Admin input state is marked blocked and maps to the claiming accessory
  context. DeckInputRouter.handle calls _handle_contexts before its Admin
  dispatch. Unbound admin chord actions can therefore be swallowed. The existing
  native Admin test calls on_admin_command directly and misses provider/router
  delivery. Test actual chord edges end to end before declaring this repaired.

Resume plan:

1. Reproduce sustained holds, immediate reversals, and repeated center/restart
   gestures with the production sender active. Deliberately stall startup,
   retargeting, feedback, and transport; assert that selector updates continue
   and that only the latest desired target is retained.
2. Use the old GUI's intent/queued-delivery separation as the reference. Replace
   the Qt throttle bridge with an explicit, nonblocking intent/delivery design;
   keep all protocol work and waits outside the UI input path. Preserve smooth
   while-held ramping, exact final settle, cancellation, true foreign-owner
   protection, and independent emergency-stop delivery. Do not change Pi/Mac
   throttle behavior to solve a Deck problem.
3. Ensure Deck command delivery is installed deterministically at startup and
   Reset uses the same engine-command dispatch path as Bell/couplers. Test real
   startup wiring and blocked replies, not just a manually injected sender.
4. Route Admin chords before the blocked layout context can consume them, while
   still blocking ordinary engine controls on Admin. Exercise provider button
   edges, router, real hold guards, both panes, all four commands, early release,
   disconnection, and pane/panel exit.
5. Preserve the physically confirmed scope and disabled-car improvements. Run
   full units, native Qt scenarios, required formatting and PyCharm test-file
   inspections. Update the short physical plan, then commit/push only after
   passing checks. The user will confirm behavior on the actual Deck.

All Stop design explanation retained for discussion: the Deck intercepts only
on-screen stop presses at the window before modal overlays can consume them.
It uses the same HALT command, with independent background delivery so a slow
ordinary request cannot queue it behind Reset. Explicit press/release feedback
is needed because interception bypasses the normal button handler. Pi/Mac use
the normal handler. The user questions this separation; revisit its necessity
and simplicity after the throttle is usable, rather than changing its safety
behavior during the throttle investigation.


## December 8 background intent delivery

The Deck sender is now installed unconditionally by production Deck startup.
Ordinary engine commands, including Reset, use its ordered background queue;
HALT retains independent delivery and invalidates older queued requests.
Pure local throttle requests use a separate worker per target. Each target has
one replaceable pending intent, so blocked startup/retargeting cannot build a
backlog of obsolete destinations or stall the other pane. Idle workers retire.
Local claim-release waits and retries now belong to delivery, rather than the
Qt pane. Core ownership guards remain in force. Pi/Mac dispatch is unchanged.

Qt retains display intent while delivery is pending, including beyond the old
1.5-second preview lifetime. Reset/direction, target changes, pane/panel exit,
disconnection, foreign ownership, and HALT invalidate pending intent. A canceled
startup retires its late local ramp on its worker; a HALT cancellation uses a
hard stop. Normal shutdown never joins a blocked delivery worker.

Admin chord actions now route before the blocked accessory context. The native
regression drives actual SDL-style provider button edges through the router and
existing three-second QML hold guard for all four commands in both panes,
including early release, disconnect, panel exit, and no engine-command leakage.
Reset responsiveness is tested through the production startup sender rather
than a manually injected sender. The sustained native throttle probe blocks
production ramp startup, keeps polling through holds, reversal and center/restart,
checks final preview retention, then tests delayed local release and foreign
ownership with real ramps. Unit delivery gates cover latest-target coalescing,
independent targets, cancellation during startup, and independent emergency stop.

Physical Deck acceptance remains required. Start with the updated short plan:
held throttle through 19/24/50, final settling and repeated reversal/restart,
Reset compared with Bell/couplers, All Stop feedback, and guarded Admin chords.
Application haptics remain deferred.


## December 8 verification

All 11,214 unit tests passed (35 skipped; 62 native scenarios deselected).
All 62 native Qt scenarios passed against the final source. The release/stop
scenario also passed five consecutive isolated runs after its background Base 3
refresh isolation and cleanup ordering were corrected. Both modified test files
passed PyCharm inspections, including warnings and weak warnings. Ruff formatting
and patch whitespace checks passed. The suites retain two existing fixture-order
warnings in unrelated tests. Physical Deck confirmation remains outstanding.
