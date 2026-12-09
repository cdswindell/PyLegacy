# Remaining GUI thread risks

Updated December 9, 2026. Audit baseline: `36d2f6525` on
`qt-ui-rearchitecture`. Covers the shared Qt application on Steam Deck,
Raspberry Pi, and Mac, including the layout frontend.

Every risk below must be fixed and verified or explicitly accepted by David.
None is accepted by default. An implementation in progress is still open until
its checks pass and its disposition is recorded here.

The highest priority is synchronous command delivery: the client transport
connects with a five-second timeout, then removes that timeout before waiting
for the server response. Retries can extend the wait further. Calling this
transport from a Qt slot can therefore stop input and painting indefinitely.
See [CommBufferProxy.enqueue_command](../../src/pytrain/comm/comm_buffer.py).

## Risk register

| ID | Priority | Remaining GUI thread work | Disposition |
| --- | --- | --- | --- |
| G01 | Critical | Route command delivery | Fixed and verified in this revision |
| G02 | Critical | Switch operations and direct All Stop delivery | Fixed and verified in the emergency-delivery revision |
| G03 | Critical | Accessory quick actions, relay operations, and IR Track selection delivery | Fixed and verified in the accessory-delivery revision |
| G04 | High | Info, address programming, and record editing delivery | Fixed and verified in the record-transaction revision |
| G05 | High | Layout power and launchpad command delivery | Fixed and verified in the layout-delivery revision |
| G06 | High | Catalog rebuilds and refresh bursts during synchronization | Fixed and verified for production Qt refresh paths, including sustained feedback |
| G07 | High | State-lock acquisition in GUI refresh paths | Fixed and verified for production Qt state reads, target setup, preparation and retirement |
| G08 | Medium | Artwork file discovery and metadata reads | Fixed and verified in the asset-discovery revision |
| G09 | High | Admin status polling and closing during synchronization | Fixed in controlled blocked-work tests; physical sync confirmation remains |
| G10 | Low | Synchronous OS interface enumeration exposed by Admin | Accepted by David December 9, 2026 for current unused exposure; warning added; revisit before GUI-thread use |
| G11 | Low | File and platform probes during initial application construction | Accepted by David December 9, 2026; startup delays are acceptable; do not refactor |

## G01 Route command delivery

At the audit baseline, `OpsController.fireRoute()` and the Route branch of
`operate()` call `CommandReq.send()` on their caller's thread. They are invoked
by roster Align, row gestures, controller actions, and layout route activation.

Route requests now use `QueuedCommandSender`, including a route controller
constructed without application wiring. Pending state is recorded immediately.
The roster row pulses until state feedback reports Aligned or ten seconds
elapse. Four focused unit tests and a native scenario verify independent
requests, retry deadlines, deletion, failure cleanup, background delivery, and
closing an owned sender without joining it. The native scenario covers
Pi/PyCab/Deck, repainting and another control while transport remains blocked,
then alignment and timeout. See
[the route feedback tests](../../tests/ui/test_qt_route_feedback.py).

This closes G01's transport work. State-lock and model-rebuild risks remain
tracked separately in G06/G07. The implementation and this disposition are
versioned together; the change record identifies this revision in Git history.

Sources: [OpsController](../../src/pytrain_ui/qt/ops_controller.py),
[application wiring](../../src/pytrain_ui/qt/app.py), and
[OpsView](../../src/pytrain_ui/qt/qml/OpsView.qml).

## G02 Switch operations and All Stop delivery

Fixed and verified. Switch operations now use the shared background sender in
the application, with an owned sender for standalone controllers. Cab and
Accessory controllers also supply an owned sender when no sender is injected;
the Qt direct-delivery fallback is removed. Layout All Stop delegates to its
cab's background path.

All Stop keeps its existing button handlers and builds the same global halt
request. The shared `QueuedCommandSender` recognizes TMCC1/TMCC2 halt requests
and delivers them on a separate emergency worker, so an ordinary request's
blocked acknowledgment cannot hold Stop behind it. Reset, Bell, Smoke, and
other ordinary requests retain FIFO order. Shutdown never joins either worker;
accepted halt requests remain best-effort deliveries during cleanup.

