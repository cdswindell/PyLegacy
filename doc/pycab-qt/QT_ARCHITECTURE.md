# Qt architecture: PyCab and PyControls

Implementation reference for users and developers. Reviewed December 10, 2026, against `qt-ui-rearchitecture` at `84ea00804`. This describes the running design; repository extraction and future packaging are covered separately in [MIGRATION_HANDOFF.md](MIGRATION_HANDOFF.md).

## 1. What was redesigned

PyCab is the cab application: select an engine or train, operate it, and move among Engine, Train, Switch, Route, and Accessory scopes. PyControls is the layout application: choose panels for track power, switches, routes, accessories, motors, administration, and the Launch Pad. Both now use **Qt Quick/QML for presentation and Python/PySide6 controllers for behavior**, backed by the existing PyTrain runtime.

QML describes the visible controls, their geometry, gestures, and bindings. PySide6 exposes Python objects to QML through properties, signals, and slots. A property supplies a value, a signal announces a change, and a slot is an operation the interface can invoke. Protocol encoding, the railroad state model, network connections, and Base 3 communication remain in PyTrain.

The applications share domain controllers and interaction components. PyControls is a different composition of those components, rather than a second implementation of accessory, switch, or route operation. A Steam Deck cab likewise uses two instances of the cab workspace inside one application, rather than running two separate applications.

For operating instructions and screenshots, use the [PyCab manual](README.md) and [PyControls guide](../qt-layout-controller.md). This document explains their internals.

## 2. Design rules

The implementation follows these rules:

- **One runtime and one Qt event loop.** The GUI joins PyTrain's lifecycle and state store; it does not start a runtime or connection for every screen.
- **PyTrain owns railroad state.** GUI snapshots, drafts, selection, and pending-request feedback have separate purposes. An optimistic visual indication is not a new authoritative device state.
- **Keep interactive work short.** Runtime state locks, request preparation, network waits, metadata lookup, and record transactions normally run away from the GUI thread.
- **Share data without sharing navigation.** Panes can share an engine catalog while retaining independent targets, scopes, filters, drafts, and scroll positions.
- **Capture intent and retain its identity.** A delayed command must operate the target selected when it was requested, or be rejected if that record has disappeared or been replaced.
- **Treat releases and All Stop as lifecycle events.** Hiding, switching, canceling, or destroying a control must not leave a held operation running.
- **Resolve capabilities from equipment and protocol.** Product artwork must not decide whether a target supports a throttle, brake, horn, or operating key.
- **Preserve platform-specific usability.** Shared behavior does not require identical geometry on a portrait Pi and a two-pane Deck.

These are engineering rules for the local application. They do not make transport delivery instantaneous or turn the Base 3 protocol into a distributed transaction system.

## 3. Layers and package boundaries

```mermaid
flowchart TB
    Operator[Touch, mouse, keyboard, controller]
    Views[Qt Quick views and shared QML controls]
    Controllers[Python presentation controllers]
    Work[Snapshot readers, command intents, record transactions]
    Core[PyTrain runtime, state store, protocol and transport]
    Railroad[PyTrain server, Base 3 and layout devices]
    Operator --> Views
    Operator --> Controllers
    Views <--> Controllers
    Controllers <--> Work
    Work <--> Core
    Core <--> Railroad
```

| Layer | Main location | Responsibility |
| --- | --- | --- |
| Shared presentation vocabulary | [`src/pytrain_ui`](../../src/pytrain_ui) | `contracts.py`, `profiles.py`, `actions.py`, `panels.py`, `capabilities.py`, and `input.py` define view values, capabilities, actions, panel contents, and input behavior. |
| PyTrain adapters | [`adapters`](../../src/pytrain_ui/adapters) | Translate live state into presentation values and semantic operations into protocol requests. |
| Qt application and controllers | [`qt`](../../src/pytrain_ui/qt) | Application composition, QObject interfaces, asynchronous work, navigation adapters, and lifecycle ownership. |
| Qt views and controls | [`qt/qml`](../../src/pytrain_ui/qt/qml) | Hosts, workspaces, rosters, editors, operating panels, keys, sliders, and feedback. |
| Existing PyTrain core | [`src/pytrain`](../../src/pytrain) | Runtime startup/shutdown, component state, discovery, subscriptions, protocol encoding, communication, and Base 3 database handling. |

