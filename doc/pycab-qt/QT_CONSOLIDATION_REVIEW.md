# Qt consolidation and fragility review

Review date: December 9, 2026 (`2026-12-09`).

- Branch reviewed: `qt-ui-rearchitecture`.
- Committed baseline: `9b73c681fb87b6f831c97cc0a567edb07b45dba5`.
- Comparison branch: local `master`, `ab03787233ff3fc0822ee64b1bef9d3308b10767`.
- Merge base: `ab03787233ff3fc0822ee64b1bef9d3308b10767`.
- Scope: input handling, delivery, record transactions, snapshot ownership, Deck routing, popup boundaries, and native test organization. This is a focused review of the branch, not a line-by-line certification of every changed file.

The Large Accessory roster and renewed haptics investigation were in progress during this review. Their unfinished presentation and diagnostic changes were not treated as shipped defects. Source references below identify the reviewed baseline; line numbers can move in subsequent commits.

## Assessment

The branch already has useful shared foundations: `FunctionButton`, `QueuedCommandSender`, `SnapshotLoader`, `BackgroundTasks`, and the Qt state-change bridge. Retain those foundations and consolidate the remaining behavior around them. A broad architectural rewrite is not recommended.

Four behavior gaps were reproduced with hardware-free checks. Four additional items are preventive cleanup or optimization opportunities. **Follow-up implementation status is recorded below; the original evidence describes the reviewed baseline.**

| ID | Priority | Classification | Status |
| --- | --- | --- | --- |
| R1 | P1 | Motion queued before HALT can be delivered afterward | Resolved; application-wide queue invalidation and held-input cancellation |
| R2 | P1 | Keyboard ASC2 Hold does not finish on key release | Resolved; shared keyboard press/release/cancel lifecycle |
| R3 | P2 | Record edits can operate on a replacement record | Resolved; editable-field baselines, draft preservation, and worker delivery fences |
| R4 | P2 | Independent action-button skins omit haptic requests | Resolved; shared ordinary action skin with preserved native contracts |
| R5 | P2 | Deck routing relies on private QML contexts and repeated serialization | Resolved; public workspace API and per-operation snapshots |
| R6 | P3 | Slider interaction state is implemented several ways | Implemented; shared nonvisual lifecycle with characterized rendering/input policies |
| R7 | P3 | Panes independently capture overlapping presentation data | Implemented for engine/train catalog; measured captures reduced from two to one |
| R8 | P3 | Native tests splice other tests' source strings | Implemented incrementally for affected Deck, bindings, Route Builder, and snapshot scenarios |

P1 items should be resolved or explicitly accepted before calling the input/delivery work finished. The other items can be addressed in small, independently verified revisions.

## Confirmed behavior gaps

### R1: HALT can be followed by motion queued before the stop

