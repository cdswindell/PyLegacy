# Shared button input and button inventory

`FunctionButton.qml` owns the input implementation used by engine, header,
editor, accessory, and scope keys. `CabButton.qml` inherits it and supplies only the
existing plain caption, face, dimensions, font, and padding. It has no separate
pointer handlers, keyboard handlers, gesture timers, or release bookkeeping.

This lets existing CabButton callers use FunctionButton input without changing
approved Pi/Mac/Deck geometry or rewriting each derived component. All Stop
keeps its shared overlay placement above popups. Its emergency delivery invalidates
pending ordinary requests across the application's cab, accessory, and LCS senders.
Active held controls cancel and require release/neutral before they rearm.

`DialogActionButton.qml` supplies the shared input skin for State Value, Speed Limit,
State Info, dialog choices, Bell/Horn options, touch-keyboard keys, and TMCC keypad
keys. Their existing geometry, fonts, native-style backgrounds, focus policy, and
release-within-bounds contract remain. These controls preserve their explicit
Return/Enter behavior rather than applying one keyboard policy to every editor.
The shared input lifecycle now completes momentary Hold on keyboard release as
well as pointer release; cancellation, hiding, disabling, and focus loss finish
the captured interaction too.

The shared implementation supports mouse/touch and Space/Return/Enter,
immediate press feedback and physical release, press- or release-activated
commands, repeating keys, deferred hold options, double taps grouped within
400 ms, hold-within-bounds gestures, and cancellation during scrolling,
hiding/disabling, or replacement of a control. The existing gesture settings
still determine when a particular key invokes its action. For example, Bell's
hold-for-options setting remains in use on supported equipment.

Scope keys also use FunctionButton, with immediate single actions on completed
release, a 400 ms double-tap window, and a 450 ms hold to open the keypad. Pressing
a different scope key cancels the previous key's pending double tap. The menu
title, editable cab state tiles, and layout action tiles also use FunctionButton.
Their content and appearance remain separate from their common input behavior.
Reset invokes normal RESET immediately, including its dependencies. Subsequent
100 ms hold repeats use RESET_ONLY for the selected TMCC1/TMCC2 engine or train,
so they skip dependency expansion. A new press starts with normal RESET again.
Reset is a direct FunctionButton. Its shared repeat flag selects the ordinary
`triggerAction("reset")` or `triggerAction("reset_only")` path used by other engine
actions. There is no dedicated Reset method in the Qt controller, command
adapter, or command-port contract. Physical controller Reset holds likewise use
RESET_ONLY after their initial RESET. Its upper-right repeat indicator uses the
shared ↻ decoration. Releasing, hiding, disabling, or dragging a repeating
button cancels further repeats.
RESET_ONLY uses the existing ignore_impacts flag on normal send(); dependency
expansion remains in the protocol layer. Ordinary Qt cab actions now use background
transport so a TCP acknowledgment cannot block the GUI. Pi/Mac preserve FIFO
delivery for every request, including ramps; Deck retains its existing throttle
coalescing. Feedback bursts are coalesced to the latest cab presentation, and
unchanged feedback does not notify QML. Action models and equipment controls
use configuration notifications, so speed/direction feedback does not replace
button delegates. Live gauges, capability changes, and preview retirement still
notify their bindings.

## Remaining gesture and native Qt controls

These are deliberate exceptions to the common action-button implementation:

| Control | Reason for separate handling |
| --- | --- |
| Roster rows, route elements/candidates, and selected-target cards | These are selectable list/card bodies. They coordinate scrolling, row selection, double-tap actions, and exclusion of nested action/dismiss keys. The nested action keys use FunctionButton. |
| Engine and accessory artwork | Double-tap/hold opens information; engine artwork also handles horizontal swipes. It is an image gesture surface without ordinary button activation. |
| Search/address fields and analog sliders | Taps open an editor or set a numeric position, alongside native text selection, editing, or dragging. |
| CabPageTab/RosterFilterTabs | Native Qt TabButton preserves TabBar membership, exclusive checked state, keyboard navigation, and tab accessibility. ControlTapHandler adds the roster scroll-to-top gesture. |
| Native checkboxes, switches, and their labels | Qt owns checked-state changes, focus, and accessibility; the label tap toggles its associated native control. |
| Device preview choices | Native exclusive checked buttons select a preview profile. |
| Remaining native field, menu, and search controls | These retain Qt AbstractButton activation, accessibility, and native text-field focus behavior. Backspace preserves text selection, cursor position, and hold-to-clear. The seven editor/keypad skins listed above already use DialogActionButton and share FunctionButton input. |
| Clear Record | Native DelayButton supplies a three-second destructive confirmation, progress, and latched checked state. That confirmation contract remains separate from ordinary action/repeat keys. |
| Steam Deck workspace containers | Their passive press observation selects the focused pane while allowing the actual child control to handle its own input. |