The separation is useful but is not yet a complete package extraction. `pytrain_ui` still imports shared definitions, controller profiles, images, and accessory metadata from parts of `pytrain.gui`. Reusing these Python modules does not mean constructing a Tk application. Moving neutral definitions out of that namespace, making the core distribution truly independent of GPIO/Tk, and publishing `pycab-qt` are migration tasks.

## 4. Entry points and runtime lifecycle

The installed entry points are declared in [`pyproject.toml`](../../pyproject.toml):

| Entry | Behavior |
| --- | --- |
| `pycab` | Uses [`launcher.py`](../../src/pytrain_ui/launcher.py) to prefer Qt when PySide6 is available; preserves explicit legacy selection. |
| `pycab-qt` | Enters [`qt/pycab.py`](../../src/pytrain_ui/qt/pycab.py) directly. |
| `pycab-legacy` | Enters the retained GuiZero/Tk cab. |
| `pycontrols` / `pycontrols-qt` | Enters [`qt/pycontrols.py`](../../src/pytrain_ui/qt/pycontrols.py), which supplies layout-host defaults to the common Qt launcher. |
| `QtCabGui` / `QtControlsGui` | Python interfaces for starting a GUI from an existing PyTrain buttons file. |

The standalone launcher uses PyTrain's existing `CommandBase` lifecycle, waits for initial synchronization, and then starts the requested Qt host. On exit it shuts down its PyTrain runtime and, when requested, lets that runtime perform its pending Admin lifecycle action.

Buttons-file startup uses [`QtCabGui`](../../src/pytrain_ui/qt/gui.py) or [`QtControlsGui`](../../src/pytrain_ui/qt/controls_gui.py). Constructing the object registers startup and close callbacks with the current runtime. After the buttons script finishes, PyTrain runs the GUI on the Python main thread. There is no second PyTrain instance hidden inside the GUI.

```python
from pytrain_ui.qt import QtCabGui, QtControlsGui

# Choose one startup GUI per runtime:
cab = QtCabGui(deck=True)
# Or: controls = QtControlsGui(screens=2, width=1600, height=480)
```

`QtCabGui.selection` is an atomic `CabSelection(scope, tmcc_id, revision)`. Subscribers receive committed selection changes on the UI thread and must return promptly. A worker can use `wait_for_selection_change()` instead. Selection is distinct from ordinary speed/state feedback; `active_state` looks up an existing record without creating one. In Deck mode the public selection follows the focused pane. Train Link can report a selected car while the main throttle remains assigned to its train.

## 5. Application composition and ownership

[`app.py`](../../src/pytrain_ui/qt/app.py) is the composition root. It constructs the application, controllers, state bridge, command senders, preferences, assets, and QML engine. The Qt Quick Basic style supports the custom visual controls consistently across platforms.

Three QML hosts select the presentation:

| Host | Use |
| --- | --- |
| [`Main.qml`](../../src/pytrain_ui/qt/qml/Main.qml) | Single cab, including desktop device previews. |
| [`SteamDeckMain.qml`](../../src/pytrain_ui/qt/qml/SteamDeckMain.qml) | One 1280 × 800 Deck window with two independent cab workspaces. |
| [`LayoutMain.qml`](../../src/pytrain_ui/qt/qml/LayoutMain.qml) | PyControls, with one or more configured layout panes. |

The application owns one engine/train catalog and one scope-state notification bridge. It supplies a controller bundle for each pane, including cab, active selection, Train Link, accessories, Switch operations, Route operations, Info, LCS, and Admin controllers. PyControls adds a `LayoutController` for each configured pane. These are application-created controllers; opening a QML tab does not construct a new PyTrain runtime.

The catalog contains reusable presentation data. Each workspace owns its search, sort, category, highlighted row, active scope, editor navigation, and current operating target. Sharing the catalog therefore reduces duplicate captures without making a selection in one pane select the other pane's engine.

## 6. State feedback: from a packet to a painted control

The state-update path separates **invalidation**, **capture**, and **presentation**:

1. PyTrain decodes command/PDI traffic and updates component state.
2. The core [`StateChangeHub`](../../src/pytrain/db/state_changes.py) publishes scoped change identifiers.
3. [`QtStateChangeBridge`](../../src/pytrain_ui/qt/state_change_bridge.py) waits on a subscription in a background thread and queues a wakeup to Qt. It coalesces identifiers until the GUI drains them.
4. Controllers decide whether those identifiers affect their data and schedule capture.
5. Snapshot workers read the required records, take needed state locks, and produce detached values.
6. The owner-thread completion updates QObject properties or models and emits the appropriate signals. QML bindings repaint the affected controls.

An invalidation identifies what may have changed; it is not itself a full copy of the database. This lets the GUI avoid a StateWatcher for every roster row and avoids full model reconstruction for every operating packet.

[`SnapshotLoader`](../../src/pytrain_ui/qt/snapshot_loader.py) keeps one read in flight and coalesces additional invalidations into a follow-up. Its normal debounce is 30 ms. Readers that must avoid stale draft/target results can suppress invalidated captures; live readers can publish completed intermediate captures so continuous feedback does not starve the display. Closing a loader discards late results without joining a reader that may be blocked on a state lock.

[`state_snapshot.py`](../../src/pytrain_ui/qt/state_snapshot.py) detaches Core records and nested data under the relevant locks. [`CabStateCache`](../../src/pytrain_ui/qt/cab_snapshot.py) materializes computed cab properties, including ramp and train-head information. Catalog, accessory, LCS, Info, and working-set readers capture the data appropriate to those domains. A detached value can still contain a live identity token for worker-side validation; QML must not dereference that token as live railroad state.

Use the most specific available command/state subscriptions where a controller needs direct feedback, such as a selected target, a held operation, or LCS configuration readback. The common state bridge does not remove every specialized watcher.

## 7. Thread and work ownership

| Execution context | Work it owns | Work it must avoid |
| --- | --- | --- |
| Qt main thread | QML objects, property/model publication, navigation, gesture state, timers, capturing an operator's intended target/value | Waiting for transport acknowledgments, long Core locks, filesystem scans, or worker completion |
| State subscription thread | Waiting for and announcing coalesced invalidations | Editing QML or rebuilding visual objects |
| Snapshot workers | Detached state reads, computed values, registry/catalog capture, relevant lock acquisition | Mutating Qt-owned properties or using a QObject getter as a live database reader |
| [`BackgroundTasks`](../../src/pytrain_ui/qt/background_tasks.py) | Ordered record/configuration transactions and result/error capture | Calling QML completion handlers directly from its worker |
| Command workers | Protocol preparation and delivery, ordinary ordering, target-specific throttle work, emergency delivery | Making GUI input wait for network work |
| Asset/network/haptic helpers | Metadata and file lookup, network status polling, output-device discovery and feedback | Becoming part of the train-command timing path |

Generations, captured identities, and close flags protect against late results. A result for a previous engine or a closed editor cannot replace the newly selected target or resurrect the old panel.

Two exceptions are consciously accepted: the dormant synchronous Admin interface-enumeration getter (G10), and pre-event-loop startup probes/captures (G11). Their acceptance is recorded in [GUI_THREAD_RISKS.md](GUI_THREAD_RISKS.md). It does not authorize moving new steady-state reads onto the GUI thread.

## 8. Semantic commands and transport

QML requests an operation such as `setSpeed`, `operateSwitch`, or `saveRouteBuilder`. Python resolves its semantics; QML does not construct protocol byte strings.

For cabs, [`QueuedCabCommands`](../../src/pytrain_ui/qt/cab_commands.py) exposes capability calculations over captured presentation state and turns mutations into `CabIntent` or `CabThrottleIntent`. An intent retains scope, address, expected record identity, method, and arguments. On a delivery worker, it resolves the current live record, rejects deletion/replacement, constructs the adapter and protocol request, and sends through cancellation checks.

[`PyTrainCabCommandAdapter`](../../src/pytrain_ui/adapters/commands.py) selects the correct TMCC1, TMCC2, sequence, or PDI operation for that target. Request creation is part of worker work because it can consult state and ramp metadata. Other domain controllers use their corresponding captured deliveries or transaction workers.

[`QueuedCommandSender`](../../src/pytrain_ui/qt/command_sender.py) supplies:

- FIFO delivery for ordinary accepted requests within that sender.
- Replaceable Deck absolute-throttle intent keyed by target, with separate target workers so one blocked target need not block the other.
- Per-target throttle cancellation and a shared application delivery generation.
- A separate emergency path for recognized Halt requests.
- Nonblocking shutdown and retained cleanup work for held outputs.

