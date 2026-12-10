# Steam Deck GUI handoff

Updated December 9, 2026. Working branch: `qt-ui-rearchitecture`.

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


## December 8 ordinary Reset and All Stop command flow

The user reports that build `f284f72a1` did not fix physical Deck throttle
operation or Reset. Reset stayed depressed after finger release, and repeated
presses left input unresponsive, before any throttle use. The supplied Python
thread dump shows the checkout under `/home/deck/dev/PyLegacy-Qt`, both command
workers waiting for work, and the main thread inside `app.exec()`. It does not
establish whether Qt input, rendering, or another native operation is stalled.
Do not describe the physical Reset or throttle defects as fixed.

The user explicitly requested removing all added Deck-specific Reset and All
Stop processing. This supersedes earlier instructions in this handoff about
intercepted stop presses, forced feedback, priority HALT delivery, and extra
Reset/HALT throttle cancellation. The window event filter, externally forced
pressed state, emergency worker, HALT queue invalidation, neutral latch, and
Deck Reset/HALT cancellation hooks have been removed. Reset, All Stop, Bell,
and Smoke now use the same ordinary ordered command queue. All Stop still
sends the standard system HALT packet. Existing core command effects and
ordinary modal/button behavior remain in use. The physical controller HALT
binding calls the focused cab's normal halt method.

The user confirmed that L1 now operates the Admin buttons on the physical Deck.
Keep that routing fix. No diagnostic launcher was committed. Physical acceptance
of the restored ordinary Reset/All Stop path remains necessary; begin with
Reset/Bell/Smoke/All Stop press and release before using the joystick.


## Stopping point for the user's Codex update, December 8

The user explicitly asked to stop at a safe point to install a new Codex version.
Current branch is `qt-ui-rearchitecture`; HEAD remains `f284f72a1`. The current
changes are saved but UNCOMMITTED and UNPUSHED. The user has authorized committing
and pushing once verification finishes. Do not discard the working changes.

Current requested behavior:

- Reset and All Stop use the ordinary command flow shared with Bell and Smoke.
- Remove added Deck-only stop interception, forced press feedback, priority
  delivery, HALT queue invalidation, and extra Reset/HALT gesture cancellation.
- The user then clarified that All Stop MUST remain pressable through popups.
  Direct native checks found that the existing shared Qt Pi/Mac implementation
  also blocked it through the title menu and Discard Changes popup.
- All Stop accessibility is therefore implemented in the shared QML control,
  not by reinstating Deck window interception or a separate command worker.
  `AllStopButton.qml` keeps its original layout slot and presents an ordinary
  CabButton in `Overlay.overlay` above popups. Its ordinary clicked signal and
  ordered command delivery remain in use. Geometry follows the source slot and
  preview scaling. This shared change still needs complete native verification
  and layout review before commit.
- Admin L1 chords are confirmed working on the physical Deck; preserve them.
- Physical throttle and Reset defects are NOT confirmed fixed.

Changed files are the two handoff/manual-plan documents; `steam_deck_input.py`;
Qt `cab_controller.py`, `command_sender.py`, and `deck.py`; QML `AllStopButton`,
`CabButton`, and `FunctionButton`; and tests `test_qt_command_sender.py` and
`test_qt_deck.py`. No diagnostic launcher is in the working tree.

Verification at pause:

- Latest complete units: 11,213 passed, 35 skipped, 63 native scenarios deselected,
  with the same two unrelated fixture-order warnings.
- Before adding shared popup access, all 10 Deck native scenarios passed, and
  both changed test files had clean PyCharm inspections including weak warnings.
- A direct temporary native probe verified that shared All Stop now receives
  presses through title-menu and Discard Changes popups in Pi, PyCab/Mac, and
  Deck previews. This is narrower than full acceptance.
- Added `ALL_STOP_POPUP_CHILD` in `tests/ui/test_qt_deck.py` checks mouse/touch,
  both panes, all five scopes, all three profiles, and Deck Help. It has not yet
  completed. Its final PyCharm inspection was started; check the report.
- Two in-progress native test runs were deliberately terminated at the user's
  pause request. Their partial progress is NOT a passing final run. Rerun the
  complete native suite against the final source before commit/push.

Useful temporary reports (outside the commit):
`/private/tmp/shared-stop-final-units.log`,
`/private/tmp/shared-stop-native-tests.log`,
`/private/tmp/deck-normal-command-native.log`,
`/private/tmp/deck-normal-sender-inspections`,
`/private/tmp/deck-normal-qt-inspections`, and
`/private/tmp/shared-stop-final-inspections`.

Resume by checking Git status, completing the new popup-access scenario and
shared geometry checks (including scaled previews and hidden/inactive pages),
fixing any findings, then running full units, all native Qt scenarios, Ruff
formatting, patch whitespace, and final PyCharm inspections of changed tests.
Update this handoff with actual results, then commit and push the authorized
changes. The user can then test physical Reset/All Stop behavior again.


## Resumed December 8: final requested behavior and follow-ups

The user resumed work after updating Codex and again authorized commit/push
when ready, with a summary of every change in the new build.

Reset and All Stop now use ordinary command delivery alongside Bell and Smoke.
The Deck stop event filter, forced external press appearance, independent stop
worker, HALT queue invalidation, and added Reset/HALT gesture-cancellation hooks
are removed. The physical HALT chord calls the focused cab's ordinary method.
The shared All Stop control stays above modal popups on every profile while
keeping its original header layout slot, logical size, font, and normal press
and release handlers. Native coverage checks both panes, every scope, mouse
and touch, all display profiles, open drafts/menus, and Help. Startup geometry
checks use QObject ownership to locate the visually reparented key and retain
Qt wrapper references through resizing. No Deck-specific event interception
or priority delivery was reinstated.

The user separately reported a ListScrollBar `gutterWidth` binding loop in
EngineCatalog. The old gutter depended on effective visibility, which changed
when a roster was hidden and resized its delegates. The shared gutter now uses
overflow policy instead. A regression verifies fit/overflow boundaries and
stable delegate widths when a roster is hidden and shown. It failed against
the previous implementation and passes with the correction. The exact physical
binding-loop report still needs device confirmation.

The user also reported visible Pi scope-switch lag. ScopeBar had retained a
400 ms single-tap wait on Pi/Mac while Deck used immediate completed taps.
Scope keys now switch on the first completed release on every profile. The
400 ms double-tap window and existing hold-to-keypad behavior remain. This
explicit request supersedes earlier instructions to retain delayed Pi/Mac
scope taps. Key sizes and operating geometry are unchanged. Native mouse/touch
checks cover immediate switching, no delayed duplicate action, double taps
anywhere in a key, and holds on Pi, Mac, and Deck profiles.

The user confirmed physical Admin L1 chords work; those changes are preserved.
No diagnostic launcher or new throttle redesign is included. Physical Deck
Reset and throttle behavior remain unconfirmed after this build; do not claim
the previously reported throttle pauses or frozen Reset are resolved based
only on native tests.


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


## December 8 shared button input refactor

The user reported that Reset still lagged compared with Bell after removing
Deck-specific Reset/All Stop processing. They explicitly requested one shared
handler, conversion of CabButton users to FunctionButton input, preservation
of gestures and All Stop popup access, tests, commit, and push.

FunctionButton now owns the common mouse/touch, keyboard, tap, hold, repeat,
release, and cancellation implementation. CabButton is an appearance-only
FunctionButton wrapper, with no independent handlers or gesture timers. All
79 CabButton declarations across 29 files inherit that input while retaining
their plain caption, original face, dimensions, fonts, padding, and selected
accents. Bell and Front/Rear Coupler were already FunctionButton ActionTiles.
The seven original direct FunctionButton declarations are model templates, not
seven runtime keys. See `BUTTON_INPUT.md` for the complete inventory.

Existing press/release activation settings, momentary address capture, 400 ms
double taps, hold actions, repeat cadence, scroll cancellation, destruction/
hide/disable cleanup, and All Stop overlay access are retained. No separate
Deck Reset logic, priority delivery, protocol changes, or throttle work were
added. The user then explicitly requested conversion of the scope keys to
FunctionButton. They now share that implementation, retaining immediate
completed release, the 400 ms double-tap window, a 450 ms hold-to-keypad, and
cancellation of the previous key's pending taps when another key is pressed.
Menu titles, editable cab state tiles, and layout action tiles were also moved
to FunctionButton because they have no design reason for separate input code.
The existing Qt tabs, native form controls, row-body gestures, artwork swipes,
and pane-focus observation retain their specialized handling. See
`BUTTON_INPUT.md` for the specific reasons.

The user additionally requested Reset repetition every 100 ms and the matching
repeat decoration. Reset now uses the shared repeat timer and shared ↻ indicator;
it sends ordinary RESET immediately, then sends RESET_ONLY on each held repeat,
and stops on release. A new press sends ordinary RESET again. Both engine
command generations define RESET_ONLY with ignore_impacts=True and interval=100;
CommandReq.send() therefore skips dependency expansion on those repeat requests.
The shared button exposes whether an activation is a repeat, and the existing
Reset method chooses the appropriate enum through the normal command flow.
The toolkit-neutral controller router also selects RESET_ONLY for held Reset
repeats after its initial RESET. No separate delivery worker or Deck event
filter was added, and command_req.py remains unchanged.

The expanded native button regression runs identical gestures against both
CabButton and direct FunctionButton using mouse and touch, plus keyboard
activation. Physical Deck Reset responsiveness still needs confirmation; do
not infer device acceptance from the local tests alone.


## Final shared-input and RESET_ONLY verification, December 8

All 11,222 unit tests passed (35 skipped; 67 native scenarios deselected), and
all 67 native Qt scenarios passed against the final source. Both suites retain
two existing fixture-order warnings in unrelated tests. Ruff lint and format
checks pass across all 639 Python files. The repository instructions now require
both whole-repository Ruff checks before every check-in.

PyCharm inspections, including warnings and weak warnings, are clean for
`test_qt_deck.py`, `test_qt_scroll_buttons.py`, and `test_ui_reset_repeat.py`.
The new command tests were re-inspected with a fresh index so PyCharm used the
current RESET_ONLY enum definitions and Reset method signature.

The tests verify initial RESET plus dependency expansion, identical RESET_ONLY
wire bytes without dependency expansion, TMCC1/TMCC2 engine and train selection,
physical controller hold/release rearming, 100 ms mouse/touch repeats on Pi,
Mac, and Deck profiles, the repeat indicator, and exactly one normal RESET on
each fresh press. Shared-button gestures, scope navigation, All Stop popup
access, geometry, and Admin chords remain covered by the full native suite.
The Deck render was reviewed for repeat-indicator placement. Physical Deck
acceptance of Reset responsiveness and the previously reported throttle pauses
is still outstanding; the latter was not redesigned in this change.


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


## Confirmed Reset fix, ramp-feedback review, and Aux text, December 8

The user confirmed e6c941ab8 fixed Reset on all three platforms. The apparent
joystick control of both engine 10 and engine 737 came from two app instances;
the other app had 737 in both panes. Separate ramp-owner identifiers in the log
matched that diagnosis. No command-targeting change was needed.

A separate requested investigation used five real-ramp/TCP/dispatcher Qt runs
with small/250-engine rosters, plus two-ramp/triple-echo/delayed-ACK stress.
[THROTTLE_FEEDBACK_REVIEW.md](THROTTLE_FEEDBACK_REVIEW.md) records the method,
metrics, remaining roster-refresh cost, and physical-device limits. The final runs
used a continuously running Qt event loop. Normal feedback produced a maximum
GUI gap of 37.5 ms with 250 engines; the heavier run reached 36.4 ms. Neither configuration nor action models rebuilt on speed
feedback, and none of the five runs had a heartbeat gap over 50 ms. The user's
current Deck throttle motion looks good. No throttle behavior was changed.

The user also requested Deck Aux text two points smaller. CabView now applies
a two-point Aux-only reduction in FunctionButton to both the primary Aux label
and its sublabel. Conversion uses the screen's logical density so this is two
font points, not a two-pixel approximation. Pi/Mac sizes and key geometry remain
preserved. A native three-profile probe verified exact point differences and
unchanged geometry, and the Deck render was reviewed.

Final Aux/review validation passed: 11,228 unit tests and all 69 native Qt
scenarios, with two preexisting fixture-order warnings. Whole-repository Ruff
lint/format checks pass. No Python test files were modified in this change.


## Scope keypad power controls and footer, December 8

The user requested this shared keypad change on Pi, Mac, and Deck: rename Set
Address to Set; fit Close/Set to the Close caption, give them matching widths,
and center them at the bottom. Their final requested gap is 72 logical pixels.
For Engine/Train keypads, Start Up is below Delete and Shut Down below Return.
The final visual matches the main cab: centered On/Off icons, regular-weight
labels on the lower angled bezel, and the upper-right hold marker.

Power commands target the entered roster address through the standard action
adapter and ordinary sender. A short tap sends immediate startup/shutdown; a
hold sends the existing held variant at the one-second threshold (TMCC1 retains
its standard immediate fallback). The keypad stays open until release to prevent
pointer fall-through. Start Up opens the entered target's Controls. Shut Down
returns to the previously selected scope/address and its Controls. Temporary
address access creates no new state-watcher threads and never selects the
shutdown target. Invalid, missing, or deleted targets keep the keypad open with
an error. Existing Set programming and Return selection semantics are preserved.

The expanded transition checks exposed a reentrant ListScrollBar gutter binding.
The shared scrollbar now uses native AsNeeded policy and updates its gutter on
the next Qt turn, preserving overflow-only space and hidden-roster widths.
The native keypad/scrollbar checks pass without binding-loop warnings.

The 20 new unit cases cover command generation, Engine/Train addressing, held
fallbacks, validation, and current-target preservation. Native checks cover
mouse/touch, three profiles, short/held actions, release-only navigation, equal
footer widths, centering, icon/bezel styling, and popup fit. All three new/modified
test files have clean fresh-index PyCharm inspections, including warnings and
weak warnings. Updated Pi/Mac/Deck renders were inspected.

The discovery regression now selects the keypad Set button by its control name;
matching only the new Set caption could select a disabled roster Set button.
All four discovery paths pass with the existing metadata/programming assertions.

Final keypad verification: all 11,248 unit tests and all 71 native Qt scenarios
passed. The suites retain two unrelated fixture-order warnings. Whole-repository
Ruff lint/format checks pass, and fresh-index PyCharm inspections are clean for
all three new/modified test files, including warnings and weak warnings. The
final 72-pixel footer gap and centered icon/bezel design are included. Physical
confirmation of the new keypad behavior remains a device acceptance check.


## Approved larger Deck artwork and throttle alignment, December 8