ControlTapHandler remains a reusable gesture helper for those surfaces, rather
than an alternative implementation of the ordinary action keys.

## Inventory before the shared-input refactor

There were **79 CabButton declarations across 29 QML files**, and **7 direct
FunctionButton declarations across 7 files**. These count source declarations,
not individual onscreen buttons: delegates and repeaters generate additional
keys at runtime. Derived components also reuse these declarations.

The seven original FunctionButton declarations are CabView's ActionTile
(including Bell, Smoke, Horn, and Front/Rear Coupler), AccessoryCabKeys,
AccessoryOperatingView, CommandPanelPopup, ManagePanel's PanelButton,
RosterSearchSortKey, and the SteamDeckMain help action.

The current source has **81 CabButton declarations across 34 QML files**,
**15 direct FunctionButton declarations across 13 files**, and **7 DialogActionButton
declarations across 7 files**. Derived components and repeaters generate their
runtime controls. CabButton and DialogActionButton each supply one FunctionButton
appearance wrapper. The table counts the remaining CabButton source declarations.

| QML file | Declarations | Uses |
| --- | ---: | --- |
| [AccessoryActionButton.qml](../../src/pytrain_ui/qt/qml/AccessoryActionButton.qml) | 1 | Accessory On/Off and momentary Hold keys. |
| [AccessoryCatalog.qml](../../src/pytrain_ui/qt/qml/AccessoryCatalog.qml) | 1 | Roster header actions. |
| [AccessoryDeviceControls.qml](../../src/pytrain_ui/qt/qml/AccessoryDeviceControls.qml) | 2 | Sensor sequence choices and operation keys. |
| [AccessoryLargeRosterRow.qml](../../src/pytrain_ui/qt/qml/AccessoryLargeRosterRow.qml) | 1 | Large accessory Open controls. |
| [AccessoryOperatingView.qml](../../src/pytrain_ui/qt/qml/AccessoryOperatingView.qml) | 3 | Back/navigation and accessory operation keys. |
| [AccessoryThrottle.qml](../../src/pytrain_ui/qt/qml/AccessoryThrottle.qml) | 1 | Relative-throttle direction control. |
| [AllStopButton.qml](../../src/pytrain_ui/qt/qml/AllStopButton.qml) | 1 | The shared All Stop key above popups. |
| [Amc2Controls.qml](../../src/pytrain_ui/qt/qml/Amc2Controls.qml) | 1 | AMC2 motor/light On and Off keys, including double-tap choices. |
| [Amc2SynchronizeButton.qml](../../src/pytrain_ui/qt/qml/Amc2SynchronizeButton.qml) | 1 | AMC2 Synchronize. |
| [Asc2RelayControls.qml](../../src/pytrain_ui/qt/qml/Asc2RelayControls.qml) | 7 | ASC2 relay configuration, channel choices, and editor actions. |
| [CabView.qml](../../src/pytrain_ui/qt/qml/CabView.qml) | 3 | Direction keys and cab step controls. |
| [CabWorkspace.qml](../../src/pytrain_ui/qt/qml/CabWorkspace.qml) | 4 | Title-menu choices, Close, Keep Editing, and Discard. |
| [CommandPanelPopup.qml](../../src/pytrain_ui/qt/qml/CommandPanelPopup.qml) | 1 | The command panel footer action. |
| [DeckTargetSidebar.qml](../../src/pytrain_ui/qt/qml/DeckTargetSidebar.qml) | 1 | Target dismiss keys. |
| [EditConflictNotice.qml](../../src/pytrain_ui/qt/qml/EditConflictNotice.qml) | 2 | Reload/Reopen and Keep Editing actions. |
| [EngineCatalog.qml](../../src/pytrain_ui/qt/qml/EngineCatalog.qml) | 1 | The roster Cab header key. |
| [KeypadButton.qml](../../src/pytrain_ui/qt/qml/KeypadButton.qml) | 1 | The TMCC address keypad opener. |
| [LayoutAccessory.qml](../../src/pytrain_ui/qt/qml/LayoutAccessory.qml) | 1 | Accessory Configure. |
| [LayoutHeader.qml](../../src/pytrain_ui/qt/qml/LayoutHeader.qml) | 2 | Layout Back and header actions. |
| [LayoutLaunchPad.qml](../../src/pytrain_ui/qt/qml/LayoutLaunchPad.qml) | 3 | Launch-pad artwork and navigation keys. |
| [LayoutMotors.qml](../../src/pytrain_ui/qt/qml/LayoutMotors.qml) | 1 | Layout motor/light power keys. |
| [LayoutPane.qml](../../src/pytrain_ui/qt/qml/LayoutPane.qml) | 2 | Keep Editing and Discard for layout navigation. |
| [LayoutTiles.qml](../../src/pytrain_ui/qt/qml/LayoutTiles.qml) | 1 | Layout tile navigation keys. |
| [LcsConfig.qml](../../src/pytrain_ui/qt/qml/LcsConfig.qml) | 11 | Device/configuration choices, Back, Next, Configure, Cancel, and Close. |
| [OpsView.qml](../../src/pytrain_ui/qt/qml/OpsView.qml) | 18 | Switch/Route action templates and Route Builder/editor actions. |
| [RelativeStepButton.qml](../../src/pytrain_ui/qt/qml/RelativeStepButton.qml) | 1 | Shared relative −/+ key input and appearance. |
| [RosterEditButton.qml](../../src/pytrain_ui/qt/qml/RosterEditButton.qml) | 1 | Shared pencil Edit appearance. |
| [RosterOptionsTab.qml](../../src/pytrain_ui/qt/qml/RosterOptionsTab.qml) | 1 | Roster Options panel footer. |
| [RosterSearchSortPanel.qml](../../src/pytrain_ui/qt/qml/RosterSearchSortPanel.qml) | 2 | Search/Sort Done and search Reset. |
| [RosterSearchTitle.qml](../../src/pytrain_ui/qt/qml/RosterSearchTitle.qml) | 1 | Clear-search action. |
| [RosterSortBar.qml](../../src/pytrain_ui/qt/qml/RosterSortBar.qml) | 1 | TMCC ID, Name, and Road # sort keys, including double-tap/hold. |
| [SelectedEngineBar.qml](../../src/pytrain_ui/qt/qml/SelectedEngineBar.qml) | 1 | Active Engine/Train dismiss keys. |
| [TitleCaseButton.qml](../../src/pytrain_ui/qt/qml/TitleCaseButton.qml) | 1 | The Aa title-case helper. |
| [UncouplerControls.qml](../../src/pytrain_ui/qt/qml/UncouplerControls.qml) | 1 | Uncoupler output keys. |