Ordering is defined within these lanes, not as a total order across every worker. Touch/keyboard hold repetition is also distinct from the protocol repeat count on an individual request.

For example, a speed request made while the left Deck pane controls Engine 43 captures Engine 43 as its target. Selecting Engine 55 before that request is delivered does not retarget it to 55. The worker either delivers the captured request to the still-valid Engine 43 or rejects it if canceled/replaced. Feedback for 43 can update the shared railroad state while the pane continues to display 55; target-generation checks prevent late callbacks from switching the display back. Requested speed and reported speed remain distinct while Core performs the ramp.


## 9. All Stop, cancellation, and shutdown

All application senders join the [`EmergencyStopController`](../../src/pytrain_ui/qt/emergency_stop.py)'s `CommandDeliveryGroup`. All Stop advances the shared generation, bypasses blocked ordinary delivery through the emergency lane, and tells input/controller layers to cancel active gestures and throttle intent. Previously queued ordinary work becomes stale across the group, including pending horn/lights and other non-motion requests, as explicitly requested by the operator.

A fence is checked again after expensive preparation and before deferred sends. Cancellation cannot retract a packet already delivered to transport or undo work performed by another node. The UI's guarantee is to reject stale local work at the boundaries it controls and permit deliberate new input afterward.

Deck popups use [`PanePopupScope.qml`](../../src/pytrain_ui/qt/qml/PanePopupScope.qml) and shared emergency geometry so the originating page's All Stop remains visible and usable. Manage PyTrain replaces its page and supplies its own emergency header. A disabled editor or roster must not disable the visible emergency key.

Application teardown stops subscriptions and input, saves session preferences, disposes QML while its context controllers still exist, and closes controllers/resources with best-effort error handling. Cleanup continues after ordinary failures. [`retirement.py`](../../src/pytrain_ui/qt/retirement.py) retires subscriptions outside Qt and retains failed ownership for retry. Workers are not joined on an interactive close path merely to wait for a blocked network or state operation. Python `KeyboardInterrupt` and `SystemExit` are not ordinary cleanup failures to suppress.

## 10. Capability-driven operating controls

[`EngineControlProfile`](../../src/pytrain_ui/profiles.py) resolves protocol generation, equipment traits, throttle support, momentum/brake/horn support, and available analog modes. [`actions.py`](../../src/pytrain_ui/actions.py), [`equipment_actions.py`](../../src/pytrain_ui/equipment_actions.py), and [`panels.py`](../../src/pytrain_ui/panels.py) describe operating keys and nested command panels.

This separates three questions:

1. What kind of equipment is selected, such as steam, diesel, passenger car, crane, or accessory-style engine?
2. What can its protocol/control type actually do?
3. How should those supported operations appear on this display?

The common `CabView.qml` presents Controls, Speed/Vol, and Info as applicable. The same descriptions support different key arrangements while preserving command semantics. Product metadata and artwork improve identification; they do not silently grant a protocol capability. Train equipment traits can fall back to the train's own type while its head engine is unavailable.

## 11. Inputs, common controls, and handheld routing

Pointer and keyboard interactions share a press/release/cancel lifecycle in [`FunctionButton.qml`](../../src/pytrain_ui/qt/qml/FunctionButton.qml). [`ControlTapHandler.qml`](../../src/pytrain_ui/qt/qml/ControlTapHandler.qml) and [`DoubleTapWindow.qml`](../../src/pytrain_ui/qt/qml/DoubleTapWindow.qml) group completed taps by control and elapsed time, cancel on drags, and keep nested action buttons out of row-body gestures. Hold visuals do not change the control's layout.

The Deck path is:

```mermaid
flowchart LR
    Hardware[SDL/controller input and raw trackpad input] --> Provider[SteamDeckInputProvider]
    Provider --> Routing[Profile-driven semantic routing]
    Routing --> Adapter[QtDeckPane / WorkspaceInput]
    Adapter --> Bridge[QML inputBridge API v1]
    Bridge --> Context[Focused roster, editor, popup or cab]
    Context --> Commands[Semantic controller operations]
```