The user selected the four-pixel mockup. Deck cab artwork now has a 76-pixel
band instead of 52. At the native 1280 × 800 two-pane size, all six Engine
control rows, including Aux, are 70 pixels tall instead of 74; the image has
72 pixels of drawable height instead of 48. The existing fit calculation
reclaims four pixels per row without changing key widths or gestures. Populated
steam and diesel renders were reviewed at the native window size.

Deck Aux primary and bezel text are another two font points smaller, for a
four-point total reduction from the original sizes. The throttle panel extends
up to the visible top of the cab tabs, using their actual vertical offset;
at native size this adds ten pixels of height with the bottom edge preserved.
These changes apply only to physical Deck panes and the explicit Mac Deck
preview. The Pi and ordinary Mac profiles retain their prior geometry and fonts.

Native geometry probes confirmed the new image/key dimensions, exact tab/throttle
top alignment, unchanged throttle bottom, and unchanged Pi/Mac geometry. Font
probes confirmed the four-point Aux-only reduction with no padding changes.
No Python or test files were modified. Physical Deck touch/readability acceptance
of the smaller keys and Aux text remains a manual check.

Final validation: all 11,248 unit tests and all 71 native Qt scenarios passed,
with 35 unit skips and the same two preexisting fixture-order warnings.
Whole-repository Ruff lint and formatting checks pass across 642 Python files.


## Local on-screen button haptics, December 8

The user requested feedback on screen presses and asked about physical-button
conventions. The implemented default is one light pulse per enabled pointer
press, with no additional vibration for physical controls, keyboard activation,
held repeats, release, or state updates. Manage PyTrain has a local, persistent
Button Haptics toggle. This behavior is shared across compatible platforms.

[HAPTICS.md](HAPTICS.md) describes SDL controller output, native Mac Force Touch
fallback, hardware limits, and the tests. Native output is isolated in an
output-only helper process so device I/O and interpreter locks cannot stall Qt
or train commands. Existing physical routing, gestures, and command flow are
unchanged. Pi/ordinary Mac operating geometry is preserved.

The native Mac generic-feedback API request completed successfully. Physical
Deck acceptance of pulse strength, timing, and Steam/SDL routing remains pending.

Roster feedback is included: accepted Engine/Train/Accessory selections and
Switch/Route row taps pulse on all three profiles, including each tap of an
existing double-tap gesture. Scrolling, blank space, and excluded nested controls
do not add row pulses. The native checks use both mouse and touch.

The Deck Menu (☰, joystick button 7) now opens the roster Options panel on
Switch, Route, and Accessory scopes in the focused pane. From Accessory controls
it returns to the roster through the existing unsaved-edit flow before opening
Options. Existing editors/popups block it; X still closes Options. Engine/Train
Menu keeps its roster toggle. Help text reflects this context-dependent behavior.
Suggested B=Back/Cancel, X=Edit, and Y=Search/Sort roster bindings were discussed;
these additional assignments have not been implemented. Existing mappings remain.

The user also requested disabling Route Search/Sort while editing, like Add.
Both header keys now share the same availability condition for the Route Builder,
route picker, and LCS panel. The Search/Sort open method checks the same condition
so controller or title shortcuts cannot bypass the disabled key. Native checks
cover new and existing routes, closing the builder, and reopening Search/Sort.

Final verification: all 11,265 unit tests passed (35 skipped), and all 76 native
Qt scenarios passed. The same two unrelated fixture-order warnings remain. Ruff
lint and formatting checks pass across the repository. Fresh-index PyCharm
inspections are clean for both new test files, including warnings and weak
warnings. The actual Deck Manage-panel toggle was rendered and verified using
isolated preferences; native Mac feedback requests completed without API errors.
Physical Deck strength/feel and other actuators still require device acceptance.

An initial native run failed the existing sustained-throttle foreign-owner
assertion. It passed unchanged in isolation and in the final complete suite.
No throttle behavior or existing test assertions were changed for haptics.


## Physical Deck haptic diagnosis, December 8

The user enabled Button Haptics but felt no output. Their supplied log tail is
periodic faulthandler thread dumps, not an SDL device result. A local real
parent/helper pipe probe delivered three requests promptly with output injected.
SDL acceptance versus pulse strength on the physical Deck remains unresolved.

Run `bash scripts/deck-haptics.sh` on the Deck after pulling. It prints device
names/GUIDs and SDL acceptance for the ordinary pulse and a stronger finite
comparison. It requires no multiline text transfer and sends no train commands.
One-time parent/helper/device logging now exposes launch, request forwarding,
receipt, and SDL acceptance/rejection. This diagnostic change does not claim to
fix physical output. Await the probe output and which pulse was felt before
changing the hardware backend or strength. All 11,265 unit tests, shell syntax,
the local diagnostic invocation, and whole-repository Ruff checks passed. No
test files or GUI/input/command behavior were changed in this diagnostic commit.


## Deck accepted rumble and pulse adjustment, December 8

The user ran the probe on SDL 2.32.10: one controller, both pulse requests
accepted, but only one short pulse was felt. They did not identify which probe
pulse it was. The accompanying event17 message may be stale: SDL success does
not clear earlier errors. The probe/backend now clear the error before rumble
and read it only after failure. No permission or raw-HID workaround is justified
by that successful result.

The Deck install now tries the stronger probe profile (70%, 180 ms). Other
platforms retain 25%, 20 ms; Mac native feedback and all pointer/physical routing
are unchanged. This is a candidate perceptibility adjustment, not confirmation
that screen presses are reaching the actuator. After pulling, toggle Button
Haptics off/on to reload the output helper, then try Bell. Confirm perceived
feedback and inspect the existing one-time parent/helper/SDL logs if absent.

The 20 focused haptic tests passed in under one second, including actual install
platform selection and stale-error handling. All 11,268 unit tests passed (35
skipped; the same two fixture-order warnings). Whole-repository Ruff checks and
fresh-index PyCharm inspection of the changed test file passed. The probe's shell
syntax and local invocation passed. No GUI/input changes were made, so the full
native Qt suite was not repeated for this backend adjustment. The user's focused
test workflow preference is recorded in AGENTS.md. Physical screen feedback still
needs confirmation after the helper is reloaded.


## Sharper native Deck pulse candidate, December 8

The user confirmed that 70% rumble is faint and mainly felt with a finger on a
trackpad. Steam's keyboard is tapped on the touchscreen and gives a sharper,
mostly audible trackpad click. The user requested stronger feedback. This
supersedes the earlier instruction to await a physical report before changing
the backend: that report has now arrived.

Linux Deck installs now prefer an output-only native HID impulse on both pads:
one 2,000-microsecond pulse at +6 dB, using the Linux hid-steam 0x8F report format.
Discovery requires the Deck VID/PID and gamepad USB interface 2; raw identity is
validated again after opening. No input reads, device grabs, controller settings,
or horn/input mappings are changed. All I/O remains in the isolated helper.
Failures fall back to SDL immediately, with a two-second rescan interval; its
Deck rumble profile is now full strength for 180 ms. Other platforms keep their
previous feedback profiles. Failed descriptor cleanup retains ownership for retry.

After pulling, restart or toggle Button Haptics off/on to replace the helper.
Try screen buttons with fingers off the pads. An optional output-only probe,
`bash scripts/deck-haptics.sh native`, compares 1,200 us / 0 dB with 2,000 us /
+6 dB. Native writes and fallback reasons are logged once. The actual feel is
unverified on physical hardware, and the pulse is not claimed to reproduce
Steam's exact keyboard waveform. See [HAPTICS.md](HAPTICS.md).

Validation: all 34 focused haptic tests passed, followed by all 11,282 unit tests
(35 skipped, 76 native scenarios deselected, the same two fixture-order warnings).
Fresh-index PyCharm inspections are clean for both changed/new test files,
including warnings and weak warnings. Whole-repository Ruff lint and formatting
checks pass across 649 Python files. Shell syntax and the native probe's Mac
platform guard passed. The native Qt suite was not repeated for this output-only
backend change; on-screen gesture code is unchanged. Physical Deck acceptance
of the sharper pulse remains pending.


## Current-source haptic research and comparison, December 8

The user found the new native click much fainter than Steam's touchscreen
keyboard. Medium to High in Steam made no difference. Their log confirms native
output on `/dev/hidraw3`, 2,000 us, +6 dB, so this result is not from the older SDL
fallback. The user requested current web research and background delegation.