**Evidence:** [QueuedCommandSender.submit](../../src/pytrain_ui/qt/command_sender.py#L53), its [ordinary delivery loop](../../src/pytrain_ui/qt/command_sender.py#L185), and [CabController.halt](../../src/pytrain_ui/qt/cab_controller.py#L1287).

HALT correctly bypasses a blocked ordinary sender through a separate emergency worker. Pending ordinary requests are not invalidated by that HALT. The ordinary worker resumes its existing queue when the blocker returns.

A fake-send reproduction used `QueuedCommandSender(coalesce_throttles=False)`:

1. Block an ordinary request in its `send` method.
2. Queue a relative speed request behind it.
3. Submit HALT and wait for the emergency worker to deliver it.
4. Release the ordinary blocker.

Observed delivery:

```text
Before unblocking: blocked command entered, HALT
After unblocking:  blocked command entered, HALT, RELATIVE_SPEED +5
```

This confirms local delivery ordering. It does not establish that a physical locomotive restarted; no train commands or hardware output were used.

The existing test `test_normal_commands_preserve_order_while_halt_bypasses_blocked_delivery` deliberately preserves queued Bell and Smoke requests after HALT. Those requests should not be confused with stale motion. Canceling a Core ramp or delayed protocol requests does not invalidate a Qt request that has not reached that layer yet.

**Suggested common approach:** give motion intents a cancellation generation and coordinate emergency cancellation across the application's cab and accessory senders. Keep immediate HALT delivery and preserve the intended ordering of unrelated commands. Define how held input is rearmed after HALT so it cannot immediately recreate canceled motion without a deliberate gesture.

This belongs in shared delivery/input ownership. It does not require a second All Stop button handler or a return to Deck-specific button dispatch.

**Targeted validation:** block normal delivery, queue relative and absolute motion, submit HALT, then unblock. Verify stale motion is discarded, unrelated commands follow the agreed policy, both panes are covered, held input does not restart motion, and a deliberate new gesture works. Include separate accessory senders and late completion of an in-flight ramp.

### R2: Keyboard activation can leave ASC2 Hold energized

**Evidence:** [FunctionButton keyboard handling](../../src/pytrain_ui/qt/qml/FunctionButton.qml#L699) and [AccessoryActionButton's hold/release ownership](../../src/pytrain_ui/qt/qml/AccessoryActionButton.qml#L75).

Space, Return, and Enter call `clicked()` on key press. Key release clears `keyboardPressed`, but does not emit `released()` or enter the `commandPressed` lifecycle used by pointer input.

ASC2 Hold starts its held address in `onClicked` and releases through `onReleased`, `onPressCanceled`, disabling, hiding, or destruction. Consequently, clearing the keyboard appearance does not finish its hold.

A native Qt check used the actual `AccessoryActionButton`, a fake controller, and `QTest.keyPress/keyRelease`:

```text
Key down:  calls=12+       heldAddress=12
Key up:    calls=12+       heldAddress=12
Disabled:  calls=12+12-    heldAddress=0
```

No relay hardware was operated. The relevant input handlers were unchanged by the in-progress Large Accessory presentation work.

**Suggested common approach:** keyboard and pointer input should enter, finish, or cancel the same semantic press lifecycle in `FunctionButton`. Preserve each key's activation policy, including release activation and one-shot behavior.

Some relative step controls already end immediately when `isPointerPressed()` is false. Those controls were not reproduced as stuck; their caller-specific defenses are further evidence that keyboard semantics should be explicit in the shared base.

**Targeted validation:** keyboard press/release on ASC2 Hold; focus loss, disable, hide, and destruction while held; ordinary one-shot buttons; release-activated buttons; and pointer/touch hold cancellation. Verify exactly one matching release and no repeated activation from keyboard auto-repeat unless explicitly supported.

### R3: Existing-record saves lack the replacement checks used elsewhere

**Evidence:** [OpsController.saveSwitchIdentity](../../src/pytrain_ui/qt/ops_controller.py#L396), [StateInfoController.saveAccessoryIdentity](../../src/pytrain_ui/qt/state_info_controller.py#L826), and the field-edit worker in the same controller. Compare the expected-object validation in [cab_commands.live_target](../../src/pytrain_ui/qt/cab_commands.py#L16) and the record-clear workers.

The save workers resolve their record by address when they run. They do not consistently verify that it is the record from which the edit originated. If resynchronization or deletion/recreation replaces a record at that address, an old edit can be written to the new record.

A focused check injected a deferred `action_submit` into `OpsController`, requested a Switch 8 identity save, replaced the store's state object before executing the captured worker, and mocked `BaseReq.process_sync_reqs`. The mock received the replacement object. No Base writes were sent.

This confirms the replacement behavior of the Switch identity worker. The analogous State Info paths were identified by source inspection; the same race was not separately reproduced through their GUI.

**Suggested common approach:** use a shared record transaction context containing scope, address, expected record identity, operation identity, and completion generation. Distinguish editing an existing record from intentional creation or overwrite. Reuse `BackgroundTasks` for execution and keep transaction-specific completion behavior in the owning controller.

This is also an opportunity to consolidate repeated identity validation, request construction, and cleanup validation between Ops and State Info. Do not collapse snapshot coalescing and ordered mutations into one queue; they serve different purposes.

**Targeted validation:** replace a record before execution and during delivery; delete and recreate the same address; navigate while saving; retry a failed save; and exercise explicit creation/overwrite. Old completions must not update a new editor, and stale edits must not silently become writes to replacement records.

### R4: Independent action-button skins bypass shared feedback

**Evidence:** native `Button` subclasses remain in:

- [StateValueDialog.EditorButton](../../src/pytrain_ui/qt/qml/StateValueDialog.qml#L79).
- [SpeedLimitDialog.EditorButton](../../src/pytrain_ui/qt/qml/SpeedLimitDialog.qml#L74).
- [StateInfoView.InfoButton](../../src/pytrain_ui/qt/qml/StateInfoView.qml#L201).
- [CabDialogPanel.DialogButton](../../src/pytrain_ui/qt/qml/CabDialogPanel.qml#L151).
- [BellHornPopup.OptionButton](../../src/pytrain_ui/qt/qml/BellHornPopup.qml#L33).
- Keypad digit keys have another native button skin.

These definitions reproduce caption/face styling but do not inherit `FunctionButton` or include `ButtonHaptics` in the cited definitions.

A native Qt check under the application's Basic style used the actual State Value Set key with a fake `hapticFeedback` counter:

```text
State Value Set: action submitted once, haptic requests=0
FunctionButton reference click: haptic requests=1
```

The counter verifies feedback requests, not physical vibration. This does not explain Bell's faint physical response: Bell already uses the shared feedback path. It does mean stronger device output alone will not give every on-screen action feedback.

**Suggested common approach:** migrate plain action keys to the shared input/feedback base, retaining their presentation skins and current activation policies. Release-activated native buttons should remain release-activated. Preserve native text fields, tabs, sliders, and other specialized controls rather than blanket-replacing all Qt controls.

**Targeted validation:** one haptic request per accepted pointer press, no feedback from disabled keys, preserved drag cancellation, correct release activation, and no duplicate pulse from row and nested-button handlers. Keep keyboard/physical-controller feedback policy separate from touchscreen feedback.

## Preventive consolidation and optimization

### R5: Give the Deck adapter an explicit QML interface

**Evidence:** [QtDeckPane.evaluate](../../src/pytrain_ui/qt/deck.py#L62), [input_state](../../src/pytrain_ui/qt/deck.py#L75), [QtDeckController.poll](../../src/pytrain_ui/qt/deck.py#L877), and [CabWorkspace.controllerInputState](../../src/pytrain_ui/qt/qml/CabWorkspace.qml#L118).

The adapter finds a private QML context through `workspace.childItems()[0]`. Actions are JavaScript strings containing private component IDs. Context priority is also expressed across QML state construction, the Qt adapter, and the shared router. Adding or reorganizing an overlay can require coordinated changes in several places.

Each `input_state` request constructs a QML expression, serializes the state, and parses JSON. The poll token calculation alone requests it roughly six or seven times per pane every 20 ms: approximately 600–700 serializations per second before processing input. This count follows from the source; it is not a measured hardware performance result, and no current freeze was attributed to it.

**Suggested common approach:** expose a small public workspace interface and a structured input-context model. Replace dependence on private IDs and visual child order. Reuse a context capture within an input operation, refreshing it after navigation so a newly opened editor cannot be bypassed by stale state.

**Targeted validation:** all context-priority and custom-binding scenarios; multiple actions in one poll where the first changes the page; popup/Help transitions; and a counter or profile showing reduced serialization on an idle Deck. Preserve pane focus and immediate HALT access.

### R6: Share slider interaction state while retaining distinct rendering

**Evidence:** [VerticalThrottle](../../src/pytrain_ui/qt/qml/VerticalThrottle.qml#L38), [VerticalCabControl](../../src/pytrain_ui/qt/qml/VerticalCabControl.qml#L30), [AccessoryThrottle](../../src/pytrain_ui/qt/qml/AccessoryThrottle.qml#L39), and the [operating accessory analog slider](../../src/pytrain_ui/qt/qml/AccessoryOperatingView.qml#L663).

Pending values, confirmation timing, grabbing, cancellation, source ownership, and spring return have several implementations. Repeat ownership is also distributed between QML and controllers. Their distinct appearance and command semantics are reasonable; maintaining separate interaction state for each makes future fixes easier to miss.

**Suggested common approach:** extract a shared gesture lifecycle with explicit range, orientation/inversion, spring return, confirmation, input source, and target identity. Keep rendering and command adapters separate. Make neutral delivery and repeat cadence explicit policies, including the Deck joystick's no-neutral-command behavior.

No new slider defect was reproduced in this review.

**Targeted validation:** positive and negative relative travel, immediate centering, finger/joystick ownership, direction changes, input cancellation, target changes during a hold, and unchanged poll deduplication. Exercise both orientations and all three platform profiles.

### R7: Share overlapping presentation captures across panes

**Evidence:** [per-pane controller construction](../../src/pytrain_ui/qt/app.py#L225), [EngineCatalogController refresh/capture](../../src/pytrain_ui/qt/catalog_controller.py#L91), and the cab/working-set snapshot readers.

Each pane owns readers for overlapping engine/train data. Worker execution protects Qt from state locks, but repeated full scans and copies still compete for CPU and Core locks. Command notifications and completed-state notifications can also request overlapping refreshes.

**Suggested common approach:** start with one shared engine-catalog capture per application and retain independent per-pane filters, selection, and navigation. Consider further shared domain snapshots only after measuring their cost. Do not route unrelated blocking reads through a single global executor.

This is an optimization candidate, not proof of the current throttle pauses or a remaining synchronous GUI-thread read.

**Targeted validation:** capture counts under ramp feedback and roster changes; idle and loaded Deck frame responsiveness; independent pane navigation; discovery, renaming, and deletion; and unchanged ordering of completed-state updates.

### R8: Replace native-test source splicing with a stable harness

**Evidence:** [test_qt_roster_badges.BADGE_CHILD](../../tests/ui/test_qt_roster_badges.py#L12), the transaction scenario in `test_qt_record_transactions.py`, and other native tests that slice another test's source at a function name and append replacement scenario code.

The checks are valuable, but scenario construction depends on string markers and hidden setup from other tests. Renaming a helper can break unrelated scenarios, and it is difficult to see each test's full setup and lifetime assumptions.

**Suggested common approach:** extract stable subprocess setup, isolated state factories, and Qt interaction helpers into test support modules. Keep scenario assertions and process isolation. Migrate gradually when touching those scenarios; a broad test rewrite is unnecessary.

**Targeted validation:** run each migrated native scenario independently, retain its existing assertions and timeout behavior, verify cleanup/isolation, and compare runtime. Follow the repository's inspection requirements for every modified test file.

## Recommended order

1. Resolve or consciously accept R1 and R2: motion cancellation across HALT and the shared keyboard press lifecycle.
2. Add a consistent captured-record transaction policy for R3.
3. Consolidate plain action-button input/feedback for R4, independently of device-strength haptics research.
4. Introduce the public Deck workspace interface and reduce redundant context serialization for R5.
5. Consolidate slider interaction ownership incrementally for R6.
6. Profile before broadening R7; migrate R8 alongside affected test changes.

Small cleanup candidates include the unreferenced `RosterMenuButton.qml` and the older `QtDeckController.controlsText` presentation. The current Help GUI uses `controlsGuide`; `controlsText` still has test consumers. Check for an external compatibility requirement before removing either.

## Accepted decisions and review limits

- **G10 remains accepted:** the dormant synchronous Admin address getter has its warning comment; the current Admin GUI uses cached network readings. This review does not recommend changing it.
- **G11 remains accepted:** pre-event-loop startup delays are outside this cleanup recommendation. Do not move them merely to satisfy an abstract rule.
- Preserve the existing emergency button flow, independent panes, approved platform layouts, custom bindings, and worker-only transport guarantees.
- The focused reproductions used fake senders/controllers and in-memory records. No train commands, Base writes, or physical haptic output were sent.
- No production or test files were edited by this review. The complete unit/native suite was not rerun for this read-only audit. Each accepted implementation change still requires its targeted checks, full unit suite, repository Ruff checks, and modified-test inspections under `AGENTS.md`.


## Follow-up: R1, R2, R4, and R5

R1 now invalidates every pending ordinary request across the application's shared
cab sender and separate accessory/LCS senders when Halt is submitted. This
includes queued horn and light requests, as explicitly requested. Emergency
requests bypass blocked ordinary work. Captured cancellation generations are
checked again after deferred preparation and before delivery; canceled late ramp
startup is retired on its worker. Already submitted transport cannot be recalled.
Direct input cancellation stops repeat sources, and an observed held physical
control must release/recenter before it can act again. Release cleanup remains
best effort and does not wait on the GUI thread.

R2 moves keyboard input through the existing shared semantic press lifecycle.
Space/Return/Enter release the owned Hold exactly once; focus loss, disabling,
hiding, destruction, and Halt cancel it. Explicit release activation and declared
repeat timing are retained. Native-dialog compatibility options preserve the
original Space-only policy and native pointer hit behavior where appropriate.

R4 migrates seven ordinary missing-feedback skins through DialogActionButton,
an appearance adapter over FunctionButton. Native dimensions, padding, fonts,
selected/disabled appearance, pointer re-entry, release timing, scrolling and
hold-to-clear were characterized before migration. Three platform profile cases
verify accepted action and haptic counts; 30 saved baseline/current render pairs
match. This verifies feedback requests, not physical vibration strength.

R5 exposes a versioned WorkspaceInput QML/Python boundary with typed actions and
detached structured snapshots. Production routing no longer depends on visual
child order, private QML expression strings, or JSON serialization. Input
operations reuse a capture and invalidate it after navigation, so subsequent
events see the newly opened panel. The diagnostic evaluate hook remains for
existing tests only. See [the public API contract](WORKSPACE_INPUT.md).

## Follow-up: R3, R6, R7, and R8

R3 captures the record identity and editable Base metadata when an editor opens.
An external change marks only the affected field red and blocks Save and editor
Clear. The draft remains available, including after replacement or deletion.
Reload/Reopen explicitly discards that draft and captures current values; Keep
Editing retains it. Own unsaved changes and operating updates do not turn fields
red. Route comparisons include ordered `(tmcc_id, flags)` tuples, so element
order, action, address, and saved Out orientation are protected while alignment
feedback is ignored. Zero road numbers and empty wire readbacks compare equally.

Save workers revalidate identity and metadata after queued waits and request
preparation. Field-type updates accept an optional pre-delivery callback in the
existing Base helper, so their validation also occurs after packet preparation.
Editor Clear workers apply the same captured baseline. Comparisons shown by the
GUI use detached metadata and captured identities, never live state reads.
These are optimistic client checks, not a server-side atomic transaction: writes
already handed to transport cannot be recalled, and another operator can still
change a record after the last check. No transport lock is held by the GUI.

R6 introduces SliderInteraction as a shared nonvisual lifecycle for four slider
skins. Range/step/orientation, spring return, confirmation, captured target,
source ownership, cancellation, and repeat cadence are explicit policies. The
native input adapters, geometry, and delivery callbacks remain in their existing
skins. Characterization tests passed before extraction and after it; all three
profile geometry records and 30 before/after renders match. A held-arrow test
also exposed immediate release during a stale QML `pressed` binding window.
FunctionButton now checks raw pointer/keyboard state at that boundary; its new
regression reproduced the failure before the fix.

R7 shares only the engine/train catalog controller and its subscription/cleanup;
each pane retains its own scope, filters, search, sort, selection, navigation,
and cab. Measured initial/refresh capture counts and catalog ownership dropped
from two to one. The small fixture does not establish physical-device frame-rate
gains. Other domain captures were deliberately not consolidated without evidence.

R8 supplies explicit native setup/run support and migrates the affected Deck,
custom-binding, Route Builder, and blocked-snapshot scenarios while retaining
their assertion bodies and subprocess isolation during migration. The separate
R1 follow-up deliberately updates the old preserve-Bell-after-Halt expectation
to whole-queue cancellation and verifies a new Bell works afterward. Unaffected older fixture splicing
can migrate when those tests are next edited. The timing comparison showed no
material speedup. See [capture and fixture measurements](CATALOG_AND_NATIVE_FIXTURES.md).

All R1–R8 follow-ups are implemented. Final combined unit/native and inspection
results are recorded in the handoff notes. G10/G11 remain accepted without expansion.