The reusable provider, profile parser, and router currently live in [`pytrain/gui/controller`](../../src/pytrain/gui/controller), including `steam_deck_input.py`, `ui_bindings.py`, and the default JSON profile. [`deck.py`](../../src/pytrain_ui/qt/deck.py) adapts them to Qt. Physical assignments and context overrides come from that configurable profile; Help uses the resolved bindings rather than a separate hard-coded chart.

[`WorkspaceInput`](../../src/pytrain_ui/qt/workspace_input.py) attaches to a public QML `inputBridge` with API version 1. It uses named actions and a detached context snapshot, cached for one routing operation. It does not find child widgets or traverse private QML component contexts to decide behavior. An inspection hook remains for diagnostics and native tests. This boundary is the starting point for another handheld adapter; the new device need not impersonate Deck hardware or duplicate QML routing logic.

Routing observes the focused pane and the current modal context. A held input retains release ownership even if its originating panel changes. Roster focus is limited to visible items in the selected category so a face key does not operate a hidden row. Help, route editing, LCS configuration, keyboards, and state-value panels supply their own context actions. The complete binding contract remains in [WORKSPACE_INPUT.md](WORKSPACE_INPUT.md), [BUTTON_INPUT.md](BUTTON_INPUT.md), and the [controller verification plan](STEAM_DECK_CONTROLLER_TEST_PLAN.md).

## 12. Sliders and relative throttles

[`SliderInteraction.qml`](../../src/pytrain_ui/qt/qml/SliderInteraction.qml) provides the common pointer interaction underneath vertical, accessory, and state-value sliders. The visual controls retain their appropriate orientation, labeled grip, range, quantization, and commit policy.

These policies are deliberately different:

| Control | Meaning and release behavior |
| --- | --- |
| Absolute engine throttle | A requested speed destination; Core ramp/delivery behavior remains authoritative. |
| CAB-1/accessory/fluid-boom relative throttle | A signed relative request, generally −5 through +5. Nonzero held input repeats until release; release returns the display to center and stops repetition without transmitting a Relative Speed 0 command. |
| Secondary horn/momentum/brake control | A capability-selected operating level, with its domain's existing send behavior. |
| State-value editor | A draft absolute value; only its explicit accept/choice action applies it. Closing/canceling leaves the draft unapplied. |
| AMC2 channel slider | A motor/lamp output level with power/remembered-level semantics. |

Step buttons, trough presses, drags, keyboard holds, and controller input must preserve the same policy for a given relative throttle. Feedback about a relative request updates the live value rather than rebuilding the roster or moving its selection. Shared interaction code is not permission to turn a spring-return control into an absolute control.

## 13. Rosters and working sets

The main roster controllers are [`EngineCatalogController`](../../src/pytrain_ui/qt/catalog_controller.py), [`AccessoryCatalogController`](../../src/pytrain_ui/qt/accessory_controller.py), and [`OpsController`](../../src/pytrain_ui/qt/ops_controller.py) for Switch and Route scopes. They expose presentation rows to shared QML roster components and domain-specific row delegates.

The Engine/Train catalog is captured once per application. Filtering, sorting, and selection remain per workspace. Rows are reconciled by stable identity, preserving scroll and highlight during feedback. Scrollbar gutters are reserved only when needed. Shared components provide stacked ID badges, search/sort, type/state tabs, Options, Edit keys, and row-size preferences. Small rows preserve density; Large Switch/Route/Accessory rows emphasize names and move actions below them. Large titles wrap where appropriate; ASC2 uses its approved marquee treatment.

The active-target working set is a different model from the catalog. [`SelectedEngineController`](../../src/pytrain_ui/qt/selection_controller.py) combines selected and active equipment with dismissal/identity rules. Shutdown removes an engine from active tiles. Engine scope does not show active trains. Train scope shows linked operating cars followed by other active trains, without importing every unrelated active engine.

[`TrainLinkController`](../../src/pytrain_ui/qt/train_link_controller.py) observes train membership and owns the optional selected car cab. This permits train-controlled speed/state controls and car-specific supported operations without changing the train throttle's target. Membership and head-engine changes invalidate the relevant captured views. This is not the proposed server-wide discovery of arbitrary external consist-edit transactions; that remains separate work.

Route activation immediately records a pending request and pulses the roster row until feedback reports Aligned or its ten-second deadline expires. The visual request acknowledgment does not claim that alignment succeeded or retry the route indefinitely.