The native test holds a real switch request at a transport barrier, opens
popups, and taps the real Engine, Switch, Route, and Accessory All Stop keys on
Pi/PyCab/Deck profiles. Every press delivers exactly one global `fe ff ff` packet
outside Qt before ordinary transport is released, and repainting continues.
Units cover every standalone switch entry path, standalone Cab/Accessory halt,
nonblocking close, ordinary ordering, and layout delegation. Existing route
feedback also passes. See [the safety-delivery tests](../../tests/ui/test_qt_safety_delivery.py).

Sources: [QueuedCommandSender](../../src/pytrain_ui/qt/command_sender.py),
[OpsController](../../src/pytrain_ui/qt/ops_controller.py),
[CabController](../../src/pytrain_ui/qt/cab_controller.py),
[AccessoryCatalogController](../../src/pytrain_ui/qt/accessory_controller.py), and
[LayoutController](../../src/pytrain_ui/qt/layout_controller.py).

## G03 Accessory and IR Track delivery

Fixed and verified. Every accessory delivery entry now uses the background
sender: quick BPC2/ASC2 power, uncoupler pulse/read/write, configured command
and pulse operations, and IR Track selection, alongside the existing relative
and AMC2 paths. Captured addresses and ordinary FIFO ordering are preserved.

Relay writes display Sending until the transport acknowledgment completes;
only then does the hardware-confirmation deadline start. A queued completion
checks the request generation and ignores stale results or an earlier device
readback. Delivery errors clear pending state and allow retry. Closing captures
held-output releases and starts independent best-effort cleanup without joining
blocked ordinary delivery. Failed cleanup requests remain owned for explicit
retry.

Nine parameterized blocked-transport cases cover the public entry paths, target
capture, and held-output ordering. Additional tests cover late acknowledgment,
early authoritative readback, delivery errors, and nonblocking shutdown. The
native two-pane test proves Back, another pane's scope key, and repainting work
while a real BPC2 delivery is held. Existing emergency-halt and Sensor Track
navigation scenarios also pass. See
[accessory delivery tests](../../tests/ui/test_qt_accessory_delivery.py) and
[sender completion/cleanup tests](../../tests/ui/test_qt_command_sender.py).

This closes delivery isolation only; remaining live state/property capture is
tracked under G06/G07.

Source: [AccessoryCatalogController](../../src/pytrain_ui/qt/accessory_controller.py).

## G04 Info and record editing delivery

Fixed and verified. Info identity reads and writes, field saves, accessory
creation, engine programming/creation, switch identity/programming/provisioning,
and route record writes run as ordered background transactions. Each operation
captures its target and draft. Request builders use detached identity data, so
a failed send does not mutate the authoritative record or suppress an identical
retry. Engine confirmation deadlines start after transaction completion.

Queued Qt completions update status and close a successful editor. A failed
save retains entered text and restores editing. Close/Cancel and shutdown do
not join workers. Info view generations suppress late results after navigation;
route completion also checks the original draft and its contents before
retiring it. Address keypads wait for their captured programming result.
Existing asynchronous record clearing is preserved.

Blocked-work tests cover Info read, field, identity, add, create and address
entry points; switch identity/address and route saving; FIFO order, errors and
same-draft retry, and closing/navigation before completion. A native test clicks
the real Info Close key and the opposite pane's scope key and repaints while a
Base write is blocked. Existing Info and roster native scenarios also pass.
See [record transaction tests](../../tests/ui/test_qt_record_transactions.py).
Remaining read-side draft/property locking is tracked under G07, rather than
being implied closed by isolating writes.

Sources: [StateInfoController](../../src/pytrain_ui/qt/state_info_controller.py),
[OpsController](../../src/pytrain_ui/qt/ops_controller.py), and the draft/session
objects those controllers invoke.

## G05 Layout and launchpad delivery

Fixed and verified. Layout power and generic accessory tiles now submit to the
shared command sender. Launch Pad quick actions, track power, timer callbacks,
and command-triggered lighting use that same FIFO, preserving track-power then
startup ordering and protocol repeat/delay values. The existing launch-sequence
worker is retained and checks closure before starting its action. Timers stop
on close, late feedback is ignored, and pending ordinary delivery is discarded
without joining transport. Standalone controllers own a background sender.