## Verification

The native scrolling/button regression runs the same scenarios against both
CabButton and direct FunctionButton, with mouse and touch. It covers immediate
feedback, keyboard activation, repeat/release, momentary accessory address
capture, hold completion, double taps, scroll cancellation, hidden/disabled
controls, and delegates that replace themselves during activation. Existing
native scenarios also cover Reset under blocked command delivery, All Stop
popup access, layout geometry, LCS choices, Route Builder gestures, motor
controls, and Admin hold guards. Scope regressions check first-release switching,
physical feedback, double taps, holds, and cancellation across keys on Pi, Mac,
and Deck profiles. Reset regressions measure its repeat cadence, check the
visible repeat indicator, and ensure release stops repetition with mouse and
touch on all three profiles and both engine command generations. They verify
normal RESET on each new press and only RESET_ONLY during repetition. Unit tests
verify identical wire bytes, dependency suppression, engine/train selection,
and controller-button rearming after release. Native TCP tests keep a real
Reset acknowledgment blocked while checking touch release and a changed rendered
image, then verify FIFO Bell delivery and state feedback without rebuilding its
delegate. These run in single-pane and Deck startup modes. See
[RESET_LATENCY.md](RESET_LATENCY.md) for the measured sources and limits.
Physical Pi/Deck acceptance remains necessary.


