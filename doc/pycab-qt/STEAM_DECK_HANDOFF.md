# Steam Deck GUI handoff

Updated December 3, 2026. Working branch: `qt-ui-rearchitecture`.

## Preserve the approved Pi GUI

The user is satisfied with the current Raspberry Pi GUI. Treat its layout as the approved baseline. Further layout experiments belong to Steam Deck mode and the Mac's Steam Deck preview. Do not change the Pi's layout, spacing, button sizes, roster presentation, or control placement to solve a Deck problem without a new explicit request.

The Pi baseline uses a 720 × 1280 portrait display. Its Engine cab keeps controls on the left, the throttle on the right, the six state readouts below them, and the horizontal Active Engines and Trains bar above the scope keys. Train scope keeps its horizontal Train-linked Cars bar. Existing PyCab desktop and Raspberry Pi preview layouts also retain their current geometry.

Keep shared behavior working across profiles: live discovery and renaming, roster scroll retention, touch cancellation, title-menu navigation with unsaved edits, and fixed State Info layouts. A shared bug fix may be appropriate; a Deck layout change must be gated by the Deck profile.

## Current Deck operating layout

The user approved implementing the operating-layout mockup. The real Deck uses one 1280 × 800 window with two independent panes, each approximately 639 pixels wide before pane borders. The screen is approximately 17 cm × 11 cm; one pane is approximately 8.5 cm × 11 cm. Judge usability at that physical size. A tall, enlarged Mac screenshot is insufficient evidence of usable touch controls.

The Deck profile and the Mac's Steam Deck preview use:

- A vertical target list to the right of the throttle, replacing the lower horizontal target bar.
- More vertical space for the operating keys and sliders, with a shorter scope bar.
- Larger throttle and secondary-slider thumbs and full-lane pointer interaction.
- Beveled action keys and scope keys. Existing key gestures and command semantics remain in place.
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

## Next priority: Deck rosters

Revisit the Engine, Train, Switch, Accessory, and Route rosters on the physical Deck. The user liked the existing active-state roster, but it may not be practical in a narrow pane. **Available height may be the limiting factor.** A design that displays only a few large tiles is inefficient even when every label fits horizontally.

Before choosing a roster design, compare how many complete, readable, tappable rows fit after the header, search, sorting, filter tabs, and scope bar consume their space. Consider both width and height, long road names, multiple active targets, and the cost of scrolling. Use realistic populated records rather than an empty roster. Preserve access to search, address entry, operating actions, and the selected item.

The existing narrower Deck filter tabs are already implemented. Additional Deck roster changes remain open; the user has not approved a replacement design. Mock up meaningful alternatives at the actual one-pane size before implementing them. Possible experiments include compact rows, smaller identity/state areas, and moving infrequent row actions into a selected-row view. These are ideas to evaluate, not requirements or permission to redesign the Pi.

“Active” on Engine and Train roster backgrounds means started up and/or reported speed greater than zero. There is no recent-activity timeout. Do not add activity tracking to `EngineState`. Use the existing `ComponentState.is_user_defined` helper for Show Unnamed filtering; do not introduce another helper to work around server data.

## Verification and remaining manual checks

This handoff's implementation passed all 11,207 unit tests and all 53 native Qt scenarios. Ruff formatting passed, and a fresh PyCharm inspection of the modified test file reported no findings. Rendered two-pane Engine and Train screens were also reviewed. Physical Deck testing remains outstanding.

The user already verified the engine-discovery timing fix on the Pi and Mac, cross-app switch renaming, route updates after firing, hold/touch cancellation, live roster updates, and AMC2 motor synchronization. Keep those behaviors intact.

Before declaring further work ready, run the full unit suite, the changed native Qt scenarios, and PyCharm inspections on every changed test file, including warnings and weak warnings. The standard commands are:

```sh
../bin/python -m ruff format --check tests/ui/test_qt_deck.py
../bin/python -m pytest
../bin/python -m pytest -m qt_gui tests/ui/test_qt_deck.py
```

For this operating-layout change, verify the two-pane Deck layout and the Mac preview, switch back to Pi/PyCab preview, and confirm that only Deck receives the new geometry. Check Engine and Train navigation from target tiles, target dismissal and overflow, linked-car selection, long titles, all six action rows, Speed/Volume and Info, and pointer drag/release/cancellation on both sliders. Scope keys must still support normal tap, double-tap, and hold despite their shorter height.

Physical Deck testing is still required for touch precision, controller bindings, Gamescope/Flatpak behavior, and practical tile density. Native Qt tests on a Mac do not verify those device-specific behaviors. The external Flatpak manifest is outside this checkout.

## Deferred issues and repository state

During investigation of an ACC record/name discrepancy, the user found an empty server-side accessory record. Restarting the server restored the name and Motors tab. The user will investigate initial server discovery separately. Do not revive the discarded cached-name workaround: `comp_data.road_name` is the identity source of truth. No exploratory core identity changes were committed.

The Pi later reported 21 empty Git objects. The user replaced that damaged checkout with a fresh clone and confirmed it runs again. This was local repository corruption; do not turn the recovery investigation into application changes.

Commit and push enhancements on `qt-ui-rearchitecture` after they are complete and verified. Keep temporary scripts, inspection reports, and exploratory mockups out of the implementation commit. When continuing at the user's next location, read this handoff and check the current Git status before editing.