Blocked-transport units cover accessory/train power, generic TMCC, launch
ordering, abort UI, and close. Two native two-pane cases hold launch or power
transport while the opposite pane's real All Stop key works, navigation and
repainting continue, and the window closes. The existing complete layout
scenarios pass at single-pane and two-pane Pi sizes and fullscreen. Native
waits explicitly yield to Python snapshot workers while processing Qt events;
all original geometry and behavior assertions remain.

See [layout delivery checks](../../tests/ui/test_qt_layout_delivery.py),
[controller checks](../../tests/ui/test_qt_layout_controller.py), and
[Launch Pad checks](../../tests/ui/test_qt_layout_launch.py).
State capture/property work remains separately tracked under G06/G07.

Sources: [LayoutController](../../src/pytrain_ui/qt/layout_controller.py) and
[LaunchPadController](../../src/pytrain_ui/qt/launch_controller.py).

## G06 Catalog rebuilds during synchronization

At the audit baseline, `EngineCatalogController.reload()` enumerates and transforms
the engine/train store on Qt's thread. `AccessoryCatalogController.reload()` reloads accessory
configuration and rebuilds descriptors, LCS associations, and rows. That
configuration loader constructs a new set and reads the file; it is not a
cached lookup. Switch/route reloads and `LayoutController.refresh()` also build
models on Qt's thread. Multiple notifications can cause repeated work in both
Deck panes even when the roster is hidden.

An earlier local measurement recorded about 82 ms for a 98-record accessory
rebuild on the Mac before QML refresh work; see the relative-throttle findings
in [the handoff](STEAM_DECK_HANDOFF.md). Full synchronization can generate many
such refresh triggers. This is a concrete remaining source of GUI latency,
though it does not identify the sole cause of the reported Admin freeze.

Build snapshots in workers, coalesce invalidations, apply only the latest
completed result on Qt, and keep live operating values separate from identity
changes. A synchronization watcher can defer redundant catalog work until a
stable snapshot is available. Preserve live discovery, deletions, selection,
scroll position, and ordinary operating feedback. Validate populated rosters
and sustained feedback while interacting with both panes.

Production application wiring now enables background capture for live Engine,
Train, Accessory, Switch, and Route catalog refreshes. `SnapshotLoader` keeps
one reader in flight, coalesces bursts, discards invalidated results, and applies
completed data on Qt. Closing discards results without joining a blocked reader.
Accessory registry bootstrap is guarded against concurrent readers. Initial
pre-event-loop loads remain unchanged under G11; direct controller construction
without background refresh also retains its synchronous behavior.

G06 remains open for selected-working-set/cab model capture and bounding
GUI-side application costs under sustained load. Moving catalog capture does
not by itself prove those remaining paths are safe.

A further G06 milestone separates artwork arrival from cab control
configuration. Asset/preparation notifications update image bindings through
`artworkChanged` and an asset revision; they no longer replace action-model
arrays. A native Train Link regression holds a real key, delivers an icon-ready
notification, verifies that the same delegate remains alive, and releases it;
exactly one command reaches the selected car. This fixes an input-loss source
found while exercising the new asset workers. All existing routing/geometry
assertions remain in place. Remaining capture/application work above is open.

Layout power rows, power readings, and Base layout name now come from a
coalescing worker snapshot in production. Getters and navigation project cached
values. Power requests capture the displayed intent, validate the target under
its state lock on the delivery worker, then release that lock before transport.
A thousand invalidations produce one active read and one follow-up. Late reads
are ignored after close. A real two-pane layout test holds an ACC state lock
while the header, navigation, opposite All Stop, repainting, and close work.
The complete single/two-pane/fullscreen layout and blocked-delivery scenarios
pass. See [layout snapshot checks](../../tests/ui/test_qt_layout_snapshot.py).
Accessory operating/detail/motor views now use a separate detached-state
snapshot reader. Component Conditions, LCS occupant discovery, and mutable
motor/lamp capture run in that worker. UI gating, relay capabilities, direction,
Sensor Track selection, and motor intent merge use only captured data. Shared
reader calculations preserve the standalone behavior. Earlier captures cannot
replace newer operating feedback. Relative and AMC2 motor/lamp feedback refresh
only operating values; the roster is neither rebuilt nor notified. Optimistic
motor values and their expiry use the same operating-only signal. A thousand
feedback packets coalesce into at most one active read and one follow-up.