## Scope keypad power actions

Engine/Train address keypads use direct FunctionButton power keys, with the same
power icons, stacked artwork, bezel captions, and hold decoration as cab keys.
The standard hold timer fires the held command at one second; a short command
fires on release. Navigation waits until the pointer release has completed, so
closing the popup cannot pass that gesture into the underlying cab.

Commands use the entered roster target's ordinary command adapter and the existing
background sender. TMCC1 held power retains its immediate-command fallback;
Legacy uses its delayed startup/shutdown variant. The temporary state adapter
does not install state watchers or change the displayed target. Start Up then
selects the entered engine/train and opens Controls. Shut Down restores the
scope and address captured when the keypad opened and returns to Controls.
Unknown/deleted targets show an error and leave the keypad open.

All shared keypads use Close-sized, equal-width Close/Set footer actions centered
as a pair, with a 72-pixel gap. Set retains the existing address-programming flow.
Engine/Train power keys occupy the row below Delete/Return. The keypad reduces
its row height on short displays to keep its footer above the preview bar.


## Optional local haptics

`ButtonHaptics.qml` tracks pointer ownership and acknowledges the existing
accepted activation. Shared FunctionButton/CabButton, dialog, keyboard, and keypad
keys use one-shot acceptance in their input lifecycle. Native buttons, tabs,
checkboxes, and combo choices retain native behavior while reporting accepted
activation. `TapHaptics.qml` observes roster gestures with drag cancellation and
nested-key exclusions. Neither helper dispatches train commands. Physical keyboard
activation, ordinary controller buttons, idle repeats, and canceled gestures stay
silent; physical quilling-pad movement has a separate bounded level-feedback path.
`SliderHaptics.qml` observes changed integer values from pointer movement rather
than feedback values. Relative movement uses distance from neutral for gain;
release and neutral add no tick. See [HAPTICS.md](HAPTICS.md) for gain, rate, platform,
and physical verification limits.

## Relative step input

`RelativeStepInput.qml` shares the tap streak and 150 ms hold threshold across
CAB-1, accessory, and operating-accessory step keys. Same-direction short taps
within 750 ms choose the next held magnitude, capped at five. `RelativeStepButton`
retains a fixed key's pointer ownership during inside-key drift and cancels when
the pointer leaves. Trough and step input share the existing relative slider
lifecycle, thumb, repeat delivery, and captured target. Release centers the thumb
and stops repetition without dispatching RELATIVE_SPEED 0. A CAB-1 pointer gesture
retains intent over idle controller polls, including after joystick takeover.
Transport remains on the queued sender.

## Steam Deck controller profiles

Both Deck frontends load the same controller profile format. Qt accepts
`-controller-profile /path/to/my-deck.json`. The complete bundled profile is
`src/pytrain/gui/controller/steam_deck_default.json`; copy it before customizing
it. Restart the app to load changes. There is no graphical binding editor.

The existing `buttons`, `axes`, `touchpads`, `dpad`, and `chords` sections assign
engine/global actions and targets. `contexts` overrides those actions for
Switch, Route, TMCC accessory, BPC2, ASC2, and Sensor Track controls. The bundled
JSON now includes these operating-context defaults explicitly.

The `ui` section assigns navigation roles independently of engine commands:

```json
{
  "ui": {
    "popup": { "close": ["button:16"] },
    "catalog": { "select": ["button:3", "dpad:right"] },
    "accessory": { "back": ["button:1"] }
  }
}
```

This example uses R4 to close popups and help, Y/Right to select roster entries,
and B for accessory Back. Merge it with a complete controller profile; the
fragment alone does not supply the required engine/axis settings.

