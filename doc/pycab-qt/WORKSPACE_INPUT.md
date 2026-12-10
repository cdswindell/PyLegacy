# Public workspace input API

The Qt workspace exposes a device-neutral input boundary for Steam Deck routing
and future handheld adapters. Device discovery and profile interpretation remain
outside this API. Version 1 is implemented by `WorkspaceInput.qml` and consumed
through `workspace_input.WorkspaceInput`.

## Attachment and snapshots

Each `CabWorkspace` exposes `inputBridge`, a Qt object with `apiVersion: 1`.
Adapters attach to that property directly; they do not inspect visual children,
private QML IDs, or component contexts. An incompatible workspace is rejected.
An unattached or unavailable workspace reports blocked input. Global emergency
halt remains independent of the workspace snapshot.

`snapshot()` returns structured presentation values, converted once from QML
into a Python dictionary. It performs no transport, filesystem access, or live
component-state lookup. Its fields are:

| Field | Meaning |
| --- | --- |
| `scope`, `catalog`, `row` | Current scope, roster visibility, and highlighted row |
| `blocked` | An editor or overlay currently consumes operating input |
| `chooser`, `lcs` | Active Info choice list or LCS configurator |
| `routePicker`, `routeBuilder`, `routeList` | Current Route editing context |
| `manage`, `manageScroll` | Admin visibility and its scroll destination |
| `accessory`, `accessoryAnalog` | Selected accessory and visible analog-control description |
| `rosterStride` | Visible row height plus spacing, for continuous roster scrolling |

Use `operation()` around one routing decision. Nested helpers reuse the same
detached snapshot. Every named workspace action invalidates that cache, so the
next decision observes navigation or an opened editor. A subsequent input event
or timer tick starts with a fresh snapshot. Poll-token calculation reads each
pane once. Pane caches, navigation, drafts, and selection remain independent.

## Named actions

The bridge delegates to the workspace's existing guarded navigation and control
paths. Arguments are passed as values; adapters do not generate JavaScript.

| Area | Methods |
| --- | --- |
| Popups | `closePopup()` |
| Info choices | `moveChooser(delta)`, `selectChooser()`, `cancelChooser()` |
| LCS configurator | `moveLcs(delta)`, `markLcs()`, `revertLcs()`, `advanceLcs()`, `backLcs()`, `scrollLcs(pixels)` |
| Route Builder | `editRoute(action, delta)`, `scrollRoute(pixels)` |
| Route picker | `moveRoutePicker(delta)`, `addRoutePicker()`, `clearRoutePicker()`, `cancelRoutePicker()` |
| Rosters | `toggleRosterOptions()`, `toggleRoster()`, `hideRoster()`, `navigateRoster(delta, edge)`, `selectRoster()`, `editRoster()` |
| Admin | `scrollAdmin(pixels)` |
| Accessory analog controls | `moveAnalog(step)`, `analogDirection()`, `releaseAnalog()` |
| Relay feedback | `clearMomentary(key)`, `previewMomentary(key, active)` |
| Sensor tracks | `stepSensor(delta)`, `selectSensor()`, `revertSensor()` |
| Accessory navigation | `accessoryBack()` |

`navigateRoster` uses `edge = -1` for the beginning, `1` for the end, or `0` for
ordinary movement. Existing profile-defined context precedence, command
controllers, release ownership, and emergency-stop behavior remain authoritative.
The boundary does not add device-specific button assignments.

## Diagnostic compatibility

`QtDeckPane.evaluate()` remains available for existing native tests and trusted
local diagnostics. It calls `CabWorkspace.inspectInput()` in the workspace's own
context. It is outside the versioned input API and is never used for production
routing. New adapters should use structured snapshots and named actions.

## Verification

`tests/ui/test_qt_workspace_input.py` covers snapshot counts, invalidation after
navigation, missing APIs, independent panes, default/custom bindings, global
halt, and native QML value conversion. Existing Deck workspace, button,
panel-navigation, and Route Builder scenarios verify integration with the real
workspace. These checks do not substitute for physical handheld acceptance.


State-value popups expose their shared draft slider through `PanePopupScope.sliderControl`. The workspace snapshot reports `stateSlider` only for the active, enabled top popup. `adjustPopup(direction, repeatInterval)` moves that draft through the named input API. The `ui.state_slider.adjust` selectors in the same controller JSON choose the axis; the bundled profile uses the pane's horizontal stick. Save/Cancel retain the inherited popup bindings. Covered/closed panels stop controller stepping, and no state command is submitted until the appropriate action is accepted.