Blocked-state units verify motor/relay actions, descriptor reads, Sync, Close,
and worker identity. A real two-pane test holds the AMC2 Condition while motor
commands, opposite scope selection, repainting, and window close work. Native
layout and accessory roster/navigation scenarios remain covered. See
[accessory snapshot checks](../../tests/ui/test_qt_accessory_snapshot.py).
Selected-engine/Train Link/cab capture and application costs remain open.

Sources: [EngineCatalogController](../../src/pytrain_ui/qt/catalog_controller.py),
[AccessoryCatalogController](../../src/pytrain_ui/qt/accessory_controller.py),
[ConfiguredAccessorySet.from_file](../../src/pytrain/gui/accessories/configured_accessory.py),
[OpsController](../../src/pytrain_ui/qt/ops_controller.py), and
[LayoutController](../../src/pytrain_ui/qt/layout_controller.py).

## G07 State lock waits

At the audit baseline, `OpsController.reload()` and `_refresh_row()` explicitly
acquire each state's `synchronizer` on Qt's thread. Production Ops roster refreshes
now capture those rows in a worker, preserving the locks. Other refresh and draft paths consult state
properties or helpers that can acquire locks. A background update or cleanup
that owns one of these locks can consequently delay the GUI, even though the
network work itself is elsewhere.

Capture consistent snapshots outside Qt or use a nonblocking read with a later
retry. Do not remove synchronization or read partially updated structures to
hide the stall. Hold the relevant lock in a worker test and prove that input,
painting, and closing continue before the lock is released.

Watcher/subscription retirement is now isolated as a verified G07 milestone.
Cab target changes and shutdown hand Python subscription cleanup to independent
daemon workers. Working-set pruning/closing uses the same path. One held state
lock cannot prevent another resource from retiring; failed ownership survives
the Qt pane and remains available for explicit retry. Late callback results are
fenced by target/subscription generations. Working-set dispatcher/notifier
callbacks now marshal captured activity/signatures through Qt signals before
changing controller state.

A real Deck test holds the old engine's Condition while changing the cab target,
using the other pane, repainting, and closing. Unit tests cover independent
retirement, retry, owner-thread callbacks, and stale subscription tokens.
Existing Train Link and cab-selection tests pass. See
[retirement checks](../../tests/ui/test_qt_retirement.py).
The other live reads, model properties, and draft refreshes above remain open;
this milestone does not close G07 as a group.

Production Info views now capture detached component data and draft discovery
in workers. Opening, periodic refresh, keypad availability, clear validation,
and deletion checks do not resolve live records on Qt. View generations and
edit revisions fence older reads; later drafts survive an in-flight refresh.
Clear retains the original state identity and validates replacements in its
worker. Duplicate deletion/completion notifications are suppressed by identity.
Closing neither joins these reads nor waits for cleanup.

The blocked-state unit and native checks cover opening Info, creating a draft,
Close, repainting, opposite-pane navigation, and shutdown before releasing the
lock. Existing fixed layouts, editor navigation, discard prompts, and record
transactions retain their native checks. See
[Info snapshot checks](../../tests/ui/test_qt_info_snapshot.py).
Other live control/property and target-setup reads remain open under G06/G07.

Train Link consist and car identity capture also use a coalescing worker.
The current scope/train tuple fences late reads; navigation clears the old
cars immediately. Missing-record signals can navigate reentrantly without an
older result restoring those cars. Already validated car deletions remove the
cached tile/control target immediately, then request an authoritative refresh.
This preserves immediate DELETE navigation without another GUI-side live read.
Units hold real train and car Conditions during refresh/navigation/close and
exercise a thousand invalidations, renaming, deletion, and reentrant navigation.
The existing full native car routing, train slider, held-key cancellation,
geometry, overflow, and deletion scenario passes with explicit membership
readiness checks. See
[Train Link snapshot checks](../../tests/ui/test_qt_train_link_snapshot.py).
Cab construction when selecting a car remains part of the open target-setup
work, rather than being implied closed by moving membership reads.