A selector is `button:N` (SDL joystick button index), `dpad:up`, `dpad:down`,
`dpad:left`, `dpad:right`, or `action:name`. An action selector follows the
physical controls assigned that engine action; the default catalog jump
modifier follows `front_coupler`, and the Admin modifier follows `rear_coupler`.
Buttons used only for navigation need no engine-command binding. Global HALT,
focus, and help actions retain their global routing rather than being swallowed
by a modal override. SteamOS-reserved controls remain outside the app's control.

UI contexts include `popup`, `help`, `chooser`, `catalog`, `switch_catalog`, `lcs`, `route_picker`,
`accessory`, `admin`, and `list`. Each role's array replaces that role's defaults;
`null` or an empty array removes its UI override, leaving its ordinary binding
eligible where the current panel permits it. Omitted contexts and roles retain
their defaults, so existing profile files continue to work. Help, choices, LCS,
and route pickers inherit popup Close unless overridden. More specific roles
win over inherited roles; physical selectors win over action selectors. Assign
a selector to one role within a context. Invalid UI configuration is rejected;
an invalid custom profile logs a warning and falls back to the bundled profile.

The `popup` defaults are A for `save`, X for `close`, and B for `back`. Save/Apply runs only when the active panel exposes that enabled action and A has no more specific assignment. Chooser Select, Route picker Add, LCS Next/Configure, and Route Builder Thru retain A. Back invokes an available Back action or the guarded close path. In Info choices and the Route picker, B cancels the current choice without applying it.

The available role names are listed in the bundled JSON. They include Save/Apply, selection,
Back/Cancel/Close, previous/next movement, roster jump modifier, LCS mark/revert/
advance, route-picker Add/Cancel/Clear, Admin modifier, and stick/trackpad scrolling.
The router processes navigation before command repetition and preserves releases
owned by an already-held accessory output. A startup/shutdown button used for
navigation acts on press rather than waiting for its engine-command hold timer.

The Steam Deck's Controls & Bindings guide derives navigation labels, operating
commands, targets, and hold/repeat timing from the resolved profile. Open it with
the configured help chord (L3 + R3 by default), press a pane's joystick again
when that pane is already active (L3/R3 by default), or use Controls & Bindings
in Manage PyTrain. Opening it captures the focused pane's current roster,
operating scope, or topmost editor and selects the relevant tab, placing that
context first within its category.

The guide fills the window below both original All Stop headers. Both keys stay
visible and operational. Six native tabs select Engines / Trains, Rosters,
Switches / Routes, Accessories, Dialogs / Admin, and Focus / Help. The tabs can
scroll horizontally on narrower windows; scrollbar space is reserved only when
they overflow. Each page has two equal columns separated by a subtle divider,
a vertical scrollbar, and one directional hint: More Below or More Above.
Midway through a page, the hint follows the most recent scroll direction.
By default, either joystick scrolls vertically and changes tabs horizontally;
D-pad Up/Down pages vertically and Left/Right changes tabs. Horizontal sticks
change tabs once per deflection and rearm at center. Help's `scroll`, `tabs`,
`tab_previous`, and `tab_next` roles in the same JSON can replace these assignments.
Scroll hints include an arrow. Closing, disconnecting, or resetting input stops
held Help scrolling. Touch dragging also scrolls the guide. Close uses
the configured help Close key; opening and reading the guide preserve pane
focus, and closing it restores the existing page or editor.


Switch rosters inherit ordinary roster navigation through `ui.switch_catalog`.
Their `out` role defaults to X/D-pad Left, `thru` to A/D-pad Right, and `edit` to Y.
Operations use the visible highlighted turnout without leaving the roster;
Edit opens its existing editor. These specific roles override generic roster
Back/Select for those controls. The same profile-derived guide displays the resolved assignments.
Help opened from a roster selects that scope's category, with its roster
navigation first; Engine/Train, Accessory, and Switch/Route rosters no longer
fall back to the wrong Help tab during delegate replacement.