Research found a promising distinction between the existing single timed pulse
and firmware tick/click effects with explicit intensity. In particular,
[Deck-as-controller PR 12](https://github.com/jmedina21/deck-as-controller/pull/12),
merged October 6, 2026, reports captured native Deck traffic: tick strengths
changed with intensity levels 1/3 rather than gain, using a 13-byte command
payload. Valve's current API and SDL's protocol definitions independently expose
intensity and effect types; neither establishes Steam's exact keyboard waveform.
[HAPTICS.md](HAPTICS.md) records source links, the gain/API distinction, and the
conflicting raw side-selector documentation.

`bash scripts/deck-haptics.sh effects` now compares seven labeled finite samples:
A is the unchanged app pulse; B–D are tick level 3, click level 3, and click level
4 with raw selector 2; E–G repeat those firmware effects with raw selector 3.
Effects use zero gain and zero continuous/tone/script parameters. The comparison
shares the existing output-only validated descriptor and cleanup/retry path.
It never grabs or reads input, writes controller settings, or sends train commands.
The normal app default remains the existing single pulse until physical results
identify a more prominent effect and resolve selector behavior. Ask which letter
was strongest and how it compared with the touchscreen keyboard's click.

Haptic comparison validation: all 48 focused haptic tests passed, and all 11,296
unit tests passed (35 skipped, 76 native scenarios deselected, the same two
fixture-order warnings). Fresh-index PyCharm inspections of the modified test
file are clean, including warnings and weak warnings. Repository Ruff checks,
shell syntax, and the comparison CLI's Mac platform guard passed. Native Qt
input/gesture scenarios were not repeated for this output-only diagnostic.
Physical A–G comparison and selection of a new app default remain pending.


## Deck control readability and independent editor panes, December 8

The user requested the following GUI batch before investigating the AMC2 motor
control panel and its reported two-pane freeze. Motor work is explicitly queued
after this batch is checked in and pushed.

Deck Aux identifiers retain the prior four-point font reduction and now reserve
14 pixels on the right for hold/repeat decorators, fitting the label if needed.
At native size their nominal primary label is 14 points on a 96-DPI screen.
Main engine icons use the available face height with less top padding. The shared
Deck workspace keeps a three-pixel top/bottom inset instead of eight, recovering
ten vertical pixels for every scope. At 1280 by 800, control rows now fit at
72 pixels and main icon canvases at 44 (previously 70/35); engine artwork stays
76 pixels. Ordinary Pi/Mac geometry, fonts, and eight-pixel insets are preserved.

Railroad-speed key captions use the compact shared 13-pixel base on Deck. Their
chevrons are centered and scale uniformly within the icon area, avoiding the
corner decorators. Canvas visibility/availability repaint hooks ensure both
panes draw their arrows on first display. Deck Set Address uses a smaller bold
two-line label with width/height fitting within the main face.

Physical Deck Menu toggles roster Options for Route, Switch, and Accessory.
Closing restores the filter tab captured on opening if it still exists, or All
when absent/unavailable. Close/Escape use the same restoration. Editors still
block opening Options; Engine/Train Menu keeps its existing roster toggle.
The route action caption is now Align on Pi, Deck, and Mac; its command flow
and route state reporting are preserved.

The address keypad's Close/Set footer keys share a minimum 145-pixel width.
Deck scope keypads size and position within their calling panel. First-open
mapping is refreshed after the owning window's animation/layout phase, matching
the established All Stop positioning technique and handling scaled previews.

The user then clarified that every Deck editor must remain in its originating
pane and leave the opposite pane operational. Shared PanePopupScope handling
covers editor dialogs, keypads, keyboards, command panels, LCS/configuration,
search/options, and confirmations. The Deck uses a local input shield while
retaining both global All Stop controls above it. Popup ownership is passed
through reparented search fields/keyboards; ordinary Pi/Mac popup behavior is
preserved. Options and Search/Sort retain their existing roster/header placement.

Final GUI validation: 11,296 unit tests passed (35 skipped, 78 native scenarios
deselected, the same two preexisting fixture-order warnings). The complete native
run passed 75 scenarios and found one scaled-keypad boundary issue plus two
new-test Qt-anchor converter issues. Those were corrected without weakening the
boundary assertions; all four affected native keypad/pane scenarios then passed
in 61.51 seconds. The resulting 78 scenarios are covered by that full run and
the focused rerun. Whole-repository Ruff lint/format checks pass across 650 Python
files. Fresh-index PyCharm inspections are clean for all four changed/new test
files, including warnings and weak warnings.

Actual two-pane window probes verified both calling-panel keypad bounds, wider
equal footer keys, operation of the opposite pane with the editor still open,
and both global All Stop controls with command callbacks mocked. Native renders
verified Aux decorator clearance, centered/fitted speed and Set Address keys,
expanded Deck vertical space, and preserved 76-pixel engine artwork. Pi/Mac font
probes preserve their previous values. The haptic comparison is included, while
the app's selected native pulse remains unchanged pending physical comparison.


## Deck AMC2 image removal, December 8

After pulling and restarting at `8d79943b5`, the user confirmed that opening
AMC2 Motors no longer freezes either pane. That confirmation predates the image
removal below; removing artwork is not presented as the freeze fix.

The Deck AMC2 operating view now omits the board-image row and gives its height
to the motor/light controls. Configure remains available at the right of the
Motors/Lights/Info tabs, aligned to their visible baseline so the controls do not
cover the button. Ordinary Pi/Mac AMC2 artwork and other accessory artwork retain
their existing layout.

An isolated real two-pane window with a parsed AMC2 configuration verified that
both motor and all four light controls fit, Configure opens within its pane,
and the opposite pane remains operational. Opening the controls and changing
Motors/Lights tabs sent no PDI/TMCC commands. A GUI heartbeat continued while
Motors was displayed, and the standard profile retained its image/Configure row.

Validation: all 11,296 unit tests passed (35 skipped, 78 native scenarios
deselected, the same two preexisting fixture-order warnings). Both affected
native accessory scenarios passed. Whole-repository Ruff lint and formatting
checks passed. This layout-only change adds or modifies no test files; the real
window geometry/interaction probe supplements the existing native scenarios.

The subsequent Deck-only refinement makes each motor/light On/Off key square,
using its width as its preferred height. Icons and labels fit the available face
height, leaving more vertical travel for the sliders. At native Deck size the
motor sliders gain 36 pixels and the light sliders gain about 82 pixels compared
with the image-free layout's previous rectangular keys. Configure uses a beveled
button face and stays right-aligned in the tabs row. Power-key gestures and
ordinary Pi/Mac sizing are preserved.

Square-key validation: all 11,296 unit tests passed, both affected native
accessory scenarios passed, and the real two-pane render/interaction probe
verified square dimensions, full Configure-button access, and taller sliders.
Whole-repository Ruff checks passed; no test files changed for this refinement.

## Haptic comparison remains faint, December 8

The physical Deck user reported that only A, C, and D from the firmware-effect
comparison were perceptible, and all were barely noticeable. No stronger normal
app preset has been selected from those results.

The background investigation found that current Steam keyboard code separately
plays a typing sound as well as requesting a haptic effect. Its audible click
therefore does not establish actuator strength alone. Valve documents repeated
haptic pulses as easier to notice. The existing native pulse already uses the
Linux driver's documented maximum +6 dB gain.

`bash scripts/deck-haptics.sh bursts` now compares the unchanged app pulse with
three short finite repeated patterns at the same peak gain: at most 12, 20, and
30 milliseconds. Each pattern is one validated HID feature report with bounded
firmware repetition. There are no input reads, controller setting changes, or
train commands. The normal app default remains unchanged pending a physical
comparison. See HAPTICS.md for current source links and protocol details.

All 61 focused haptic tests passed. Fresh-index PyCharm inspection of the
modified test file reported no findings, including warnings and weak warnings.
Shell syntax, wrapper dispatch, and changed-file Ruff checks passed.

Final combined verification: all 11,309 unit tests passed (35 skipped, 78 native
scenarios deselected, the same two preexisting fixture-order warnings), and
whole-repository Ruff lint and formatting checks passed.


## LCS configurator pointer scrolling and overflow cues, December 8

The user approved the revised AMC2 motor controls but reported that the LCS
configurator opened by Configure would scroll with the joystick, not a finger.
A real Deck-window probe found native touch drags working but mouse-event drags
failing, both on blank space and when starting over an option key. The physical
Deck's event delivery was not captured, so that distinction is recorded rather
than claiming its touchscreen event type was established.

The three LCS configuration scroll pages now share Deck pointer handling that
keeps native touch flicking and adds the mouse drag path already used by Admin.
Drags starting on option keys scroll without changing their selections; ordinary
taps still select an option. Joystick scrolling and opposite-pane input remain
available. Non-Deck input behavior and layout are preserved.

When a Deck configuration page overflows, it reserves space for a persistent,
wider scrollbar and shows a pinned More below/More above cue above the footer.
The cue follows the scroll position and disappears when the content fits. The
scrollbar remains visible while idle rather than fading away. Native renders
verified the cue, thumb, reserved gutter, and unobscured option keys.

Validation: all 11,309 unit tests passed (35 skipped, 79 native scenarios
deselected, the same two preexisting fixture-order warnings). All four focused
native scenarios passed: the new real two-pane scrolling test, existing LCS
readback/layout coverage for Pi and Deck dimensions, and both popup-isolation
profiles. Fresh-index PyCharm inspections and a final inspection rerun of the
new test file reported zero findings, including warnings and weak warnings.
Whole-repository Ruff lint/format checks passed across 651 Python files.


## More LCS content space and a single scroll cue, December 8

The user confirmed that finger scrolling works after `d7e9cd505` and requested
more content space above Cancel/Back/Next. Deck LCS pages now reclaim 24 pixels
from the extra footer separation while retaining a clear gap around the cue and
actions. Pi/Mac footer spacing and the existing compact review footer are
preserved.

The cue now shows More below at both the top and middle of a scrollable page,
then More above at the bottom. It never displays both messages together. The
persistent scrollbar indicates the current position and available travel in
both directions. Native regression coverage explicitly checks the midpoint as
well as the two endpoints, alongside touch, mouse, joystick, and option taps.

Verification: both affected native LCS scenarios and all 11,309 unit tests passed
(35 skipped, 79 native scenarios deselected, the same two fixture-order warnings).
Fresh-index PyCharm inspections of the updated test file and whole-repository
Ruff checks passed. Native geometry probes verify the additional 24 pixels of
content height in each Deck pane.

The user subsequently reported a separate stall when sending Configure, lasting
until a response arrived. Investigation found synchronous request.send calls in
LcsConfigController.configure on Qt's thread. That command-delivery issue is the
next fix; the spacing/cue change does not claim to address it.


## Nonblocking Configure and Deck accessory refinements, December 8

Configure previously called each programming/verification request's send method
on Qt's thread. A client send can wait synchronously for its TCP acknowledgment,
preventing scrolling or repainting until it returns. Each LCS controller in the
Qt app now owns a separate queued command sender. One immutable batch retains
the existing request order and delay values. Completion/error signals return to
Qt, and the readback timeout starts after transport has scheduled the batch.
Late completion from a closed or replaced attempt cannot revive its feedback.
Closing never waits for the worker; other-pane cab commands use their own sender.
This delivery fix applies to all Qt profiles, without changing Pi/Mac layouts.

The user also requested Deck-only accessory refinements. Generic accessory
throttles now reach the bottom of the controls area instead of reserving room
for the engine-only state strip. Main key positions/heights stay unchanged.
Dir/+/− keys are 20 percent smaller in both dimensions, with fitted fonts. The
shared ACC tab inside configured accessories receives the same Deck sizing.
Accessory Info now has the standard footer gap before Clear/Save. Ordinary
Pi/Mac layouts retain their existing geometry.

Actual two-pane probes measured an 80-pixel taller generic throttle, exact
20-percent action-key reductions, unchanged main control keys, and a 44-pixel
Info footer gap. Native tests hold a configuration send open while verifying
review scrolling, other-pane Bell delivery, and nonblocking close. Unit tests
verify deferred readback timing, delivery-error feedback, and stale completion.

The user's subsequent Keystone Fluid Co. ACC29 proposal is a separate preview:
center its artwork over Controls/ACC/Info in the left column and place a full-
height throttle beside that column. That rearrangement is not included yet;
the user requested a visual mockup first. All proposed layout work is Deck-only.

Release verification: all 11,312 unit tests passed (35 skipped, 80 native
scenarios deselected, the same two preexisting fixture-order warnings). Seven
focused native cases passed across LCS scrolling/delivery/readback, Info tabs,
and accessory control gestures. Fresh-index PyCharm inspections of both modified
test files reported zero findings, including warnings and weak warnings. The
readback tests use public constructor injection for the queued sender. Whole-
repository Ruff lint and formatting checks passed across 651 Python files.

The generic-throttle/Info layout portion was pushed separately as `2302bebb3`
so the user could pull it before completion of the Configure-delivery inspection.
The Keystone preview is stored outside the repository for review and has not
changed the configured accessory's three-tab/image arrangement in production.


## LCS module selection keeps its footer visible, December 8

The user's next photo showed five module-type choices pushing the first-page
Cancel/My Modules/Next row below the popup boundary. Module selection now uses
the shared configuration scroll area. The header and footer remain outside it;
the choices/warning scroll when they exceed the available height. The Deck gets
the persistent scrollbar, single overflow cue, touch/mouse drag support, and
joystick scrolling/reveal already used by later pages. Ordinary portrait Pi/Mac
selection layout retains its intrinsic content height. My Modules already uses
a separate ListView above the same fixed footer.

Native regression checks in both real Deck panes verify that the overflowing
first-page list ends above the footer, all action-button bottoms remain inside
the panel, and joystick scrolling works. The two scrolling/delivery scenarios
and the existing LCS layout/readback scenario passed together.

The user refined the generic Pad39A throttle key sizing: retain the current
fonts and reduce the key dimensions by 15 percent relative to their original
size, replacing the earlier 20-percent dimension reduction. The full-height
throttle and main control-key spacing remain as previously verified. This
refinement is Deck-only and uses the shared generic accessory throttle keys.

The first-page release checks passed all three affected native LCS scenarios
plus the Deck panel-navigation scenario. Fresh-index PyCharm inspection of the
modified native test file reported zero findings, including warnings and weak
warnings. The revised Pad39A dimension ratio and unchanged main-key positions
were checked in the actual two-pane window. Whole-repository Ruff checks passed.

Final verification after the 15-percent sizing refinement: all 11,312 unit tests
passed (35 skipped, 80 native scenarios deselected, the same two fixture-order
warnings). The four affected native LCS/navigation cases, real-window geometry
probes, fresh-index test inspections, and repository Ruff checks all passed.


## Approved full-height configured-accessory throttle, December 8

The user approved implementing the Keystone Fluid Co. mockup. On Deck and the
explicit Mac Deck preview, configured accessories with a shared TMCC address
now center their artwork above the full width of Controls/ACC/Info in the left
column. The relative throttle occupies the right column from the artwork's top
to the bottom of the control area, remaining available on all three tabs. The
existing four-tab uncoupler layout and ordinary Pi/Mac layouts are preserved.

AccessoryThrottle.qml now contains the existing relative throttle, Dir/+/−
keys, held-target capture, 200-ms repeat, and spring return. Both inline
accessory throttles and the new full-height column use this one component.
Current fonts and the approved 15-percent button dimension reduction are
preserved. Hiding/disabling the throttle, switching targets, or changing the
configured accessory tab releases held intent to neutral on the captured target.

Actual 1280-by-800 two-pane renders used the user's Keystone configuration and
artwork. Each operating pane measured a 608-pixel throttle column and 379-pixel
slider, with centered 140-pixel artwork and aligned three-tab width. New native
coverage checks the layout at multiple widths, touch spring return, repeat and
tab cancellation, target changes, and ordinary-profile restoration. Existing
accessory gestures and uncoupler checks passed with the shared component.

Release validation: all 11,312 unit tests passed (35 skipped, 81 native scenarios
deselected, the same two preexisting fixture-order warnings). All seven native
accessory scenarios passed. Fresh-index PyCharm inspection of the modified test
file reported zero findings, including warnings and weak warnings. Whole-
repository Ruff lint/format checks passed across 651 Python files. The actual
two-pane Pad39A regression probe also retained its throttle height, exact
15-percent key dimensions, original key spacing, and 44-pixel Info footer gap.


## Tab-specific configured-accessory layout, December 8

The user clarified the intended Deck behavior after viewing the implementation:
the compact artwork and full-height vertical boom belong only to the ACC tab.
Controls and Info should retain the Raspberry Pi arrangement with a full-width
artwork area and no vertical throttle column. A shallow full-width ACC image
banner was considered as an alternative, but the tab-specific layout preserves
more slider travel and matches the clarified request.

The full-height layout condition now includes ACC selection. Its existing
bindings automatically restore the normal artwork width, tab strip, and content
width on Controls/Info. Switching away from ACC still releases held input to
neutral on its captured target. Pi and ordinary Mac profiles are unchanged.

Native tests explicitly verify full-width Controls and Info artwork, absence of
the vertical column there, restoration when returning to ACC, and neutral
release while physical tab navigation occurs during a held command. The test
invokes the tab action while the original mouse pointer is held, avoiding an
invalid second left-button press. Real two-pane renders use the user's Keystone
artwork/configuration and confirm each tab's geometry.

Validation: all 11,312 unit tests passed (35 skipped, 81 native scenarios
deselected, the same two preexisting fixture-order warnings). Both affected
native accessory scenarios passed. Fresh-index PyCharm inspection of the updated
test file reported zero findings, including warnings and weak warnings. Whole-
repository Ruff lint and formatting checks passed across 651 Python files.


## Relative slider release and Deck joystick control, December 8

### Spring return and GUI responsiveness

The fluid-boom investigation reproduced a shared Qt defect: accessory relative
throttle and configured analog operations called request.send on Qt's thread.
A blocked transport acknowledgment prevented release handling and repainting.
This affected Pi, Mac, and Deck profiles. Production startup now gives each
accessory controller an owned QueuedCommandSender, independent of the cab sender
and the opposite pane. Shutdown closes that sender without joining transport.

The shared VerticalThrottle now draws an idle relative thumb at neutral rather
than following delayed command echoes, and spring return bypasses the optional
100-ms position animation. Pointer cancellation also clears held display intent.
CAB-1 joystick intent is previewed locally while held and cleared immediately
on release; late echoes cannot displace the idle thumb. Absolute speed and
AMC2 level sliders retain their setpoint behavior.

### Joystick orientation and fine control

The Deck Qt router uses the currently visible accessory slider: left/right for
a horizontal boom and up/down for a vertical throttle. The visible QML control
owns its repeat timer, target capture, and release; the router does not add a
second repeat stream. Info and other tabs without a slider do not operate a
hidden boom. Pane targeting remains independent of focus. Context changes,
popups, focus changes, and disconnects retire held intent.

When Dir is displayed, the other axis mirrors its toggle action, once per
strong deflection with the existing threshold/hysteresis. This also applies to
CAB-1 and transformer cabs whose Dir key toggles direction. Other engine cabs
retain their existing forward/reverse bindings.

Horizontal relative sliders now have left/right arrow step keys when the row
has at least 240 pixels of width. A tap sends one relative step; holding repeats
and release centers the thumb. The keys use the shared FunctionButton input
through CabButton. Their 44-pixel minimum touch width leaves room for the slider.
Existing vertical +/− keys remain. The step-key addition applies across Qt
profiles without altering the Pi's existing control placement. Empty slider
rows are hidden in button-only operations, preserving the header/image gap.

### Slider delivery audit

All eight slider declarations in the Qt QML tree were traced through delivery:

| Control | Production delivery |
| --- | --- |
| Engine/CAB-1 target throttle | Existing queued cab sender |
| Cab horn, train brake, and momentum lane | Existing queued cab sender |
| Generic/ACC relative accessory throttle | New per-controller queued accessory sender |
| Configured accessory analog/boom slider | New queued accessory sender |
| AMC2 motor and light sliders | New queued accessory sender, preserving PDI/TMCC packet order |
| Layout motor/light tile sliders | Same shared AMC2 controller and queue |
| State-value dialog sliders | Draft-only movement; Apply uses the queued cab sender for momentum, brake, labor, and RPM |
| Speed-limit dialog slider | Draft-only movement; Apply already uses the background field-update worker |

The audit found and removed direct GUI-thread sends in AMC2 level delivery as
well as the relative accessory paths. The native audit deliberately blocks the
real send boundary for each delivery family, checks the sending thread, and
requires Qt timers and a rendered frame to complete before acknowledgment.
Relative-slider scenarios cover mouse and touch release in Pi, PyCab, and Deck
profiles, opposite-pane command delivery, stopped repeats, both joystick targets,
late feedback, tab cancellation, Dir latching, and arrow tap/hold behavior.

Validation: all 11,312 unit tests passed (35 skipped, 85 native scenarios
deselected, the same two preexisting fixture-order warnings). All four new
native scenarios and the affected accessory, train-linked CAB-1, and Deck
routing/throttle regressions passed. Real two-pane renders confirmed the arrow
keys fit without changing the header, artwork, power-button/Dispense spacing,
or vertical ACC layout. Fresh-index and final PyCharm inspections of the new
test file reported zero findings, including warnings and weak warnings. Whole-
repository Ruff lint/format and patch-whitespace checks passed.


## Relative-feedback roster starvation and repeated stick strokes, December 8

The user reported another stuck boom thumb, intermittent negative joystick
motion, and loss of response in both panes after release. Transport already ran
on the accessory worker. The earlier validation missed an independent GUI cost:
every received relative-speed command emitted commandReceived and rebuilt the
entire accessory catalog on Qt's thread. A standalone rebuild with 98 accessory
records measured about 82 ms on the Mac before QML refresh work. Repeated
feedback in two panes could therefore delay subsequent input and release.

Relative-speed feedback now bypasses the roster path completely: it never emits
commandReceived or the catalog's changed signal. AMC2 relative packets can also
change live motor levels, so those use a separate operatingChanged notification
for the selected operating view and layout motor controls. This preserves live
values without reconstructing or notifying the accessory roster. Other command
and discovery notifications retain their existing behavior.

A second source amplified the traffic. The native Deck reader reports an active
stick on each poll; the vertical accessory throttle sent on every unchanged
report as well as on its 200-ms repeat timer. It now sends immediately only when
intent changes, leaving held repetition to the existing timer. Center/release
still retires the held target, and the full −5..+5 range remains available.

The new native regression seeds 98 accessory records, exercises the real SDL
provider and Qt poll path, repeats down/release/down, and reverses sign directly.
It runs both the horizontal boom and vertical ACC slider, then repeats the
negative stroke on a CAB-1 engine throttle. Worker-thread feedback bursts reach
both actual catalog callbacks. Assertions require zero roster rebuilds, one
initial send despite repeated identical polls, immediate centering, off-GUI
transport, opposite-pane operation, and successful repainting. The routing unit
regression failed against the previous code because all 30 relative echoes
notified the roster; it passes with the corrected path.

The horizontal trough now extends across the slider's available width. Arrow-
to-trough gaps measure at most 16 pixels, removing the former half-thumb-width
insets. Pointer travel, step keys, and the −5..+5 mapping are preserved. A real
two-pane render confirmed the tighter spacing and retained header/power spacing.

Verification: all 11,313 unit tests passed (35 skipped, 86 native scenarios
deselected, the same two preexisting fixture-order warnings). Eight affected
slider/accessory native scenarios and the real two-pane layout scenario passed;
the final extended CAB-1 reentry check also passed. Both modified test files had
clean PyCharm inspections, including warnings and weak warnings. Whole-repository
Ruff lint/format and patch-whitespace checks passed. This shared feedback fix
applies to Pi, Mac, and Deck Qt profiles.


## Quieter haptics and taller Deck relative trough, December 8

All haptic messages now use DEBUG, including initialization, first output,
fallbacks, and cleanup failures. The output helper inherits debug mode from the
parent at launch, so `-debug` still exposes the diagnostics. Pygame's startup
banner and the actual feedback patterns are unchanged. This logging change
applies across platforms.

Deck joystick recentering now clears local relative-throttle intent and stops
repeats without sending RELATIVE_SPEED 0. The generic vertical accessory path
previously sent that unnecessary packet; configured horizontal and CAB-1
joystick paths already omitted it. Touch/mouse and step-key release behavior
remains unchanged. Native coverage checks both accessory orientations and the
CAB-1 throttle for absence of joystick neutral packets, with transport still
off Qt's GUI thread and feedback excluded from roster notifications.

On the Deck and explicit Mac Deck preview, the vertical accessory Dir, +, and
− keys are 20 percent shorter than their previous dimensions. Width and font
sizes are unchanged. The slider fills the released height: in the real two-pane
render, each key shrank from 57.9 to 46.3 pixels and the slider grew from 379 to
412 pixels. The Pi and ordinary Mac layout are unchanged. Native assertions
verify key heights, fonts, and that the trough occupies the space between the
step keys apart from the existing layout gaps.

Validation: all 11,316 unit tests passed (35 skipped, 86 native scenarios
deselected, the same two preexisting fixture-order warnings). Seven affected
native slider/accessory scenarios passed. Both modified test files had clean
PyCharm inspections, including warnings and weak warnings. Whole-repository
Ruff lint/format and patch-whitespace checks passed.


## Compact Deck accessory roster, December 8

The user approved the Inline actions proposal for Steam Deck only and asked to
retain the existing color coding and usable touchscreen targets. The ordinary
Pi and Mac layouts remain unchanged; explicit Mac Deck preview uses the Deck
layout.

Deck plain ACC rows now have base heights of 62, 86, and 112 pixels for Small,
Medium, and Large. Other accessory rows use 76, 94, and 116 pixels as their
base heights, growing when wrapped content needs more room. Row-size changes
primarily add padding; Deck names use 20-pixel type, state summaries use 16,
and LCS assignments use 14. ID badges retain category colors. Operating
artwork stays in the badge, and the redundant Sensor Track image is omitted
from Deck roster rows.

BPC2 and ASC2 actions now sit beside the identity area. On, Off, and Hold are
64 by 48 pixels; Edit is a 48-pixel square pencil key with an accessible Edit
label. Green/red power icons, selected-button feedback, On/Off/unknown row
colors, and the blue active-row border are preserved. The shared button and
row-body gesture handlers still own taps, holds, drag cancellation, double
taps, captured targets, and feedback arriving during a held touch.

Small operating rows replace LCS assignments with their live operation summary
under the name, inside the border. Medium and Large restore assignments and
retain the summary. The row grows to contain its actual content instead of
allowing status text to cross the border. Sensor rows display the configured
option from the same choices used by their editor in place of Sensor Track ID
metadata. Separate activity text avoids repeating the configured directions.
The model retains the old summary and assignment fields for Pi and Mac.

Validation: all 11,319 unit tests passed (35 skipped, 87 native scenarios
deselected, the same two preexisting fixture-order warnings). The new native
Deck regression checks all row sizes at 480, 639, and 720 pixels; button bounds
and caption fit; touch presses and holds during feedback; row-body hold and
double-tap behavior; scroll cancellation; category/state/focus colors; and
restoration of the ordinary profile. The existing ordinary-profile roster
regression also passed. A real QML Small render fits all six sample entries
without status overlap. Both modified test files had clean PyCharm inspections,
including warnings and weak warnings. Whole-repository Ruff lint/format and
patch-whitespace checks passed.


## Deck accessory Back and Options return, December 8

Physical B now invokes AccessoryOperatingView's existing closeRequested action
for Operating and generic TMCC accessories. The on-screen Back handler still
owns closing Info and checking unsaved edits. Qt's router claims this context
before the shared accessory command bindings, while leaving help, choosers,
LCS configuration, and other scopes to their existing handlers. Engine B
continues to send Bell.

Menu now captures the selected accessory, Operating tab, device control tab,
and TMCC Info state before opening roster Options. Menu or B closes Options
and restores that destination. The on-screen Close key and X use the same
restoration. Closing Options opened from the roster returns there. Scope
navigation clears the saved destination, and a missing or changed selection
cannot reopen stale controls. The existing Menu behavior in Switch, Route,
Engine, and Train scopes is preserved. Pi and ordinary Mac UI behavior is
unchanged.

The native two-pane regression exercises Controls/ACC/Info return, all four
Options close paths, B through the actual Back signal, roster-origin Options,
scope-change cancellation, unchanged Engine Bell, absence of accessory
commands, and independence of the other pane. The existing button and panel
navigation scenarios also passed. All 11,319 unit tests passed (35 skipped,
88 native scenarios deselected, the same two preexisting fixture-order
warnings). The new test had clean fresh-index PyCharm inspections, including
warnings and weak warnings. Whole-repository Ruff lint/format and patch-
whitespace checks passed.


## Compact stacked roster identities on every platform, December 8

The user approved stacked category/TMCC ID/road-number badges for Engines,
Trains, Switches, Routes, and Accessories on all platforms. Road numbers have
at most four digits; retain their # prefix and leading zeros. Titles have at
most 32 characters and must scroll when they do not fit. The compact Pi preview
was selected to preserve its existing 76-pixel Small switch/route rows.

RosterIdBadge is now the common identity presentation. Standard badges use the
approved 68-by-64-pixel form with 11/22/12-pixel category/ID/road type. Shorter
existing Engine/Accessory slots use the same arrangement with compact 10/20/11
type, avoiding a row-height increase. Missing road numbers produce no empty #
label. Road numbers no longer consume title or metadata space. Operating
accessories retain their artwork beside the numeric badge. Existing category,
state, selected-key, and active-row colors remain.

All row heights and row-size choices are preserved. Switch and Route titles now
use the existing MarqueeLabel at every row size instead of wrapping and eliding
larger titles. Engine, Train, and Accessory titles retain their marquee path.
The Deck additionally reclaims four pixels beside its scrollbar, gives the
short plain-ACC badge more room within its existing row, and uses 70-by-48-pixel
On/Off/Hold keys with centered icon/caption groups. Edit has one shared pencil
button and an accessible Edit label on Switch, Route, and Accessory rosters
on every platform. All input still uses the existing FunctionButton handlers.

Validation: all 11,319 unit tests passed (35 skipped, 89 native scenarios
deselected, the same two preexisting fixture-order warnings). Five affected
native scenarios passed. The new scenario covers every scope, all three row
sizes, Pi/Mac/Deck profiles, four-digit road labels, label/button bounds,
unchanged heights, complete 32-character titles, actual marquee travel, and
absence of presentation-triggered commands. Existing switch, accessory, touch,
color, and Deck-preview regressions also passed. The native fixture destroys
its scene before its controllers/application to preserve Qt teardown order.
All five changed test files had clean PyCharm inspections, including warnings
and weak warnings. Whole-repository Ruff lint/format and patch-whitespace
checks passed.


## Deck motor, panel, and badge refinements, December 8

AMC2 Motors now uses 64-pixel square On/Off keys on Deck and explicit Deck
preview. The existing synchronization button reads Sync and sits between the
two motor panels. Removing its bottom row and shrinking the power keys gives
404 pixels of slider height instead of 271 at a 639-by-520 control area. Single
and double taps, readback-based synchronization availability, colors, and
background command delivery are preserved. Pi/Mac motors and the Lights tab
retain their existing geometry and synchronization behavior.

Deck Engine/Train state tiles extend downward through the previous bottom gap.
At 1280-by-800, the row grows from 38 to 48 pixels, its top stays at the same
position, and four pixels remain above the actual scope keys. The user asked
for a one-pixel reduction after reviewing the initial 49-pixel version; this
keeps the tiles clear of the scope frame. Responsive layouts can allocate less
height when the operating controls require it. Ordinary Pi/Mac tiles are
unchanged.

Deck popups now reserve the header area containing the existing All Stop key,
including nested keyboards and full-window controller help. The normal key
keeps its existing input flow and overlay visibility; no duplicate popup key
is added. Pane-local shielding and opposite-pane operation remain intact.
Manage PyTrain retains its own necessary header All Stop because it replaces
the normal cab page. All of its popups must leave that key exposed too.

The Deck Active engine/train sidebar now top-aligns with the throttle and tab
tops. Cards pack identity, title, and live-state lines without a stretching
blank title area. Cards use at least 88 pixels and expand for two-line names;
the 44-pixel dismiss key, colors, selections, linked cars, and scrolling remain.
Aux face labels now use symmetric decorator clearance and center on the full
key. All three share one fitted font size, measured against the widest caption,
so Aux 1 cannot grow larger than Aux 2/3. Pi/Mac have no extra Aux inset, so their presentation remains unchanged.

The shared roster badges on every platform and scope keep their existing
sizes. Category and road-number text gain one pixel; explicit compact line
boxes leave an extra pixel above the category without increasing row heights.
Standard category/ID/road sizes are 12/22/13, and tight badges use 11/20/12.
The main ID font, four-digit road numbers, and title marquee behavior remain.

On Deck, Manage PyTrain uses the persistent 14-pixel scrollbar and the same
single-direction hint as LCS configuration: More below until the bottom, then
More above. Reducing the former footer gap gives the scroll area more height.
Physical X and Escape invoke the same Close signal as the on-screen key,
retaining the underlying operating destination. A follow-up haptics change will
hide the Local Feedback section when no usable output backend is available;
capability detection belongs outside Qt's GUI thread, including when the saved
preference is disabled.


Verification: all 11,319 unit tests passed (35 skipped, 90 native scenarios
deselected, the same two preexisting fixture-order warnings). Eleven affected
native Qt scenarios passed, including real mouse/touch motor and Admin actions,
background slider delivery, all-profile/all-scope badges, pane navigation,
Info/LCS/keypad behavior, popup All Stop access, and the final uniform Aux font.
All three modified test files had clean PyCharm inspections, including warnings
and weak warnings. Whole-repository Ruff lint/format and patch-whitespace checks
passed. Physical Deck evaluation of the new dimensions and hint presentation
remains with the user. Haptics capability gating is a separate follow-up.


## Haptic capability, larger Aux captions, and Info header audit, December 8

Manage PyTrain now hides both Local Feedback and Button Haptics when no usable
output is detected. HapticFeedback.available is updated through queued Qt
signals from the isolated output helper. SDL uses its non-vibrating capability
query; Deck validates its writable HID endpoint; Mac requires an attached
actuator flag as well as AppKit. No test pulse is generated. Saved-disabled
feedback retains a quiet capability/hotplug monitor so compatible hardware can
show the setting again and allow re-enabling. Saved preferences are preserved,
and shutdown retains the existing best-effort behavior.

The user requested a further two-point increase for all Deck Aux captions.
The shared fitted base remains identical across Aux 1/2/3, with two actual
points added afterward. Captions stay horizontally centered, using the face's
full width and lower alignment to retain gesture-decorator clearance. Ordinary
Pi/Mac caption dimensions remain unchanged.

The popup audit found additional standalone Info headers outside the shared
Popup component. Deck Engine/Train Info opened from a roster and standalone
Accessory Info now reuse their originating roster header and All Stop key.
Record title/ID replace the roster summary, and the Info body begins below the
header. There is no added Deck Info Stop key. Existing Info tabs already reuse
their operating header. Keypads, keyboards, search/sort, LCS, switch/route
editors, confirmations, menus, and help were checked. Manage PyTrain retains
its own header as the explicit exception. Disabling an underlying roster no
longer disables its visible emergency halt key, including on other profiles.
Pi/Mac Info page geometry is preserved.


Verification: all 11,331 unit tests passed (35 skipped, 91 native scenarios
deselected, the same two preexisting fixture-order warnings). Ten affected
native scenarios passed, including six haptics cases, final Aux/preview and
Admin checks, all-profile popup halt access with the three standalone Deck Info
paths, and existing Info navigation. The added capability case checks the
actual shared Manage UI on Pi/PyCab/Deck, loss/restoration, preserved settings,
and disabling/re-enabling by mouse. The Info check requires the identical
original stop key, active while the roster is disabled, with Info kept open
after halt. All four modified test files have clean PyCharm inspections,
including warnings/weak warnings; the haptics files used a fresh index. Ruff
lint/format and patch-whitespace checks pass across the repository.


## GUI thread risk register and pending route feedback, December 8

The requested risk register is [GUI_THREAD_RISKS.md](GUI_THREAD_RISKS.md). It
records eleven audited areas, code references, impact, proposed remedies, and
verification or explicit acceptance requirements. No risk has been accepted.
G01 route delivery is addressed in the route-feedback revision; the other ten
remain open. Admin's RESYNC send already runs on a worker. Its status polling,
background sync notification volume, GUI-side model rebuilding, and state-lock
reads require further work; moving that existing send alone would not resolve
the reported Close freeze.

Route requests now immediately pulse their roster row on every Qt platform.
The pulse stops when feedback reports Aligned, the record disappears, or ten
seconds pass. Existing state colors remain beneath the pulse. Repeated
requests restart that route's deadline; other pending routes keep their own.
Align, the row gesture, physical/controller selection, and layout route
activation use the same OpsController route path. Production delivery uses
the shared background sender, and standalone route controllers create an
owned background sender rather than calling transport on Qt. Closing does
not join a blocked sender.

The IR Track work remains queued: compact Deck option spacing, Deck-only
artwork removal, X/D-left cancel without changing the applied choice,
A/D-right apply the highlight, Up/Down highlight navigation, and B to the
roster. The Admin sync watcher/Close fix remains outstanding in G09.


Route-feedback verification: all 11,335 unit tests passed (35 skipped, 92 native
scenarios deselected, the same two preexisting fixture-order warnings). The new
native route scenario and the existing full roster/filter/gesture/color scenario
passed. Fresh-index PyCharm inspections of the new test file have zero findings,
including warnings and weak warnings. The test singleton is isolated so it does
not affect subsequent Info/roster tests. Repository-wide Ruff lint/format and
patch-whitespace checks passed. No acceptance decision was inferred for the ten
remaining risks in the register.


## Additional Deck Aux caption increase, December 8

Fast-tracked a further three-point increase for Aux 1, Aux 2, and Aux 3 on
Steam Deck and its explicit preview. The shared fitted base now receives five
points total, including the two-point increase already pushed. All three
remain the same size and horizontally centered. Pi and ordinary Mac captions
are unchanged. The real two-pane native scenario verifies the actual point
size, matching fonts, centering, caption fit, and restoration of other profiles.
It passes, as do the full unit suite, clean PyCharm inspection of the changed
test file, and repository-wide Ruff lint/format checks. This small revision is
separate from the ongoing Admin, sensor-track, and GUI-thread-risk work.


## Sensor Track and operating-accessory roster cleanup, December 8

Deck Sensor Track Action and Info views no longer reserve space for the LCS
track image. Info fields fill the available pane width at actual Deck dimensions;
the existing Pi and ordinary Mac artwork/layout are preserved. Deck Action
choices use six-pixel gaps and 52-pixel touch targets.

D-up/down moves the pending highlight. A or D-right applies it. X or D-left
discards only an uncommitted highlight and never writes an undo command. The
last requested choice stays highlighted while awaiting readback, then returns
to authoritative state after a two-second confirmation window. B invokes the
existing Back action and returns to the roster, including from the Info tab.
Menu/Options return also retains a Sensor Track destination. Production IR
selection now uses the existing background accessory sender.

Deck operating-accessory roster images match their stacked ID badge height at
each row size. Width follows the source image aspect ratio. Other profiles keep
their previous thumbnail dimensions. The approved Aux caption size remains
locked at the separate three-point-increase revision.

Validation: the GUI-only staged tree passed all 11,335 unit tests, with 35 skipped
and 93 native scenarios deselected (the same two existing fixture-order warnings).
The sensor, accessory roster, and shared button/navigation native scenarios
passed. They check actual Deck Info width, Pi/Mac image preservation, selection
semantics, Back/repaint during blocked IR delivery, thumbnail aspect ratio at
all row sizes and three pane widths, and existing colors/gestures. The navigation
fixture supplies its own accessory rows instead of relying on local user data.
This GUI batch precedes the broader G02–G09 work; G10/G11 await discussion.
All three changed test files have clean PyCharm inspections, including
warnings and weak warnings. Repository-wide Ruff lint/format and whitespace
checks pass. The staged GUI tree was verified independently of the unfinished
Admin snapshot work, without restoring or discarding that work.


## Align operating-accessory titles on Deck, December 8

Follow-up to the artwork sizing request: each Deck operating-accessory image
now occupies a fixed area twice its TMCC badge width and exactly its height.
The image stays centered and preserves its own aspect ratio. Blank artwork
retains that area too, keeping title starts aligned. Other profiles retain
their previous image layout. The native roster test checks wide and tall
artwork and matching title positions at all three row sizes and pane widths.

Deck Sensor Track choices now have three-pixel gaps. Reclaiming four pixels
above the device controls lets all ten 52-pixel choices fit at 1280-by-800.
The scrollbar and its gutter disappear when the choices fit; smaller viewports
retain scrolling. Pi/Mac spacing and layout remain unchanged. Native tests
verify the complete list fits, the scrollbar is hidden, the touch-target
height is preserved, and wide/tall accessory artwork retains aligned titles.
Both affected test files have clean fresh-index PyCharm inspections. Native
tests, the full unit suite, and repository-wide Ruff/whitespace checks pass.


## Sensor confirmation return and uniform image cards, December 8

Deck A/D-right now queues the highlighted Sensor Track choice and immediately
uses the existing Back action to return to the accessory roster. X/D-left
discards the highlight, sends no selection or undo command, and returns to
the roster with the configured option preserved. B still uses Back. Native
tests verify both confirmation paths return and repaint while IR delivery
remains blocked, and both cancellation paths preserve device configuration.

Operating-accessory artwork now uses an identical white thumbnail card with
a subtle border, rounded corners, and four-pixel padding. Card width is
20 percent narrower than the preceding two-badge area: 1.6 badge widths,
rounded to a whole pixel. Card height still matches the badge. Images remain
centered and keep their aspect ratio; titles stay aligned for wide and tall
artwork. The Pi and ordinary Mac presentation is unchanged.

The affected sensor, button/navigation, and thumbnail native tests pass.
The full unit suite passes, all three modified test files have clean PyCharm
inspections, and repository-wide Ruff lint/format and whitespace checks pass.
These GUI changes precede the separate G02–G09 background-work revisions.


## Background Admin status and live catalog capture, December 8

Admin now reads its status through cached background snapshots and watches
BASE 0/SYNC 99 via the existing shared state bridge. Production live Engine,
Train, Accessory, Switch, and Route catalog captures also run in workers.
Invalidations coalesce, stale results are discarded, and closing does not join
readers. Startup loads remain unchanged for the separate G11 discussion.
Accessory registry bootstrap is serialized for concurrent catalog readers.

The native Admin regression holds RESYNC transport and status/catalog capture
at barriers while proving Close, physical X, reopening, repainting, and the
other pane's scope button work. Existing roster/filter/color/gesture tests pass
with explicit asynchronous completion waits; their event pump yields to Python
workers. Live identity changes, creation, deletion, colors, and delegates remain
covered. The application retains one shared state-change receiver.

The full unit suite passes, as do Admin responsiveness, route feedback, and
roster native scenarios. All three changed test files have clean fresh-index
PyCharm inspections; whole-repository Ruff and whitespace checks pass. G09 is
verified with controlled blocking; physical sync evaluation remains. G06/G07
are partially addressed, with layout/application and other state-read paths
still open. Continue G02–G09 implementation; G10/G11 are awaiting discussion.


## G02 switch and emergency delivery, December 8

Switch commands and every Qt All Stop path now use background delivery.
Standalone Cab/Accessory/Switch controllers create an owned sender when needed.
Layout All Stop uses its cab. Existing button handlers, gestures, popup access,
and global halt packet are preserved. The common sender gives halt requests
a separate worker so a blocked ordinary acknowledgment cannot delay Stop.
Ordinary Reset/Bell/Smoke ordering is preserved; shutdown does not join workers.

The full suite passed 11,346 unit tests, with 35 skipped, 95 native scenarios
deselected, and the same two existing fixture-order warnings. The new native
regression covers the real All Stop key in four scopes, with popups and blocked
ordinary transport, on Pi/PyCab/Deck. Exactly one global packet is sent per tap.
Existing route feedback passes. Standalone commands and cleanup are verified
with transport barriers. All four changed test files have clean PyCharm
inspections, including weak warnings; repository Ruff/whitespace checks pass.
G02 is closed in the risk register; continue G03–G08. G09 has its verified
background status/catalog work and awaits physical sync confirmation.

The user approved the Deck's fixed white thumbnail cards and current Aux size.
Preserve their dimensions, padding, title alignment, and font while doing the
remaining GUI-thread changes.


## GUI-thread revisions and remaining capture work, December 8

Work continues on the established `qt-ui-rearchitecture` task branch. The user
requested completing G02–G09 and pushing verified batches. G10/G11 require
separate discussion and have not been accepted or changed.

Completed and pushed since the preceding entry:

- `c198770ec`: G03 accessory delivery, delivery-aware relay confirmation,
  independent held-output cleanup, and retained failed cleanup ownership.
- `2dd19d2f4`: G05 layout/Launch Pad delivery, preserving FIFO order and protocol
  delays/repeats; closing never joins blocked delivery.
- `1a73137bd`: G04 background Info/record transactions. Captured drafts and
  targets, queued completion, same-draft retry after failures, and late-view
  fencing. Identity builders use detached data before authoritative readback.
- `aacc76dee`: G08 background source/JSON/icon discovery and image path/stat.
  Revision-aware asset/preparation caches; explicit image refresh invalidates
  caches without filesystem probes in live getters.
- `2d7e3e988`: G07 watcher/subscription retirement on independent workers,
  retained failed ownership, and owner-thread working-set callbacks with stale
  subscription tokens. Also separates image notifications from cab action-model
  configuration: an icon arrival must not replace a key during a press.

This layout-capture revision moves production power rows/readings and the Base
layout name to worker snapshots. Power actions preserve the tapped intent and
validate the captured target on their sender worker. A real layout test holds
an ACC state lock while navigating, using the other pane's All Stop, repainting,
and closing. Units cover a thousand coalesced invalidations and late close.
The full unit suite and six affected native layout scenarios pass. New/modified
tests have clean PyCharm inspections, including weak warnings; repository Ruff
and whitespace checks pass.

G06/G07 remain open for accessory operating-view capture, readonly Info/draft
refreshes, selected-engine/Train Link/cab live reads and target setup, and
bounding GUI-side model application under sustained feedback. Continue those
paths; do not mark the grouped risks closed merely because power or transport
is isolated. The risk register contains the detailed dispositions. G09 retains
its controlled blocking proof and still awaits physical sync evaluation.
Preserve the approved Deck thumbnail cards, Aux sizes, and existing layouts.


## Background Info and draft reads, December 9

Production State Info now uses worker-captured detached component data and
engine drafts. Opening, periodic refresh, keypad address availability, clear
validation, and deletion validation avoid live state lookup on Qt. Read results
carry the view generation and edit revision, preserving newer drafts. Clear
validates its captured record identity in the worker and suppresses duplicate
completion/deletion notifications. Close and shutdown do not join readers.

Blocked-state checks exercise Info opening, draft discovery, Close, opposite
pane navigation, repainting, and exit before releasing the state. Existing
native Info geometry, tab/gesture navigation, discard prompts, and record
transactions remain covered. Native event pumping also processes deferred Qt
deletions while yielding to snapshot workers.

G06/G07 remain open for accessory operating-view capture, selected-engine,
Train Link and cab live reads/target setup, other draft/property paths, and
bounding GUI model application under sustained feedback. Continue those paths;
G10/G11 remain deferred for discussion. Preserve approved GUI dimensions.


## Accessory operating snapshots, December 9

Operating views now read detached ACC/IRDA and LCS capability data captured by
a separate worker. Getters and motor/relay/gating actions use cached data;
mutable AMC2 motor/lamp records are copied under their component Condition.
Shared reader calculations keep direct standalone callers' behavior consistent.
Older captures cannot replace newer feedback. Relative and AMC2 motor/lamp
feedback refresh operating values without catalog work or roster notification.
Optimistic motor values and expiry also use operating-only notifications.

Tests hold the actual AMC2 Condition while using motor/relay actions and Sync,
reading descriptors, closing, navigating the other native Deck pane, repainting,
and exiting. A thousand feedback notifications coalesce. Existing layout and
accessory roster/navigation scenarios remain covered. G06/G07 still include
selected-engine, Train Link, cab capture/setup, remaining property/draft paths,
and sustained model-application costs; G10/G11 remain deferred for discussion.


## Train Link membership snapshots, December 9

Live Train Link refresh captures consist and car records in workers. Target
identity fences late results; changing scope/train clears the former cars
immediately. Reentrant missing-train navigation cannot restore old rows.
Already validated DELETE broadcasts remove a car tile and its selected target
immediately using only the deletion identity, then schedule a refresh.

Real train/car Condition barriers cover refresh, a thousand invalidations,
navigation, close, and late-result rejection. Car rename/delete and reentrant
navigation are covered. The full existing native Train Link scenario retains
its exact command routing/counts, car/train control separation, held-key
cancellation, geometry, overflow, Info navigation, and deletion assertions;
it now waits explicitly for asynchronous membership results.

The full suite passes 11,408 unit tests, with 35 skipped, 106 native scenarios
deselected and the same two existing fixture-order warnings. Remaining G06/G07
work includes cab/selected-working-set capture, cab/car target setup, other
property/draft paths, and sustained application costs. G10/G11 remain deferred.


## Switch and Route editor snapshots, December 9

Production Ops snapshots now include detached Switch/Route editor records,
related graphs/names, LCS ownership and board details, and clear eligibility.
GUI getters and draft graph operations use captured data. Related metadata
updates bindings without replacing drafts. Writes still validate current route
graphs and LCS ownership in workers; clear captures the original live identity
and checks replacements there. Completion does not look up live state on Qt.
Busy transitions notify independently of roster changes, restoring Clear retry
after failed cleanup even when the record is unchanged.

Real state-Condition barriers cover editor getters, draft operations, a thousand
invalidations, Close and late results. Ownership changes, detached alignment,
related names, preserved drafts and background clear validation are covered.
Existing native operations/route feedback/editing and all four cleanup outcomes
remain required. Next G06/G07 work: selected-engine/cab capture and target setup,
LCS configurator state maps, and bounded GUI application under sustained load.
G10/G11 remain deferred for discussion.


## LCS configurator state snapshots, December 9

Production module, assignment/overlap, reported-option and train-name queries
now use a worker-captured address map. Component data is copied under Conditions;
PDI configuration records are detached before existing registry discovery.
A selected reported module reconciles one completed read, while touched fields
and Configure preserve the displayed draft. Packet fingerprints include option
values. The shared state bridge now includes ACC/IRDA for live configuration
refreshes. Initial capture stays in pre-event-loop startup, still tracked G11.

Readback subscription retirement no longer delays production close, failed
ownership remains available for retry, and late replies are ignored. Ordinary
resource cleanup failures do not stop remaining teardown; explicit close retries
the retained resources. Real state-lock and blocked-unsubscribe units cover
queries, edits, Configure, a thousand invalidations and close. Packet ownership
and newer drafts are covered. Existing native touch scrolling, other-pane
commands, blocked configuration transport, close and Info navigation remain.
Native touch tests now wait for stable geometry after resize and deliver a
real touch frame while yielding to snapshot workers; all action assertions stay.

Remaining G06/G07 work: selected-engine/working-set projection, cab live
properties and target/car setup, and sustained GUI application costs. G10/G11
remain open for discussion; none is accepted implicitly.

## Active-engine working-set snapshots, December 9

Production active-engine/train tiles now use detached worker captures, including
operating signatures, physical Bluetooth aliases, train membership and Sensor
Track sightings. Membership indexes are prepared outside Qt. Selection,
dismissal, pruning and property reads use only captured values. New command
activity is retained until discovery is captured. Target changes request a fresh
capture; unchanged results do not notify or reset the active list, and changed
results reconcile with a single notification. Close discards pending reads.

Real state-lock tests cover a thousand invalidations, properties, selection,
dismissal, deletion, alias deduplication and close. A native Deck test holds the
reader at a real state Condition while opposite-pane input, repainting and exit
work. The complete native Train Link scenario preserves routing, gestures,
geometry and scrolling, with an explicit wait for asynchronous membership.
The full unit suite passes 11,428 tests (35 skipped, 107 native deselected).
Cab properties/target setup and sustained-load application costs remain open
under G06/G07; G10/G11 remain deferred for discussion.

## Cab presentation and command preparation, December 9

Production cabs now share worker-captured scalar records with their Train Link
car controls. Target selection, remembered scopes, labels, profiles, artwork
identity, ramp/claim status and QML properties use the captured records. Opening
car controls does not construct a live adapter or wait on a component Condition.
Newly discovered targets wait for capture; newer navigation cancels that intent.
Initial cache construction remains separately tracked under G11.

Every cab mutation captures its target identity and method arguments. Delivery
workers validate that identity and prepare the live adapter/request/sequence.
Speed-limit writes retain FIFO order. Deck ramp destinations remain replaceable
per target and independent of ordinary transport; failed preparation discards
only that intent and leaves the worker usable. All Stop retains its separate
emergency queue. Retirement callbacks weakly reference the Qt owner, preventing
cleanup workers from owning its final release. Close continues remaining cleanup
after ordinary failures and does not join reads or delivery.

Real Condition barriers cover all cab properties, target changes, car setup and
close. Tests cover blocked command preparation/FIFO target capture, replaced
records, new discovery, failed throttle preparation and Qt owner lifetime.
Native tests cover held capture, opposite-pane input, painting/exit, Reset
release, Train Link routing/gestures/scrolling, and relative throttles. The full
suite passes 11,436 unit tests (35 skipped, 108 native deselected). G06/G07 still
need sustained-load publication/application checks and a final live-read audit;
G10/G11 remain deferred for discussion.


## Remaining G02–G09 implementation completed, December 9

The production Qt paths now isolate live state capture, target/car setup,
command preparation/delivery and retirement from the GUI thread. G06/G07 are
closed in the risk register with controlled verification. G02–G05 and G08 keep
their earlier verified dispositions; G09's software proof stands, with physical
sync confirmation still a manual follow-up. G10/G11 remain for discussion.

The final load checks found and fixed continuous-snapshot starvation, full-roster
recapture on each speed update, quadratic address-availability discovery, and
unchanged accessory roster notifications. Normal feedback now captures changed
addresses and dependent train heads, publishes progress, and keeps roster/control
models stable. New discoveries retain selection intent without stealing newer
navigation. Captured ownership expires and notifies the UI without another
packet. Launch Pad model queries also use worker capture. Approved layouts,
Aux sizes, artwork cards and shared button gestures are unchanged.

Verification: 11,445 full unit tests pass, with 35 skipped and 109 native
scenarios deselected. The complete native selection was exercised; three late
failures were resolved and the affected accessory/popup/relative-throttle/load
checks pass on rerun. Exact Reset/RESET_ONLY count/timing, emergency priority,
Core ownership guards, input gestures, geometry and scrolling checks remain.
The 1,024-record cab application measured at most 0.62 ms on this Mac. A native
Deck test with 256 engines and 98 accessories advanced through 25 speed values
under continuous updates with a 57 ms maximum event gap after first-scene warmup,
while real input, painting and Close worked. Physical Deck/Pi timing still needs
operator confirmation. All modified test files have PyCharm inspection coverage;
whole-repository Ruff checks remain mandatory before commit.

The PDI CLI test now freezes its per-case timestamp to avoid a one-second
boundary race in exact packet comparison; production PDI code is unchanged.
Next discussion items remain G10 (unused synchronous interface enumeration) and
G11 (initial construction/first-scene probes). Do not infer acceptance from the
completion of the live GUI work.


## G10 and G11 accepted, December 9

David explicitly accepted G11's startup delays and directed that they not be
fixed. Leave initial construction/first-scene probes alone. This acceptance is
limited to startup; repeating blocking work during normal interaction is not
accepted. G11 no longer needs implementation or further acceptance discussion.

David also accepted G10's current dormant exposure and directed that
`AdminController.addresses` remain as it is. No built-in GUI caller was found;
Manage PyTrain's Network card uses `admin.network.reading`, sampled in a worker.
The getter now has a comment warning that a direct call or QML binding on Qt's
GUI thread can delay input and painting while OS interface enumeration runs.
Its runtime behavior is unchanged. Revisit before introducing a GUI-thread
caller. Leave both runtime paths unchanged.

## Configurable navigation and controls-guide proposal, December 9

The shared Deck profile now has a `ui` section for formerly fixed navigation
assignments. Both input frontends resolve Select, Back/Cancel/Close, D-pad UI
movement, roster jump and Admin modifiers, route-picker actions, and analog list
scrolling from it. Missing sections preserve old behavior; the bundled JSON also
lists all existing operating `contexts`. See `BUTTON_INPUT.md` for selectors,
role replacement, inheritance, validation, and examples.

Navigation runs before operating command repeats. Held accessory outputs retain
release ownership when a roster opens. UI-only buttons work without an engine
binding, and a startup/shutdown button assigned to UI navigation acts on press.
Emergency HALT remains global and bypasses modal overrides.

Qt's current text help now derives UI and operating-context rows from the loaded
profile. It captures the focused pane's context on each opening and puts that
section first. Two- and three-column full-width guides are mockups under review;
keep both existing All Stop headers visible and live in the eventual guide.
Haptics remains deferred while this documentation/binding work is completed.

Verification: all 11,470 unit tests passed. The complete 110-scenario native Qt
selection was exercised; 108 passed initially. The two failures were an old
help-text punctuation expectation and fixed-delay assumptions in the two-pane
layout feedback test. The updated accessory navigation, custom-profile help,
and all three layout variants then passed together. State, delegate identity,
filtering, and viewport assertions remain in place; the layout test now awaits
the authoritative background snapshot. Fresh PyCharm inspections of all four
new/modified test files were clean, including warnings and weak warnings.
Physical Deck validation of customized JSON remains a manual follow-up.


## Two-column Deck controls guide implemented, December 9

The approved two-column Controls & Bindings guide replaces the text-only popup.
Six native tabs use consistent capitalization and slash separators: Engines /
Trains, Rosters, Switches / Routes, Accessories, Dialogs / Admin, and Focus /
Help. Narrow windows can scroll the tab strip horizontally; its scrollbar and
reserved height appear only on overflow. Two equal columns have a subtle divider.
The vertical scrollbar is accompanied by only one More Below or More Above hint;
mid-scroll it follows the last direction of travel.

Each opening captures the focused pane's context, selects the matching tab, and
places that context first. Displayed controls, targets, navigation selectors,
and hold/repeat timing come from the resolved JSON profile. The configured help
Close key appears in the footer. Open the guide with the configured help chord
(L3 + R3 by default) or Controls & Bindings in Manage PyTrain. Closing it retains
the underlying page/editor and pane focus. Help spans both panes below their
existing All Stop headers; both original emergency keys remain live. Reading a
global overlay no longer changes focus to its originating pane. Model construction
uses only the cached profile, with no live-state, hardware, or filesystem reads.

Verification includes customized bindings, correct context selection, complete
control inventory, touch scrolling, directional hints, equal columns/divider,
window resize/tab overflow, Admin's touch entry, preserved focus, and pointer
activation of both original All Stop keys. The affected native guide, popup,
Admin-scroll and panel-navigation scenarios pass. The full unit suite passes
11,480 tests (35 skipped, 110 native deselected, two existing fixture warnings).
Physical Deck readability and customized-profile acceptance remain manual checks.
The Pi accessory-roster comparison is a separate visualization only; Pi production
roster layout remains unchanged. Haptics remains deferred until this guide lands.


## Compact Pi accessory roster and equal Route actions, December 9

David approved the Deck-style Pi accessory-roster comparison. Pi mode and its
explicit Mac preview now reuse the Deck's compact row presentation, while keeping
the Pi header, search, sort, and type-tab layout. Normal Mac/PyCab row heights and overall layout
remain unchanged. Deck input highlighting stays Deck-specific.

Operating accessories use uniform white artwork cards at badge height and 1.6
badge widths. Small rows put operating status below the title instead of LCS
assignments. BPC2/ASC2 actions sit inline beside the identity, with power actions
at least 70 by 48 pixels. Edit also has a 70-pixel minimum width, matching
the compact power keys. The ordinary Mac Edit key has a larger preferred width
(124 instead of 102 pixels), keeping its existing row height. The existing category badge
accents and on/off/unknown state colors are preserved, as are momentary holds,
release activation, row-body holds/double taps, and scroll cancellation. Plain
TMCC rows use the compact size progression; Sensor Track rows show their
configured option and live activity. Stacked ID/road badges and full 32-character
titles remain, with marquee scrolling when a title does not fit.

Route roster Edit now uses the same preferred width as Align on Pi, Deck, and
Mac at every row size. Switch roster Edit retains its existing width.


## Deck Help navigation and Switch roster D-pad, December 9

Help now scrolls with either joystick's vertical axis and changes tabs with
horizontal deflections, rearming when centered. D-pad Left/Right also changes
tabs. All assignments remain in the shared JSON profile: help roles `scroll`,
`tabs`, `tab_previous`, and `tab_next`. These inputs are consumed by Help and do
not reach operating commands. Input reset/disconnect and closing stop held
scrolling. The direction-aware More Above/Below hint now includes an arrow.

The Help TabBar now reserves its actual 58-pixel tab content height. Its previous
24-pixel implicit content height placed each tab at y=-17, clipping the tops
and making the space below look excessive. The help body now starts two pixels
below the tabs (plus the scrollbar strip only when tabs overflow).

Each opening captures both the focused pane's context and scope. Roster openings
choose Engines/Trains, Accessories, or Switches/Routes as appropriate and show
roster navigation there. Selection is applied after tab-model replacement, so a
new opening does not get reset to the first tab. Both panes have native coverage.

Switch rosters use `ui.switch_catalog`, inheriting generic roster navigation.
D-pad Left operates the highlighted turnout Out; Right operates it Thru, and
neither leaves the roster. Those two scoped roles can be customized independently
of generic Select. The generated Help rows reflect them.


Verification for this roster/Help revision: 11,487 full unit tests pass, with
35 skipped and 111 native scenarios deselected. Affected native scenarios pass
for compact Pi/Deck rows and enlarged Mac Edit, all-platform badges/Route widths
and marquee travel, touch gestures/colors, Help axes/tabs/scope selection,
Switch Out/Thru, emergency popup access, Admin scroll, panel navigation, Route
feedback, and roster filtering. All five modified test files have clean PyCharm
reports including warnings and weak warnings. Whole-repository Ruff lint and
formatting checks pass. Native Pi rendering was visually inspected at 720×1280;
physical-device acceptance remains an operator check.


## Deck Route Builder name-field width, December 9

The Deck Route Builder now limits TMCC ID and Route Number columns to their
label widths and gives the remaining width to Route Name. Deck-only column
and Aa-button gaps are smaller, and the name field uses four-pixel side padding.
The existing 20-pixel compact font and field heights are unchanged. At the
639×800 Deck preview size, Route Name is 292 pixels wide with 284 usable text
pixels, fitting the measured 32-character sample "North Main to Passenger
Terminal". Wider glyph combinations retain normal text-field scrolling.

Pi and ordinary Mac layouts retain their existing widths and padding, including
when switching back from a Deck preview. The existing Base 3 save path and the
editor still limit stored route names to 31 characters; this layout change does
not expand the protocol field or silently accept an extra character.

Verification: native measurement/visual inspection of the real builder on Pi,
Mac, and Deck previews, including restoration after a Deck preview, plus the
Deck panel-navigation scenario. All 11,487 unit tests pass (35 skipped, 111 native
deselected, two existing fixture warnings). No test-source files were changed.


## TMCC roster Edit, control spacing, and active-stick Help, December 9

All platforms now show the pencil Edit key inline in ordinary TMCC accessory
rows. It selects that accessory and opens its embedded Info tab. Save stays on
Info; explicit navigation leaves it. Ordinary row taps retain Controls. The
pencil is excluded from row-body activation and haptics, so one tap has one
owner. Category/state colors, row-size preferences, and row heights are retained.

Accessory roster control gaps increase to 10 pixels in the compact Pi/Deck rows
and 12 in ordinary Mac rows. Compact controls are 56 pixels tall; ordinary
Small/Medium/Large controls use 60/75/90 pixels. TMCC's inline Edit uses the same
height policy. Existing On/Off, momentary Hold, double-tap/hold row gestures, and
scroll cancellation remain.

The new embedded Save check exposed a display race: actionFinished could reload
the old cached identity before the worker's refreshed model arrived. Embedded
Info now retains the values captured when Save was requested, normalizes the
accepted baseline, and preserves any newer draft. Standalone Info keeps its
existing close-on-save behavior. Saving and refresh remain asynchronous.

Configured physical focus-left/focus-right actions now open context Help when
their pane is already active. L3/R3 retain their first-press focus behavior and
open Help on a subsequent press of the active pane's stick. An open guide stays
open. Passive touch focus remains idempotent, and the help chord is unchanged.
The guide explains this behavior using the loaded profile's controls.


Verification: all 11,487 unit tests pass (35 skipped, 112 native scenarios
excluded, two existing fixture warnings). Seven affected native checks pass:
TMCC roster Edit/Save retention on Pi/Mac/Deck, both compact roster variants,
shared badges/marquee geometry, the full Deck Help/navigation scenario, and both
Info editing/permission scenarios. Touch checks exclude nested Edit activation,
retain hold/double-tap/scroll cancellation and state colors, and verify taller
controls remain inside unchanged row bounds. All three new/modified test files
have clean PyCharm reports including warnings and weak warnings. Physical-device
acceptance remains an operator check.


## Large Route roster rows, December 9

The approved Large Route row layout applies to Pi, Mac/PyCab, and Deck. Large
Route rows are 156 pixels tall, with a 36-pixel title to the right of the
unchanged stacked ID badge. The badge remains six pixels from the left edge;
Aligned/Unset is centered outside and below it with a five-pixel gap. The title
uses the width beside the badge and retains marquee scrolling. Equal 108×64
Align/Edit keys sit below the title, flush right, with a 12-pixel gap.

Only Large Route rows gain height. Other scopes and Small/Medium Route rows
retain their existing heights. Existing state colors, pending-route animation,
row-body double-tap actions, nested control ownership, and asynchronous command
delivery remain in place. Shared row-size preferences still offer Medium for
other roster presentations pending their separate design review.

Verification: all 11,487 unit tests pass (35 skipped, 112 native deselected).
The affected native badge/layout/marquee, blocked Route delivery/feedback, and
roster filtering/gesture scenarios pass. Geometry checks cover all three
platform previews, status centering below the badge, full title width, equal
64-pixel action heights, and unchanged row heights in other scopes. All three
modified test files have clean PyCharm inspections, including warnings and weak
warnings. Whole-repository Ruff checks pass. Physical-device readability remains
an operator check.


## Configurable Route Builder controls, December 9

After the Large Route-row push, the Qt Deck Route Builder gains the requested
profile-driven controls: D-pad Left/Right or its pane's horizontal stick selects
an element; either L1 or R1 plus stick movement reorders it. D-pad remains
selection-only with a shoulder held. Y sets Out, A sets Thru, B flips only an
already-Out switch's left/right drawing, and X uses the existing Cancel/discard
flow. Nested routes are unaffected by switch-state actions. Each stick movement
acts once until centered, clamps at the list ends, and keeps selection visible.

All assignments live in `ui.route_builder` of the shared profile JSON, including
an inherited configurable Close key. They are described in BUTTON_INPUT.md.
Help captures the editor context and opens Switches / Routes with Route Builder
first, using the resolved custom bindings. The editor consumes operating input
and retains button-release ownership if it closes; child pickers/keypads and Help
keep their own controls. The opposite pane and global halt remain operational.

Verification: all 11,490 unit tests pass (35 skipped, 114 native deselected,
two existing fixture warnings). The affected 540-test selection also passes,
including default/custom native editor scenarios and emergency-chord/startup
suppression coverage. Existing native Help, panel-navigation, and All Stop popup
checks pass. Both editor panes are exercised with real QML drafts, scrolling
selection, Out/Thru/direction changes, both shoulder modifiers, custom controls,
Help context, Cancel protection, and no command delivery. The new test file has
clean PyCharm inspections including warnings and weak warnings. Whole-repository
Ruff checks pass. Physical Deck acceptance remains an operator check.


## Larger Large-Route badge text and action gap, December 9

On Pi, Mac/PyCab, and Deck, Large Route rows enlarge the TMCC ID from 22 to 33
pixels (+50%), the RTE label from 12 to 15 (+25%), and the road number from 13 to
16 (25% scaling rounded to whole pixels). Their shared badge grows vertically
from 64 to 84 pixels and retains its 68-pixel width. Aligned/Unset stays centered
below it. The row remains 156 pixels tall and keeps the full title area beside
the badge, state colors, marquee scrolling, and action sizes.

The Large Route Align/Edit gap doubles from 12 to 24 pixels on all platforms.
Other row sizes and scopes retain their existing badge typography and gaps.

Verification: all 11,490 unit tests pass (35 skipped, 114 native deselected).
The native all-platform badge/layout/marquee scenario verifies the larger fonts,
84-pixel badges, 24-pixel action gap, unchanged row heights, centered status,
four-digit road numbers, and unchanged typography in other modes/scopes. The
modified test file has clean PyCharm inspections, including warnings and weak
warnings. Repository-wide Ruff checks pass.


## Large Switch rows, wrapped operating titles, and Small/Large choices, December 9

Pi, Mac/PyCab, and Deck now share the approved Large Switch layout: 156-pixel
rows, enlarged stacked badges with Thru/Out centered below, and right-aligned
Thru/Out/Edit keys below the title. Both Thru/Out and Out/Edit have 24-pixel gaps.
Keys remain 64 pixels tall; narrow Switch panes use 92-pixel Thru/Out keys and
ordinary pane widths use 108. Switch Edit retains its square shape. State colors and existing gestures remain.

Large Switch and Route titles now wrap instead of scrolling. They use the full
first-line width and flow to the left of the action keys wherever their lines
meet that area. Ordinary names retain the 36-pixel type. Unusually wide names
fit down within the fixed row only when necessary to display every character;
the local fit is bounded, runs only for visible titles, and performs no state,
transport, or filesystem work. Small and other roster presentations retain
marquee scrolling. Long-name tests cover full 32-character titles, wrapping
beside the actual button bounds, complete text, and stationary display.

Row Height now offers only Small and Large in every roster and My LCS Modules,
including command-line and public Qt launch interfaces. Small remains the
default. Saved Medium choices migrate to Small; new Medium requests are rejected
before constructing Qt. Other roster geometry and operating controls remain.

Verification: all 11,491 unit tests pass (35 skipped, 114 native deselected,
two existing fixture warnings). The 17 affected native scenarios pass across
badge/wrapping geometry, stationary full names, equal Switch gaps, existing
Small-row gestures, blocked Route delivery, accessory and LCS size choices,
Deck panel navigation, and default/custom Route Builder input. All eight
modified test files have clean PyCharm inspections including warnings and weak
warnings. Whole-repository Ruff checks pass. Physical-device readability and
touch acceptance remain operator checks.

## Large Accessory roster rows and larger Edit icons, December 9

The approved Large Accessory presentation now applies to Pi, Mac/PyCab, and
Steam Deck: 156-pixel rows, 68×84 stacked badges with 33/15/16-pixel ID/category/
road-number text, and 36-pixel road names. Names wrap around the right-aligned
controls; ASC2 retains its full-size marquee because its four action keys need
the lower row. Small remains the default and retains its existing density.

BPC2/ASC2 module and port details use 13-pixel text immediately beneath the road
name, following its last wrapped line. On/Off stays centered beneath the badge.
Operating accessory artwork uses the uniform white 109×84 card beside the badge,
with operating status under the title. Sensor rows show the configured option.
AMC2 configuration details stay on Info, including in Small rows. Direct Large
rows have a pencil opening the accessory's embedded Info tab; BPC2/ASC2 retain
their existing record editor. Category accents, power-state colors, and pointer
command semantics are preserved.

Large control keys are 64 pixels tall with 24-pixel gaps. Relay action widths
adapt between 70 and 92 pixels in narrower panes; pencil keys stay 64 pixels
square. Large Switch, Route, and Accessory pencils now use 36-pixel icons instead
of 24, with unchanged button dimensions. Small icons remain unchanged.

The Large layout uses the existing AccessoryActionButton/FunctionButton path,
shared row-body gestures, and asynchronous controller delivery. The shared
RosterWrappedTitle supports small detail text after its final name line and
performs only bounded local text layout on the GUI thread. No roster action
introduces transport or live-state reads into QML layout.

Verification: all 11,496 working-tree unit tests pass (35 skipped, 114 native
scenarios deselected; two existing fixture warnings). Eight affected native
scenarios pass, including all-type Small/Large geometry and gestures, all six
Pi/Mac/Deck Info edit/save paths, badge/detail wrapping and stationary titles,
Options/filtering, blocked Route delivery, and accessory Back/Options navigation.
The Info scenario now destroys its QML scene before its GUI application, fixing
a test-process shutdown abort after the successful behavior checks. Modified
test files have clean PyCharm inspections including warnings and weak warnings.
Physical-device readability remains an operator check.

## Deck keypad footer clipping, December 9

Documentation capture exposed Close/Set extending below the scoped Engine TMCC
keypad. Key heights used the unscoped pane height even though PanePopupScope
reserves the live All Stop header and popup margins. Deck key sizing now uses
that scope's available height, including any wrapped error message. The keypad
also explicitly follows its implicit height so closing a scope restores a live
binding when switching between Deck and ordinary preview profiles.

The footer retains its existing size, equal widths, and spacing. Original All
Stop keys remain visible and operational; Pi/Mac sizing policy is unchanged.
Real-font two-pane capture verifies all footer content with 16 pixels of bottom
padding. A regression reproduced the original overflow and checks both first
Deck pane openings, an error message, and subsequent Pi/Mac/Deck profile changes.

Verification: all 11,496 unit tests pass; both native keypad/power scenarios pass
across the three preview profiles and both physical Deck panes. Existing power
commands, short/held gestures, selection restoration, and footer widths remain
covered. Ruff and PyCharm inspections of the modified test file are clean,
including warnings and weak warnings. The regenerated Deck screenshot was
visually checked with the real font and resource configuration.

## Documentation refresh and independent consolidation review, December 9

README.md now covers both Pi and Steam Deck and links 138 regenerated images,
including 15 full two-pane Deck captures. They use the current QML, isolated
settings, sample records, and mocked train delivery. Software capture does not
replace physical touch/controller/haptic acceptance.

QT_CONSOLIDATION_REVIEW.md records four unresolved behavior findings and four
preventive consolidation opportunities. Its highest priorities are invalidating
queued motion across HALT and completing the shared keyboard ASC2 Hold release
lifecycle. Record-replacement fencing and action-key haptic coverage also need
follow-up. These are reviewed findings, not fixes in the documentation commit;
accepted G10/G11 decisions remain unchanged.

## ASC2 Hold feedback and consistent roster editing keys, December 9

Small and Large relay rows now refresh their power colors and On/Off selection
from cached presentation data while a pointer remains down. The held delegate
is retained. Hold previews On at activation and Off immediately at release;
a bounded 1.5-second release preview smooths delayed/coalesced feedback without
pretending to acknowledge hardware. Ordinary accepted power actions clear that
pending preview, and old owners/timers cannot overwrite a newer hold.

Deck BPC2/ASC2 roster bindings are A/Right=On, X/Left=Off, B=Hold on supported
ASC2 ports, and Y=Edit. Switches use A/Right=Thru, X/Left=Out, Y=Edit. Routes
retain A/Right=Align and add Y=Edit. These use profile UI roles in the shared
JSON and fallback defaults; in-app Help resolves those same selectors, including
custom overrides. Route Builder retains its draft-editing Y=Out behavior.

Momentary input now captures its receiving pane as well as its address. Changing
focus, scope, or the roster highlight cannot redirect release, and disconnect
releases the original output once. Multiple physical holders share activation
and the final release. Existing operating-panel holds, Back/Options behavior,
and asynchronous controller delivery remain in the existing paths.

Verification covers default/custom keys and Help, both Deck panes and existing
editor entry points, Small/Large Pi/Deck/Mac touch feedback, delayed/coalesced
updates, replacement owners and timeout, plus Back/Options and release-stop
regressions. The modified controller tests also receive explicit nullable-fixture
checks and comment/type cleanup required by PyCharm inspection. Hardware feedback
timing and physical touch feel remain operator acceptance checks.

Final checks: 11,507 unit tests pass (35 skipped, 114 native scenarios deselected;
two existing fixture warnings). All five affected native scenarios pass. The five
modified test files have zero PyCharm findings, including warnings and weak
warnings. Whole-repository Ruff lint and formatting checks pass.

## Priority: retain accessory controller selection during feedback, December 9

Accessory array-model refreshes now preserve the controller-selected entry by
its stable key as well as retaining the visible anchor and scroll offset.
Repeated hardware On/Off/Hold commands therefore continue targeting the same
entry. Reordering retains that identity; removing the entry clears selection
instead of silently selecting a neighbor. Initial population keeps the existing
first-entry default. Returning to an operated entry also restores its highlight.

The physical ASC2 Hold preview now depresses the corresponding on-screen Hold
key in Small and Large rows, rising immediately on release. This uses a shared
visual-only FunctionButton input; it neither activates the button nor adds
transport or haptic requests. Engine/Train and Switch/Route rosters already
update their existing ListModels in place rather than replacing their models.

The new isolated native regression reproduced the original reset to port 0,
then passed across all six Pi/Deck/Mac and Small/Large combinations. It verifies
unchanged viewport position, stable subsequent addresses, explicit navigation,
scrolling, reordering/removal, restored highlights, and physical Hold appearance.
The exact priority QML was tested against the pushed baseline independently of
the paused consolidation work. The full working-tree unit suite, repository
Ruff checks, and PyCharm inspection of the new test are also required before
this priority revision is committed.


## Consolidation batch: R1/R2/R4/R5, December 9

All Stop now invalidates pending ordinary delivery across cab, accessory and LCS
senders, including pending sound/light requests. Emergency delivery remains
independent. Active input repeats are canceled, observed held physical controls
must rearm through release/neutral, and canceled late ramp startup is retired
without GUI-thread transport waits. Keyboard Hold now completes the same shared
press/release/cancel lifecycle, with native-dialog key and hit-area policies
preserved through explicit FunctionButton configuration.

Seven native action skins now use DialogActionButton over FunctionButton. The
button agent verified identical geometry and 30 baseline/current renders across
Pi/Deck/PyCab, plus action/haptic counts, disabled controls, scrolling,
outside/re-entry behavior, keyboard silence and hold-to-clear. Existing editor
and keypad integrations pass. The new public WorkspaceInput boundary removes
private child-index/expression/JSON access from production Deck routing and
captures state once per operation while refreshing after navigation. The
compatibility evaluate method is diagnostic-only; WORKSPACE_INPUT.md describes
the device-neutral contract for future handheld adapters.

The full working-tree unit suite and repository Ruff checks pass. Modified/new
safety tests and both agents' dedicated new tests have clean PyCharm inspections,
including warnings and weak warnings. Native keyboard/scroll/emergency, dialog
skins, editors, keypads, public API, workspace/navigation, and default/custom Route
Builder scenarios pass. Physical haptic prominence remains an operator check.

## Follow-up: physical accessory Edit and Hold appearance, December 9

Ordinary accessory rosters now have a configurable Y/Edit binding inherited
from the same roster navigation defaults. It opens the highlighted TMCC
accessory's existing Info editor and leaves that panel open. Help uses the
resolved default or user-provided selector. Relay, Switch, and Route editing
bindings retain their specialized contexts.

Physical B Hold now sets both the selected and depressed face of the visible
Hold key. The previous visual-only press changed its flat face too subtly while
leaving selection tied to pointer ownership. A real-router regression reproduced
that failure, then verified Small/Large rows in both panes, fixed viewport/target,
and release in the original pane after focus changes. Its PyCharm inspection is
clean, including warnings and weak warnings.

## Consolidation completion: R3/R6/R7/R8, December 9

Open Info, Switch, and Route editors now preserve their drafts across external
record changes, replacement, or deletion. Only changed editable fields turn red.
Reload/Reopen captures current values explicitly; Keep Editing retains the draft.
Save and editor Clear reject stale baselines on their workers. Route definitions
compare the complete ordered address/flags list, and operating feedback does not
conflict. Cleared/zero road numbers accept the legitimate empty wire readback.
An independent review identified and verified the packet-preparation replacement,
absent-baseline deletion, zero-number, and editor-Clear edge cases.

SliderInteraction now underpins all four slider skins while preserving their
input adapters, appearance, target ownership, spring return, confirmation, repeat
policies, and worker delivery. Characterization preceded extraction; all 30
before/after renders and three profile geometry records match. A raw-input check
also fixes premature shared-button release before QML's pressed binding catches
up, restoring held-arrow repeats. The All Stop key retains its own held feedback
while its emergency notification cancels other gestures; it still releases via
the shared handler. Native checks retain the emergency visual/release assertions
and now assert the authorized whole-queue cancellation plus a deliberate new
command afterward.

The engine/train catalog has one application-owned capture, subscription, and
cleanup instead of two; pane filters and selections remain independent. Affected
native fixtures use named setup/run sections rather than slicing another test's
source. Capture counts are halved in the measured two-pane case; the fixture
migration shows no material runtime improvement. CATALOG_AND_NATIVE_FIXTURES.md
records the scope and measurement limits.

Final verification includes the full unit suite, complete native Qt suite,
whole-repository Ruff lint/format checks, and clean PyCharm inspections of every
new/modified test file, including warnings and weak warnings. Physical-device
acceptance remains the operator's check; tests send no train commands. G10/G11
remain consciously accepted as previously agreed.

Final native validation exposed a shutdown-order issue after filter assertions
completed: QML could outlive its context controllers and application. Cleanup now
disposes the QML engine after input shutdown and before the controllers and app.
Native tests enforce that order and verify ordinary disposal failures still allow
remaining cleanup. Switch filtering also rejects teardown QML/font errors.

Train-linked Info retains an open field draft across membership removal; a plain
Info view without a draft still returns to the train. Both paths are covered by
the real Train Link scenario.

Final results: 11,563 unit tests passed, 35 skipped (two existing fixture warnings).
The full native run exercised 137 cases; its five failures were corrected and
all five passed together in the final rerun. Two additional QML cleanup-failure
cases also pass, bringing the verified native matrix to 139 scenarios across
the full run and affected reruns. All modified/new test files have zero PyCharm
findings, including warnings and weak warnings; repository Ruff checks are clean.

## Fixed LCS module-type chooser, December 9

The Steam Deck's first LCS configuration page now uses a fixed layout rather
than a scrolling viewport. All five module types share the available pane
height, retaining at least 44-pixel touch targets, visible module warnings, and
the Cancel/My Modules/Next footer. The unused footer spacer no longer takes
height from these choices. Pi and Mac retain their existing choice heights.
My Modules and longer configuration/review pages still scroll as needed.

Native touch checks exercise all five module choices in both panes, including
the BPC2 warning, and verify that controller navigation cannot pan this fixed
page. Existing configuration scrolling and blocked-transport responsiveness
checks remain in place.

## Category focus, dialog actions, and owning LCS modules, December 9

Roster focus is shared by Engine/Train, Switch/Route, and Accessory views.
Changing category keeps a valid identity or highlights its first entry; empty
categories have no target. Physical operations resolve that identity against
the current eligible rows, including while a pointer gesture defers delegate
replacement. Feedback, reordering, and viewport retention remain unchanged.
Removing an entry during ordinary feedback clears selection instead of silently
arming a neighbor.

The profile now defines generic A/Save, X/Cancel-Close, and B/Back roles. Existing
specialized A assignments retain priority: Info choice confirmation, route-picker
Add, Route Builder Thru, and LCS Next/Configure. Topmost pane-scoped dialogs
register their actual Save and Cancel buttons, honoring enabled state and
keyboard Cancel restoration. LCS A activates the real right footer, including
Close on My Modules; B follows Back. Route-picker B cancels, while default Y
clears its highlight. Older explicit profile overrides retain precedence.
Route Builder B remains Flip pending the user's separate choice.

The LCS roster key resolves the highlighted tile through the captured address
map. Primary and non-primary ports open the same owning module at its base ID;
a context line identifies the entry port and whole-board configuration scope.
Operating accessories also check secondary addresses. Multiple owning modules
produce a scoped module list. Explicit device/module choices and My Modules
navigation cancel pending automatic lookup, so late snapshots cannot overwrite
the user's chosen configuration or baseline. Transport remains off the GUI thread.

Final unit validation: 11,570 passed, 35 skipped, 142 native cases deselected,
with the same two preexisting fixture warnings. The full native run passed 141
of 142 cases. Its one discovery failure asserted a panel transition immediately
after a click; the test now awaits that actual transition, retaining its state
assertions, and all four discovery modes pass. Final affected LCS/dialog/focus
checks also pass, yielding 142 verified native scenarios across the full run
and affected reruns. All six new/modified test files have zero PyCharm findings,
including warnings and weak warnings. Repository Ruff lint/format and whitespace
checks are clean.

The Pi/Deck manual and controller test plan have current software screenshots
and profile-specific help. SCREENSHOTS.md records capture isolation and limits.
REPOSITORY_MIGRATION_PLAN.md proposes the separate PyCab-Qt package, core
backports, and preserved Flatpak update flow. UPDATE_EVALUATION.md records the
read-only native updater findings; updater implementation was not changed.


## Relative controls, Info geometry, and panel follow-ups, December 9

Relative step keys now share one tap/hold implementation across CAB-1 engines,
TMCC accessory throttles, and operating-accessory analog controls, including the
Smoke Fluid Loader. Short same-direction taps within 750 ms increase the next
held rate; holding for 150 ms chooses that rate, clamped to magnitude five.
Inside-key finger drift preserves the hold; leaving the key cancels it. The
visible thumb follows the held rate. Release and cancellation stop repetition
and center the thumb without sending RELATIVE_SPEED 0 on any Qt platform.
Transport remains queued outside Qt's GUI thread.

A CAB-1 touch gesture owns its relative intent over idle joystick polls.
Taking over from a deflected joystick retires its pending lever and preview;
neutral/rearm tracking continues without replacing the finger's value. Tests
cover joystick-first takeover, trough presses, long holds, repeated taps, both
signs, both panes, and mouse/touch input.

Deck Engine and Train Info fields use the available panel width while keeping
fixed, vertically fitted content. Their tab strip and image share the Controls
page's top margin, eliminating the former ten-pixel shift. Other Info layouts
retain their approved geometry. The combined tab is now Speed/Vol on every Qt
platform; single-purpose Speed and Volume labels and equipment-specific tab names
retain their existing wording.

Deck fitting rosters explicitly hide their scrollbars and release the gutter.
Engine/Train, Switch/Route, and Accessories use the shared deferred gutter
binding, with full-app filter-transition coverage. AMC2 Back and Menu use the
same accessory navigation path as the other operating screens. LCS selection
highlights move and clip with their selected control during finger scrolling.

Accessory Info displays the same effective road number as its roster badge.
The address fallback remains presentation-only: raw conflict baselines,
missing-identity reads, blank/zero handling, and metadata writes retain their
stored-value semantics. LCS base-ID fields follow mode clamps while preserving
unfinished typed input; late module discovery populates untouched settings and
becomes the initial draft, without overwriting user edits.

Speed Limit, State Value, and Search Keyboard popups pin their headers and
footer actions outside flexible scrolling bodies when height is constrained.
Bell/Horn geometry was checked and already fits. Native checks retain normal
touch sizes and verify footer actions and the original Deck All Stop keys.
HAPTICS.md describes expanded onscreen feedback and bounded level gains.


Accessory-engine keypad captions now use Front, Rear, and Shutdown. Full coupler
names remain available to accessibility tools, and TMCC accessory label overrides
retain their existing wording. Shutdown explicitly disables ellipsis and uses the
available caption width. Repeat arrows and hold-stack decorators are smaller,
with their upper-right anchors retained. A narrow-key native render check verifies
complete captions and unchanged decorator placement.

The shared Pi/Deck onscreen keyboard now places Slash immediately left of Space
and Comma immediately right. Existing symbols remain available; narrow Deck
and Pi checks cover their placement, typing, and minimum touch targets.

Validation for this revision: 11,604 unit tests passed, 35 skipped. The full
native run exercised 160 scenarios; its three obsolete release-zero assertions
were corrected to verify silent release. Panel disposal warnings were fixed by
retaining actual command cleanup while avoiding calls into disposed child
helpers, and caching fixed footer metrics independently of child layout. All
affected cases passed their focused reruns. New caption coverage and a second
keyboard profile bring the verified native matrix to 162 scenarios across the
full run and affected reruns.

One live-load timing sample exceeded its 250 ms event-loop budget while other
validation processes were running. The unchanged focused test passed, and two
additional populated-Deck runs measured maximum gaps of 94.4 and 97.0 ms. The
timing assertion remains unchanged. All twenty new/modified test files have
zero PyCharm inspection findings, including warnings and weak warnings. Whole
repository Ruff lint, formatting, and whitespace checks pass. Physical haptic
strength and the distinction between levels still require Deck evaluation.


## December 10 panel, state-slider, and active-list polish

Add Accessory expanded geometry now uses independent text/font measurements, eliminating its self-measurement binding loop. Deck Crew/Tower/lighting panels use compact gaps, complete touch rows, a separate scrollbar gutter, and one directional overflow hint. B returns one panel level; X closes the dialog. Horn/Whistle use the alternate-action plus decorator. Pi key decorators are about two points larger, with their top-right anchors retained.

Deck name keyboards append at a visible end cursor. Tapping any roster tile or its controls selects that identity on every platform; the cyan outline survives returning to the roster, while state fills and category colors remain unchanged.

CabValueSlider supplies the dark trough and existing ThrottleGrip for Momentum, Brake, Effort, RPM, and Speed Limit. Values remain absolute drafts after release; distinct user steps request the existing click effect. Joystick Left/Right in the originating pane adjusts the draft and repeats while held. A invokes an available Set action and X cancels. Momentum still applies through its Low/Medium/High choices. `ui.state_slider.adjust` uses the same configurable profile as other bindings; Help reflects the resolved selectors. Closing, covering, or disabling a slider cancels its controller repeat. The complete Speed Limit keypad and fixed footer fit the reference Deck height.

Reported shutdown filters engines out of Active tiles using the background working-set snapshot. It leaves the cab target open. Engine scope lists engines only. Train scope lists the selected train's operating cars followed by other active trains, excluding itself; train tiles retain purple coding. Selecting Train 20/53 swaps the car list and the prior train tile on Pi, Mac, and Deck. Accepted Deck Active selections pulse before navigation can replace their delegates, and dismiss keys accept on release. Scrolling does not pulse or activate a tile.

Validation: 11,610 unit tests passed, 35 skipped, with the same two existing staticmethod-fixture warnings. The full native run exercised 166 scenarios; final affected reruns pass, including all eight initial failures. Added controller-slider and Active tile coverage brings the current native matrix to 169 scenarios across the full run and affected/new reruns. Every modified/new test file was inspected in PyCharm including warnings and weak warnings. Current Pi/Deck captures verify actual component layouts with hardware transport intercepted. Whole-repository Ruff and whitespace checks are required again immediately before commit. Physical haptic strength still depends on the Deck and the user's feedback setting.


## December 10 independent pane sessions and Base 3 momentum

Each Deck pane now remembers its visible scope and its last Engine and Train independently. The keys live under `cab/deck/left/` and `cab/deck/right/` in the existing Qt settings file, including each engine's Bluetooth identity for renumbering. The previous shared engine is a first-launch fallback only. Restore does not recreate removed records; a missing target opens the corresponding roster. Explicit launch targets still override saved choices, and Pi/Mac single-pane behavior is unchanged.

The adjustable Medium momentum preset comes from Base 3 `momentum_setting` at `0x17`, using David's converter. Qt no longer reads or writes its own `cab/medium_momentum/...` values; stale entries are ignored. Current momentum remains at `0x18`. In the Momentum editor, Low/High change current momentum alone, unchanged Medium copies the exact stored preset byte, and a changed Medium level uses one two-byte write for preset/current. Core `EngineData.set_momentum` and `EngineState.set_momentum` build the requests; existing workers deliver them with cancellation checks, followed by a Base readback. Other momentum command/input paths are unchanged. Discovery retains the raw `0x63` preset default instead of converting it twice.

The migration handoff and manual describe these settings and semantics. Include this update after `e2c144f94` when choosing the extraction source. Hidden persistence changes do not require new screen images.

Verification: 11,714 unit tests passed, 35 skipped; all 12 affected native Qt scenarios passed. The six modified/new test files had zero PyCharm findings, including warnings and weak warnings. Whole-repository Ruff and whitespace checks passed. Physical Deck confirmation of the saved startup choices and Base 3 momentum feedback remains a device check.