Switch/Route editor reads now share the completed roster snapshot: identity,
LCS ownership/board details, clear eligibility, related route graphs, and route
candidates. Component and alignment dictionaries are detached under state
Conditions. Applying related metadata updates bindings even if the main row is
unchanged and preserves the open draft. Writes validate live route graphs and
LCS ownership on their worker. Cleanup captures live identity for its worker
and verifies replacement there; completion performs no live lookup on Qt.
Busy-state completion notifies independently of unchanged roster data, allowing
the same Clear hold to retry after failure.

Actual Switch/Route Condition barriers cover getter/draft operations, a thousand
invalidations, close, and late results. Units verify related-name refresh,
draft retention, detached alignment, ownership changes before programming, and
clear validation on workers. Native editing, route feedback, and all four
success/failure cleanup cases remain covered. See
[Ops snapshot checks](../../tests/ui/test_qt_ops_snapshot.py).
Selected-working-set/cab paths and sustained application costs remain open;
G07 is not closed by these editor changes.

LCS configuration now captures component records under their Conditions and
copies the PDI configuration store on a worker. Existing registry discovery
runs against those detached inputs. Module rows, assignment/overlap checks,
reported options and train names use the captured address map. Selecting a
reported module reconciles one completed read; subsequent user edits and
Configure commit the displayed draft and cannot be reseeded by late metadata.
Fingerprints include reported option values as well as packet bytes. Live
ACC/IRDA and synchronization updates reach this reader through the state bridge.

Production readback unsubscription retires independently, retains failures for
retry, and ignores replies after close. Shutdown attempts every owned resource
after ordinary failures. Actual component-lock and blocked-unsubscribe tests
cover queries, edits, Configure and close; a thousand refreshes coalesce. Packet
ownership and draft preservation are verified. Native checks retain real touch,
scrolling, opposite-pane commands, blocked transport and late-close assertions.
Touch tests wait for stable popup geometry after resize and yield a real touch
frame; they do not invoke action signals in place of pointer input. See
[LCS snapshot checks](../../tests/ui/test_qt_lcs_snapshot.py).
Initial pre-event-loop capture remains part of the open G11 startup discussion.

Sources: [OpsController](../../src/pytrain_ui/qt/ops_controller.py),
[StateInfoController](../../src/pytrain_ui/qt/state_info_controller.py), and
[state synchronization](../../src/pytrain/db/component_state.py).

Active-engine working-set capture is now also isolated. Production selection,
dismissal, pruning, Bluetooth alias deduplication, train membership, activity
signatures and Sensor Track sightings use detached scalar records and worker
indexes. Commands arriving before discovery are retained until capture. Target
changes request refreshes. Reconciliation emits once only if visible data has
changed, preserving active-list scroll position on unchanged reads. Closing
discards late captures without joining.

Real Condition barriers cover queries, a thousand invalidations, navigation and
close; focused tests cover deletion, dismissal, aliases and new discovery. A
native Deck barrier verifies other-pane input, painting and exit. The existing
complete Train Link routing/gesture/geometry/scroll scenario passes. See
[working-set checks](../../tests/ui/test_qt_working_set_snapshot.py).
Cab live properties/target setup and sustained-load application costs remain
open; this milestone does not close G06/G07.

Cab target setup and presentation reads now use worker-captured scalar frames,
shared with Train Link car controls. The frames materialize computed equipment,
head, ramp and ownership values. GUI properties, selection, remembered scopes
and artwork identity do not consult live component records. New discovery is
resolved by capture; newer navigation and close discard pending target intent.

Cab mutations now capture method arguments and the displayed record identity.
Delivery workers validate replacement/deletion and prepare live adapters,
sequences and ramps. Deck destinations keep per-target coalescing independent
of ordinary FIFO work and All Stop's emergency worker. Preparation errors no
longer abandon the target's worker. Speed-limit writes keep FIFO order.
Retirement callbacks weakly reference Qt owners, avoiding final owner release
on a cleanup worker. Teardown continues after ordinary resource failures.

Blocked-state/preparation tests cover properties, navigation, car setup, captured
target ordering, replacement guards, close and worker recovery. Native tests
retain Reset release, Train Link command counts/routing, gestures, scrolling,
relative throttles, opposite-pane input, painting and exit. See
[cab snapshot checks](../../tests/ui/test_qt_cab_snapshot.py).
Sustained-load publication/application and the final live-read audit remain
open under G06/G07; G10/G11 are still deferred for discussion.