TMCC accessory roster rows have an inline pencil Edit key on Pi, Deck, and Mac.
It opens that accessory's embedded Info tab. Save keeps the tab and accepted
identity values visible; an explicit tab or Back action leaves it. Row-body
activation and haptics exclude the pencil key, preserving the ordinary Controls
shortcut without sending a second action. Compact roster control keys are 56
pixels tall with 10-pixel gaps; ordinary control rows use 60/90-pixel keys
for Small/Large and 12-pixel gaps. Row heights and state colors remain.

## Route Builder controls

The Qt Deck Route Builder uses `ui.route_builder` in the same profile JSON as
operating controls. Missing roles retain these defaults; `close` inherits the
profile's `ui.popup.close` binding (X by default):

| Role | Default | Behavior |
| --- | --- | --- |
| `element_previous` | `dpad:left` | Select the previous element. |
| `element_next` | `dpad:right` | Select the next element. |
| `elements` | `action:direction` | Select an element with horizontal stick movement. |
| `reorder_modifier` | `action:rear_coupler`, `action:front_coupler` (L1/R1) | Hold either shoulder while moving the element axis to reorder the selected tile. |
| `out` | `button:3` | Set the selected switch element to Out. |
| `thru` | `button:0` | Set the selected switch element to Thru. |
| `toggle_out` | `button:1` | Flip an already-Out switch between its left/right drawings. |

The stick associated with the editor's pane acts once per deflection and rearms
at center. D-pad movement always selects, including while a reorder modifier is
held. Movement clamps at either end and keeps the selected element visible.
Out/Thru and direction changes affect only switch elements, not nested routes.
X uses the same Cancel/discard guard as the on-screen Cancel key. Other operating
inputs are claimed by the editor, releases retain their owner if it closes, and
global halt remains available. Child keypads, the route picker, and Help retain
their own bindings. Help opens the Switches / Routes tab with Route Builder
first and describes the loaded bindings, including custom assignments.


The Add to Route picker uses `ui.route_picker`: A/D-pad Right adds the highlighted
candidate, Y clears its highlight, and B, X, or D-pad Left cancels back to the
builder without adding it. Y is the default `clear` selector (`button:3`). An older
custom profile that explicitly binds `clear` to B retains that override; the
resolved Controls & Bindings guide shows the loaded assignments.

## Relay feedback and Deck roster bindings

ASC2 Hold uses the existing FunctionButton press/release lifecycle and asynchronous
controller delivery. Structural row replacement still waits for a pointer action to
finish, while power colors and On/Off selection follow live cached presentation
rows in place. A local momentary preview shows On when Hold activates and Off when
it releases. Delayed On feedback cannot flash the tile back On during the 1.5-second
release grace period; a subsequent On-then-Off report confirms release, and the
preview expires if feedback is coalesced. This is visual smoothing, not a hardware
acknowledgment. A new explicit On/Off action clears a pending release preview.

Deck roster UI roles are configurable in `steam_deck_default.json` (and the same
`ui` section of custom profiles). Help describes the resolved selectors:

| Roster | On / Thru | Off / Out | Momentary Hold | Edit |
| --- | --- | --- | --- | --- |
| Switch | A / D-pad Right | X / D-pad Left | — | Y |
| Route | A / D-pad Right: Align | — | — | Y |
| BPC2 / ASC2 | A / D-pad Right | X / D-pad Left | B, supported ASC2 ports | Y |
| Other accessories, including TMCC | A / D-pad Right: Open | D-pad Left: Back | — | Y: Info |

The contexts are `switch_catalog`, `route_catalog`, `accessory_catalog`, and `relay_catalog`.
`edit`, `on`, `off`, and `hold` are semantic roles rather than raw-button tests
in the Qt adapter. Editors reuse their onscreen entry points. A relay Hold
captures its receiving pane and address; release/disconnect targets that owner
even if focus, scope, or the highlighted row changes. Multiple physical controls
holding one pane activate once and release only when the final control lets go.
Route Builder retains its separate draft-editing Y=Out/A=Thru bindings.

Roster selection is retained by stable entry identity during feedback, sorting,
and reordering. Changing category keeps the old selection only if it is still
visible; otherwise it highlights the first visible entry. An empty category has
no actionable selection. The same visible-target rule guards selection,
operation, and editing; a hard-button action cannot use a hidden prior entry.