## 14. Accessory families and LCS configuration

The accessory catalog presents several different backing models through one roster:

| Family | Reused implementation and behavior |
| --- | --- |
| TMCC accessories | Auxiliary commands and editable Base identity; Edit opens Info. |
| Configured operating accessories | Shared registry/configuration definitions drive operations, gates, state summaries, images, and relative controls. |
| BPC2 power districts | Port-aware power rows and On/Off operations. |
| ASC2 outputs | On/Off/Hold, relay and uncoupler behavior, port associations, and release ownership. |
| AMC2 | Independent motor/lamp channels, remembered output levels, power, synchronization, and Info/configuration. |
| IR Sensor Track | Sequence choices, explicit apply/cancel semantics, live reporting, and configuration. |

Configured accessories reuse metadata from the existing registry rather than constructing legacy accessory GUI classes. [`accessory_contracts.py`](../../src/pytrain_ui/accessory_contracts.py) and accessory snapshots separate descriptions/live values from view layout. Held relay feedback can show an optimistic On state and depressed Hold while the press owns the operation; delivery/feedback and release still govern the real output.

[`LcsConfigController`](../../src/pytrain_ui/qt/lcs_controller.py) and [`lcs_snapshot.py`](../../src/pytrain_ui/qt/lcs_snapshot.py) adapt the existing device registry and address mapping. The device-manager workflow chooses a module, edits mode/address/options, computes assignments/conflicts, shows programming instructions, queues configuration, and waits for readback/status. A selected secondary-port row opens the configuration of its backing module; it is not treated as a separate board.

The Qt LCS configurator is implemented. A graphical editor for the configured Operating Accessory JSON definitions is a distinct future tool.

## 15. Editing, drafts, and external conflicts

[`StateInfoController`](../../src/pytrain_ui/qt/state_info_controller.py) provides fixed Info models and record actions; `OpsController` owns Switch identity editing and Route Builder drafts. Shared Core helpers such as [`route_draft.py`](../../src/pytrain/gui/controller/route_draft.py) provide route-element rules, instead of encoding a second route model in QML.

[`EditBaseline`](../../src/pytrain_ui/qt/edit_baseline.py) captures the expected record identity and editable values. Snapshots compare subsequent external values with that baseline. Externally modified fields turn red, and conflicting Save/Clear operations are disabled. Reload replaces the draft; Keep Editing retains it without permitting an overwrite. A deleted/replaced record requires reopening. Ordinary speed, direction, smoke, and other operating feedback are excluded from editable-field conflicts. Routes additionally compare element identity/order and turnout orientation.

Transactions capture the draft and baseline, run validation/request preparation away from Qt, and validate record identity and editable values before delivery. Expected own echoes are recognized so the application's successful write does not immediately conflict with itself. Busy/error/completion state is published on the owner thread, and closing a panel does not allow a late result to reopen it.

This is optimistic conflict protection, not a server-side compare-and-swap or cross-client record lock. Protocol-level races beyond the local validation/delivery boundary remain outside that guarantee.

## 16. PyControls composition

PyControls uses the same application builder and controller bundle with [`LayoutController`](../../src/pytrain_ui/qt/layout_controller.py), [`LayoutPane.qml`](../../src/pytrain_ui/qt/qml/LayoutPane.qml), and [`LayoutTiles.qml`](../../src/pytrain_ui/qt/qml/LayoutTiles.qml). The layout controller adapts existing controller data into panel rows/details and supplies power/Launch Pad-specific integration.

[`layout_config.py`](../../src/pytrain_ui/qt/layout_config.py) defines these panel keys:

| Key | Panel |
| --- | --- |
| `power` | Track Power |
| `switches` | Switches |
| `routes` | Routes |
| `accessories` | Accessories |
| `motors` | Motor Control |
| `operating` | Operating Accessories |
| `admin` | Manage PyTrain |
| `launch` | Launch Pad |

Repeated `-panels` arguments configure independent pane menus. `-first-screen` selects the first pane's startup choice. `-scale-by` scales controls; it does not change the display resolution. The roster Columns preference is shared among layout panes and constrained by available width. These layout panes are not the Deck's two cab workspaces and do not automatically acquire its handheld router.