### Final G06/G07 disposition, December 9

G06 and G07 are fixed and verified for the production application on its shared
Pi, Mac and Steam Deck paths. Earlier partial milestones above describe the
sequence of fixes; their remaining-work statements are superseded here.
Standalone controllers retain their existing inline API unless background
refresh is enabled. The application enables it for every live controller.

Live snapshots publish completed captures while coalescing one follow-up, so
continuous feedback cannot indefinitely invalidate every result. Target/draft
identity fences still reject stale navigation and edits. Cab and working-set
readers capture only changed addresses during ordinary feedback, retaining
other immutable records and updating dependent train heads. Explicit full
refreshes and synchronization still discover additions/deletions. A small
identifier-exchange lock is released before any component read. Pending engine
selections survive discovery and cannot override newer navigation.

The audit's final Launch Pad availability/light getter now uses a worker.
Address availability scans the LCS registry once for all 98 keys, eliminating
quadratic registry discovery. Engine feedback no longer refreshes the LCS
address map. Unchanged accessory snapshots update operating capabilities without
notifying/replacing roster rows. Relative feedback never requests a roster
rebuild. Captured ramp claims expire using their recorded deadlines; a timer
requests a worker refresh and notifies the UI without requiring another packet.

Real lock/preparation barriers cover input, target/car setup, repainting,
opposite-pane controls, shutdown and late results. Discovery, deletion, aliases,
newer navigation, failed delivery preparation and ownership expiration have
focused tests. Applying a 1,024-record cab capture took a maximum of 0.62 ms in
one Mac measurement. A native two-pane test with 256 engines and 98 accessories
observed 25 speed values during continuous feedback with a 57 ms maximum event
loop gap after first-scene warmup; real buttons, repainting and Close worked.
These are software checks, not physical Deck/Pi performance measurements.

The complete unit suite passes 11,445 tests (35 skipped, 109 native deselected).
The full native selection exercised 109 scenarios; after resolving three late
failures, all affected accessory, popup, relative-throttle and load scenarios
pass their targeted reruns. Existing command counts, Reset/RESET_ONLY timing,
All Stop priority, ownership guards, geometry, gestures and scrolling assertions
remain. Popup tests use the approved region below the original All Stop header.
A preexisting PDI byte-comparison race now freezes each test case's timestamp;
production timestamp behavior is unchanged. Whole-repository Ruff and PyCharm
inspections of every modified test file are required before this check-in.

G09's physical-device synchronization confirmation remains a manual follow-up;
its blocked-work software proof is unchanged. G10's current dormant exposure
has the explicit acceptance recorded below. G11 has the explicit startup-only acceptance recorded below; no startup
refactoring is authorized. First-scene/startup work is excluded from the
sustained-feedback measurement.

See [live-load checks](../../tests/ui/test_qt_live_load.py),
[cab snapshots](../../src/pytrain_ui/qt/cab_snapshot.py),
[working-set snapshots](../../src/pytrain_ui/qt/working_set_snapshot.py), and
[coalescing readers](../../src/pytrain_ui/qt/snapshot_loader.py).

## G08 Artwork discovery and metadata

Fixed and verified. Cab artwork resolution captures the target's immutable
identity and resolves custom/product/generic sources in a background cache.
Product JSON, file discovery, and file existence checks run there. Live cab,
accessory, LCS, and layout icon/image getters use asynchronous asset caches;
accessory roster discovery remains in its catalog worker. Cache completions
are coalesced before notifying QML.

`ArtworkLoader.request()` now performs only in-memory lookup and enqueueing.
Path resolution, stat, image preparation, and cache-file checks run in its
worker. Repeated getters do not stat the prepared image. Refresh Images
invalidates the source/preparation caches and resets the path index in the
worker; revision checks discard older results. Cached files are not polled
from QML. An empty placeholder is shown until the result is available.