Track Power combines eligible state-backed power districts and explicitly identified operating-accessory power operations. Selection and live feedback continue through the backing controller rather than guessing that every configured operation sharing an address is a power switch. Motor/operating/Info/Admin content reuses the corresponding Qt components. [`LaunchPadController`](../../src/pytrain_ui/qt/launch_controller.py) supplies command feedback, sequence/countdown status, and timed controls without a legacy Launch Pad window.

The detailed launch flags, panel behavior, scaling rules, and buttons-file examples remain in the [PyControls guide](../qt-layout-controller.md).

## 17. Assets, network information, and haptics

[`AssetCache`](../../src/pytrain_ui/qt/asset_cache.py) schedules source/path/product lookup and caches by identity/revision. [`ArtworkLoader`](../../src/pytrain_ui/qt/artwork.py) handles engine artwork and conservative whitespace trimming. QML image getters use cached results/placeholders rather than synchronously scanning files. Shared action icons and QML are package resources, so an installed wheel must include them.

[`NetworkMonitor`](../../src/pytrain_ui/qt/network_monitor.py) captures network/interface/Wi-Fi information away from the GUI thread and publishes a network card model. Admin status capture similarly uses background snapshots. These status views are consumers of the runtime, not separate connection managers.

[`HapticFeedback`](../../src/pytrain_ui/qt/haptics.py) is optional local output. Shared controls request button pulses or quantized level feedback; sliders/trackpads can request increasing gain. An output helper process handles device discovery and feedback, using native Deck HID effects where available and applicable platform/SDL fallback paths. The input provider still owns input; haptic output does not route controls or send train commands. Requests are bounded/aged so a backlog does not produce delayed clicks after the operator has moved on. Hardware capability and the saved enable preference govern availability. See [HAPTICS.md](HAPTICS.md) for diagnostics and backend details.

## 18. Persistence and configuration ownership

| Information | Authority/storage |
| --- | --- |
| Device identity, route elements, LCS configuration, supported railroad settings | PyTrain/Core state and the appropriate Base 3/device operations and readback |
| Handheld assignments | Existing configurable JSON profile and shared profile loader |
| Configured operating-accessory definitions | Existing accessory configuration/registry files |
| Startup GUI, pane choices, dimensions, launch options | CLI or buttons-file configuration; `make_gui` generates supported launch configurations |
| Small/Large roster rows, button haptics, PyControls columns, remembered cab selections | Local Qt `QSettings` |
| Search/filter/scroll position and unsaved draft | Workspace/controller state for the running application unless explicitly persisted |

On Linux the Qt settings file is `~/.config/PyTrain/PyTrain.conf`; the current Flatpak namespace places it at `~/.var/app/io.github.cdswindell.PyCab/config/PyTrain/PyTrain.conf`. macOS uses Qt's native settings backend. Logical keys are:

- `cab/button_haptics`, `cab/row_height`, and `controls/tile_columns`.
- `cab/last_engine_id` and `cab/last_engine_bt` for single-pane restoration and the initial Deck fallback.
- `cab/deck/left/` and `cab/deck/right/`, each containing `scope`, `cab_scope`, `last_engine_id`, `last_engine_bt`, and `last_train_id`.

Each Deck pane restores its own Engine, Train, and visible scope. Bluetooth identity supports engine renumbering. Missing targets open their roster rather than recreating a removed record. Explicit startup targets override restoration. Live speed updates do not repeatedly write session preferences.

Momentum is not a Qt preference. For the Legacy Momentum editor, Base 3 `0x17` stores the adjustable Medium preset and `0x18` stores current momentum. Low/High update current alone; unchanged Medium copies the exact raw preset byte; changing the Medium level uses [`EngineData.set_momentum`](../../src/pytrain/db/comp_data.py) and its [`EngineState`](../../src/pytrain/db/engine_state.py) caller to prepare one two-byte write. Conversion remains in `comp_data.py`. The current 0–7/0–127 mapping was deliberately left unchanged after discussion. Obsolete local `medium_momentum` keys are ignored.

## 19. Administration, Update, and deployment limits

[`AdminController`](../../src/pytrain_ui/qt/admin_controller.py) presents versions, network status, database synchronization, logging/debugging, reload actions, and maintenance commands. Long actions and status capture do not own the GUI thread; Close can return while synchronization continues, and state notifications report progress.

Admin delegates runtime lifecycle changes to PyTrain. The native source/package Update path has documented working-directory, failure-reporting, and relaunch problems; [UPDATE_EVALUATION.md](UPDATE_EVALUATION.md) is an evaluation, not a completed repair. The external Flatpak wrapper's update/restart mechanism is a separate deployment concern. Its planned package cutover belongs to the migration handoff, not this runtime architecture.

This branch still retains Tk/GuiZero and existing launch paths. Repository separation, non-GPIO packaging, the Operating Accessory Configurator, and remaining external train-consist discovery work must not be described as already implemented merely because Qt has interfaces for related operations.

## 20. Testing and developer workflow

The test boundary follows the architectural boundary:

| Test group | What it establishes |
| --- | --- |
| Core/adapter/unit tests | Packet encoding, profiles, capabilities, drafts/conflicts, cancellation, identity handling, state snapshots, and preferences without operating layout hardware |
| Native Qt tests marked `qt_gui` | Real QML construction, geometry, input, modality, focus, scrolling, blocked-work responsiveness, and lifetime/teardown behavior |
| Physical Pi/Deck testing | Touch precision, haptic feel, hardware input/output, Gamescope/Flatpak permissions, platform plugins, real Base feedback, and deployment behavior |

[`tests/ui/native_deck_support.py`](../../tests/ui/native_deck_support.py) provides explicit setup, event waiting, visual lookup, isolated settings, and teardown for native subprocesses. Blocking a transport/state read in tests verifies that repainting, Close, All Stop, and the other pane remain responsive; a test that only checks a final return value does not establish that property.

Use the smallest affected native scenarios while developing. Before check-in, run the complete unit suite and repository-wide Ruff checks as required by [AGENTS.md](../../AGENTS.md). Inspect every new/modified test file with PyCharm, including warnings and weak warnings. Native tests normally run separately:

```sh
../bin/python -m pytest
../bin/python -m pytest -m qt_gui tests/ui/test_qt_session.py
../bin/python -m ruff check .
../bin/python -m ruff format --check .
```

At the reviewed implementation baseline, 11,714 unit tests passed with 35 skips; all 12 affected native scenarios for the session/momentum revision passed. These figures identify that revision's evidence, not a promise that every physical-device scenario or future change is validated.

### Adding or changing a feature

1. Decide its authority: local view state, a Core record, a device configuration, or a protocol operation.
2. Extend the shared action/profile/contract when appropriate; avoid another independent button-to-byte mapping.
3. Capture live values on a worker and publish detached data to Qt. Keep Core lookups out of frequently evaluated QML getters.
4. Capture the target/draft before queuing a mutation. Validate identity, edit conflicts, and cancellation at the relevant delivery boundaries.
5. Add QML using the shared press, slider, popup, roster, and feedback components. Preserve release on hide, disable, navigation, and destruction.
6. Verify the affected profiles, both pane independence and deliberate data sharing, held-input cancellation, late feedback, and cleanup.
7. Update the user manual or a focused subsystem contract when behavior changes; keep this document focused on current structure and invariants.

## 21. Related developer references

- [WORKSPACE_INPUT.md](WORKSPACE_INPUT.md): public input API and named workspace actions.
- [BUTTON_INPUT.md](BUTTON_INPUT.md): button lifecycles, controller profiles, and relative-step behavior.
- [CATALOG_AND_NATIVE_FIXTURES.md](CATALOG_AND_NATIVE_FIXTURES.md): catalog sharing and native fixture ownership.
- [GUI_THREAD_RISKS.md](GUI_THREAD_RISKS.md): completed isolation work and explicit G10/G11 acceptances.
- [HAPTICS.md](HAPTICS.md): output backends, gain behavior, and diagnostics.
- [STEAM_DECK_CONTROLLER_TEST_PLAN.md](STEAM_DECK_CONTROLLER_TEST_PLAN.md): hardware acceptance and binding coverage.
- [MIGRATION_HANDOFF.md](MIGRATION_HANDOFF.md): source integration, package extraction, and Flatpak cutover.
- [DOCUMENTATION_CLEANUP_REVIEW.md](DOCUMENTATION_CLEANUP_REVIEW.md): obsolete-document candidates and dependencies; no files were deleted by that review.