Units verify coalescing, cached/negative results, revision fencing, errors,
blocked discovery, and owner-thread-free resolve/stat. Three real Deck cases
block source search, product JSON reading, and stat in turn, while the opposite
pane's real scope button, repainting, and close remain responsive. Existing
image-preparation and complete layout native scenarios pass, retaining all
geometry assertions. See
[asset discovery checks](../../tests/ui/test_qt_asset_discovery.py) and
[artwork preparation checks](../../tests/ui/test_qt_artwork.py).

Sources: [CabController](../../src/pytrain_ui/qt/cab_controller.py),
[ArtworkLoader](../../src/pytrain_ui/qt/artwork.py), and
[path lookup](../../src/pytrain/utils/path_utils.py).

## G09 Admin status and closing during synchronization

Admin's RESYNC command already used a worker at the audit baseline. Its status
properties consulted runtime/state data on Qt, and synchronization could trigger
repeated GUI-side catalog work. Moving that existing send alone was insufficient.

Admin now returns cached status, captures updates outside Qt, and receives
BASE 0/SYNC 99 invalidations through the application's shared state bridge. Its
visible refresh timer schedules a coalesced background read. Closing or hiding
Admin does not wait for the sync send, status capture, or roster capture; showing
the underlying page requests a background refresh instead of doing that capture
inline. G10's legacy addresses property is unchanged pending discussion.

The native regression blocks the real RESYNC send and the status/catalog capture
boundaries simultaneously. It verifies on-screen Close, physical X, reopening,
repainting, and a real scope-button press in the opposite pane before releasing
any blocked work. It exercises Pi/PyCab/Deck presentation, then verifies cached
Reloading/Loaded status and reload availability after completion. Unit tests
cover coalescing, invalidated results, read failure recovery, and late-result
suppression. Physical-device sync confirmation is still requested; this does
not close the separately listed G06/G07/G08 paths.

Sources: [AdminController](../../src/pytrain_ui/qt/admin_controller.py),
[SnapshotLoader](../../src/pytrain_ui/qt/snapshot_loader.py),
[the responsiveness tests](../../tests/ui/test_qt_snapshot_loader.py), and G06/G07.

## G10 Admin interface enumeration

`AdminController.addresses` calls `psutil.net_if_addrs()` synchronously. Current
Manage QML uses the background `NetworkMonitor` instead, so this exposed
property is a dormant risk rather than a confirmed active freeze path.

A source search on December 9 found no built-in QML binding or Python caller of
this property. The visible Network card binds to `admin.network.reading`; its
OS/interface queries run on the network worker. Opening Manage PyTrain, using
its controls, or receiving normal network refreshes therefore does not exercise
G10's synchronous getter.

The remaining exposure is a future GUI binding, button handler, or external
caller that reads `AdminController.addresses` on Qt's thread. A slow OS interface
query would then pause input and repainting for the entire application window,
including both Deck panes, until that call returns. It is local interface
enumeration, not a query to the PyTrain server. No active user-facing blockage
path was identified in the current GUI.

Accepted by David on December 9, 2026: retain the method as it is because the
current GUI does not exercise the synchronous path. A comment in the getter
warns that direct GUI-thread use, including a QML binding, can delay input and
painting. No runtime behavior was changed. Revisit before introducing any such
caller; this acceptance does not cover activating the blocking path on Qt.

Source: [AdminController.addresses](../../src/pytrain_ui/qt/admin_controller.py).

## G11 Initial application file probes

Initial construction still performs local work such as application-icon reads,
preference access, installed-version checks, and path/configuration discovery.
These occur before normal interaction, so their primary impact is launch delay.
Slow storage or unexpectedly expensive platform probes can extend that delay.

Accepted by David on December 9, 2026: “these delays happen at start-up and
are acceptable.” Do not refactor these startup paths. This acceptance applies
to initial construction/first-scene startup delays on Pi, Deck, and Mac; no
startup timing bound was requested. It does not accept repeating the same work
from a live GUI property or button handler. Revisit only if the work moves into
normal interaction or David changes this decision.

Sources: [application construction](../../src/pytrain_ui/qt/app.py),
[AdminController construction](../../src/pytrain_ui/qt/admin_controller.py), and
[session preferences](../../src/pytrain_ui/qt/session.py).

## Paths already isolated from the GUI thread

These are regression obligations rather than acceptance of the open items:

- Cab command/throttle delivery uses `QueuedCommandSender` in production.
- Relative accessory sliders and AMC2 delivery use background senders.
- LCS configuration delivery and record deletion have worker completion paths.
- Network sampling and haptic capability/output run outside Qt's event loop.
- Image decoding/preparation is asynchronous; G08 covers the preceding lookup.
- Worker shutdown paths must remain best effort and must not join the GUI.

A worker's result handler must still keep GUI-side model application bounded;
background computation does not by itself close G06 or G07.

## Required closure and acceptance records

For a verified fix, record the risk ID, implementation commit, affected paths,
passing tests, and physical-device evidence when performance depends on the
platform. Mark a grouped risk only partially addressed if some listed paths
still run synchronously.

Explicit acceptance must record:

- The risk ID and exact remaining behavior being accepted.
- David's decision and date, with a reference to the approving instruction.
- The reason, affected platforms, operating conditions, and known bound.
- User-visible consequences and any mitigation.
- Conditions that require reopening the decision.

G10 has the explicit acceptance of its current dormant exposure recorded
above; G11 has explicit startup-only acceptance. Neither acceptance covers new
blocking work during normal interaction. Do not infer acceptance from a passing
unit suite, the existence of a worker elsewhere, or a decision to defer work.

## Change record

| Date | Commit or state | Change |
| --- | --- | --- |
| December 8, 2026 | Audit baseline `36d2f6525` | Eleven remaining risks recorded; none accepted. |
| December 8, 2026 | Route feedback revision containing this entry | G01 fixed and verified; G02 through G11 remain open, with no acceptance decisions. |
| December 8, 2026 | Sensor GUI cleanup revision | Production IR selection queued; G03 remains partially open. David requested implementation of G02–G09 after the GUI cleanup push; G10/G11 require discussion and are not accepted. |
| December 8, 2026 | Background snapshot revision | G09 passes controlled blocked-work verification. G06/G07 partially addressed; their remaining paths and G02–G08 stay open. G10/G11 await discussion. |
| December 8, 2026 | Emergency-delivery revision | G02 fixed and verified across scopes/platforms; ordinary ordering and normal button processing preserved. G03–G08 remain open or partially addressed; G10/G11 await discussion. |
| December 8, 2026 | Accessory-delivery revision | G03 fixed and verified, including delivery-aware relay confirmation and nonblocking held-output cleanup. G04–G08 remain open or partially addressed; G10/G11 await discussion. |
| December 8, 2026 | Layout-delivery revision | G05 fixed and verified for layout power, generic accessory, and Launch Pad actions/timers. G04 and G06–G08 remain open or partially addressed. |
| December 8, 2026 | Record-transaction revision | G04 delivery isolated and verified, with captured drafts, queued completion, and retryable failures. G06–G08 remain open or partially addressed; G10/G11 await discussion. |
| December 8, 2026 | Asset-discovery revision | G08 fixed and verified for source lookup, product metadata, icons, path/stat, and revision-aware cache refresh. G06/G07 remain partially addressed; G10/G11 await discussion. |
| December 8, 2026 | State-retirement milestone | G07 watcher/subscription cleanup and notifier-to-Qt delivery fixed and verified. Remaining read-side G06/G07 paths remain open. |
| December 8, 2026 | Artwork-notification milestone | G06 icon arrivals no longer rebuild cab action models or cancel in-progress presses; verified with real pointer input. Remaining G06/G07 read/projection paths are open. |
| December 8, 2026 | Layout capture milestone | G06/G07 layout power/base capture and power-request validation moved to workers and verified. Accessory operating views, other live properties/drafts, and sustained application costs remain open. |
| December 9, 2026 | Final live-capture revision | G06/G07 closed for production Qt paths after incremental capture, continuous-publication, availability-scan, ownership-expiration and notification fixes. G02–G09 implementation is complete; G09 physical confirmation remains a manual follow-up. G10/G11 remain open for discussion. |
| December 9, 2026 | Explicit startup acceptance | David accepted G11 startup delays and directed that they not be fixed. G10 has no current built-in GUI caller; its decision was pending at this point. |
| December 9, 2026 | Explicit dormant-API acceptance | David accepted G10's existing unused exposure, directed that the method remain, and requested a GUI-thread delay warning in its body. Future GUI-thread use requires review. |
