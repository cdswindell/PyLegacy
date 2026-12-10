# PyCab Qt User Manual

PyCab is the touchscreen cab for operating a Lionel layout through PyTrain. This guide covers the Engine, Train, Switch, Accessory, and Route views and their shared tools on Raspberry Pi and Steam Deck. Updated December 9, 2026.

Developer references: [Qt architecture](QT_ARCHITECTURE.md), [PyControls guide](../qt-layout-controller.md), [migration handoff](MIGRATION_HANDOFF.md), and [documentation cleanup review](DOCUMENTATION_CLEANUP_REVIEW.md).

The screenshots render the current Qt interface with sample records and no train-command delivery. Pi images use the **720 × 1280** portrait layout. Deck images show the complete **1280 × 800** landscape window with two independent panes. These are software captures, so fonts and touch behavior can differ from the physical displays. See the [screenshot reference](SCREENSHOTS.md) for capture scope and validation limits.

<img src="screens/engine-controls-pi.png" width="300" alt="Diesel Engine Controls and throttle in the Raspberry Pi portrait layout">

<img src="screens/deck-overview.png" width="900" alt="Steam Deck landscape window with independent engine and accessory panes">

## Table of Contents

1. [Start PyCab](#start-pycab)
2. [Navigate the Cab](#navigate-the-cab)
3. [Engine Roster and Keypads](#engine-roster-and-keypads)
4. [Engine Controls](#engine-controls)
5. [Button Decorators](#button-decorators)
6. [Throttle and Secondary Slider](#throttle-and-secondary-slider)
7. [Speed and Volume](#speed-and-volume)
8. [State Tiles and Engine Information](#state-tiles-and-engine-information)
9. [Sound, Dialogs, and Lights](#sound-dialogs-and-lights)
10. [Train Operations](#train-operations)
11. [Accessory Operations](#accessory-operations)
12. [Switch Operations](#switch-operations)
13. [Route Operations and Route Builder](#route-operations-and-route-builder)
14. [Manage PyTrain](#manage-pytrain)
15. [LCS Device Manager](#lcs-device-manager)
16. [Steam Deck](#steam-deck)

## Start PyCab

From your PyLegacy checkout, activate your Python environment and install the Qt extra. Launch in client mode if PyTrain is already running on another machine.

```sh
python -m pip install -e '.[qt-gui]'
pycab -qt -client
```

PyCab starts fullscreen on a detected Raspberry Pi or an installation configured for Steam Deck. Use **Manage PyTrain → Quit** to exit from the touchscreen. The desktop app also supports the normal window close action. Steam Deck source/Conda installations can launch with `pycab-qt -client -deck`; use the same Python environment in which PyTrain and the Qt extra are installed.

| Startup option | What it does |
| --- | --- |
| `-qt` | Launches the Qt version of PyCab explicitly. The launcher also defaults to Qt when PySide6 is installed. |
| `-legacy` | Opens the older GuiZero cab. `PYTRAIN_LEGACY_GUI=1` also selects it when neither launcher flag is specified. |
| `-h`, `--help` | Shows the Qt command-line options and exits. |
| `tmcc_id` | Optional starting TMCC ID. The parser default is 1. PyCab can also restore the last engine or open the roster. |
| `-train` | Requests train scope at startup. Opens Train scope. |
| `-client` | Runs as a client and discovers a PyTrain server when no address is given. |
| `-server SERVER` | Specifies the PyTrain server address for client mode. |
| `-base [BASE]` | Connects to a Base 3 at the supplied IP address. Supply `-base` by itself to discover the Base 3 on the local network. |
| `-port PORT` | Sets the serial device. The default is `/dev/ttyUSB0`. |
| `-baudrate RATE` | Sets serial baud rate. Supported values are 9600, 19200, 38400, 57600, and 115200. The default is 9600. |
| `-echo` | Prints received TMCC and PDI commands in the terminal. |
| `-row-height SIZE` | Sets the initial Acc, Switch, Route, and LCS module row size to `small` or `large`. Omit it to use the saved local preference. |
| `-deck` | Opens the two-pane Qt Steam Deck host explicitly. `PYTRAIN_PLATFORM=steamdeck` also selects this host. |
| `-width`, `-height` | Set the Deck host dimensions; defaults are 1280 × 800. |
| `-controller-profile` | Loads a Steam Deck controller profile JSON file. |

```sh
pycab -qt -client -server 192.168.1.20 -echo
pycab -qt -base
pycab -qt -base 192.168.1.30
pycab -qt -client -row-height large
pycab -qt -h
```

If the shell reports that `pycab` was not found, activate the same environment you used to install the Qt extra.

## Navigate the Cab

State Info uses fixed, non-scrolling layouts in every scope, both in Info tabs and standalone panels. Compact screens use tighter section spacing to keep identity fields, configuration, board details, and action buttons visible together. When height permits, identity controls are 50% taller with 24-pixel gaps between rows. Add/Edit Switch, tall Route Builder forms, and individual field editors also use larger controls on tall screens. Shorter screens retain compact sizes so fields and footer actions stay visible. On Deck, Engine/Train Info uses the available pane width and keeps its tabs and image aligned with Controls. State Info remains fixed and non-scrolling.

Panel footer actions use matching widths and heights, about three times their label size. Add Accessory stays on one line, with both footer buttons widened equally. Header Cab, LCS, and accessory Back buttons use beveled faces. The Route Builder's inline Add, Remove, and Clear All actions keep the same flat appearance.

Captions on the lower key bevel use a 30° perspective tilt in PyCab and PyControls. Their target font size is one point larger than the base caption size, fitting longer captions within the existing key. Main-face labels and action decorators remain flat, with button geometry unchanged.

The title menu blocks controls beneath it. Its Close button waits for you to release the mouse button or lift your finger before dismissing the menu. The TMCC keypad grid uses the control-key top and bottom bevels; its Close action keeps a flat face. When a State Value, Speed Limit, or touch-keyboard popup has limited height, its body can scroll while the heading and footer actions remain reachable within the originating pane. Its pane's All Stop stays visible.

On Deck, editors and popups stay within the pane that opened them and below its existing **ALL STOP** header. The opposite pane remains operational. **Controls & Bindings** is a window-wide guide below both emergency headers. **Manage PyTrain** replaces its pane and has its own All Stop header. Background queries and command delivery leave the other pane available.

- Tap a scope button along the bottom to change scope. **Engine**, **Train**, and **Acc** return to the current selected cab or accessory, when available. Tapping the active scope again toggles between its controls and roster. A previously operated roster-based accessory returns to its roster entry.
- Hold or quickly double-tap a scope button to open its TMCC ID keypad. A double-tap consists of two taps within 400 ms anywhere on that same button. Dragging is not a double-tap.
- **Cab** returns from the Engine or Train roster to its current selection; it is disabled when no selection exists.
- Tap the title chevron for **Roster**, **Manage PyTrain**, **Route Builder**, and **LCS Device Manager**. Choosing a menu destination closes the current panel and its child dialogs. If a draft has unsaved changes, **Keep Editing** or Escape cancels navigation; **Discard** continues to the destination.
- **ALL STOP** sends the layout-wide halt command and cancels pending application commands and active held inputs in both panes. Release a held button or return a stick to center before starting a new action. All Stop remains available above popups and disabled editors. The **Emergency** stop on the Speed/Vol tab targets the selected engine.
- **Reset** sends the selected engine's normal reset on press. Holding repeats the reset-only command every 100 ms, without repeating its dependent commands. The clockwise-arrow decorator marks the repeat action. Leave a dialog with **Close**, **Cancel**, or **Back**, as shown on that screen.
- On a Mac, the device preview controls stay visible on every scope page and apply the selected size across rosters, operating panels, and management. A displayed percentage below 100% means the preview is scaled to fit.
- Every roster uses a stacked identity badge: category, prominent TMCC ID, and the available road number below with **#** and its leading zeros. Road numbers have up to four digits. Roster titles use regular weight and can contain up to 32 characters. Roster widths and headers align with operating panels so All Stop stays in place when switching scopes. Operating-page titles omit numeric leading zeros and keep the road number with the last name word whenever the pair fits.

<img src="screens/navigation.png" width="300" alt="Title menu with Roster, Manage PyTrain, Route Builder, and LCS Device Manager">

## Engine Roster and Keypads

Search by name, road number, TMCC ID, or engine type. All rosters use equal-size sort buttons in the order **TMCC ID / Name / Road #**, with **TMCC ID** selected initially. Swipe the type-filter tabs horizontally for more choices; the selected tab stays visible when the roster opens. The horizontal scrollbar appears only when the tabs overflow. Swipe the roster vertically to see more rows. Long names scroll within their row. Address badges show **ENG** or **TRN** above the ID, and road numbers retain their leading zeros.

Engine and Train type tabs appear only when they have entries matching the current search. If a selected type becomes empty, the roster returns to All.

Engine and Train rows have a muted green background when the engine or train is started up or has a nonzero reported speed. The color follows the existing state, including synchronized readbacks; it does not track recent activity. Moving rows show **Speed** and **Fwd/Rev** below the road name, followed by engine type and control type. The speed and direction readout disappears at zero speed. Startup, shutdown, speed, and direction updates change existing rows in place, preserving scroll position.

Tap a sort button to change order. Double-tap or hold a sort button to apply that order and return to the first row. The same behavior applies across scopes. Train and Route rosters leave the **Set** position blank so the search field, delete key, and keypad key remain aligned with the other scopes.

Tap a row to open its cab. Enter a numeric TMCC ID in the roster search field and use its **Set** key to select that target, or enter it on the numeric keypad and tap **↵**. If the engine is missing, PyCab opens Engine Information for that ID. The engine keypad accepts up to four digits. The numeric keypad's **Set** key and the cab's **Set Address** key are programming actions, separate from selecting a roster entry.

On the Pi, tap the search field to open the on-screen keyboard. Use the backspace key to delete a character and hold it to clear the field. **Close** on a keypad leaves without submitting. The equal-width **Close** and **Set** buttons are centered at the bottom with space between them. The Pi/Deck touchscreen keyboard has a wide **Space** bar with **/** immediately to its left and **,** immediately to its right. **#**, **&**, **-**, and **+** share that row. **Done** dismisses a roster or route field keyboard. **Save** confirms Road Name in Engine or Train Information.

Engine and Train address keypads also offer **Start Up** and **Shut Down** below the numeric keys, using the same power icons, bevel captions, and hold behavior as the cab. Enter an address first. Start Up opens Controls for that target; Shut Down operates that target and returns Controls to the engine or train selected when the keypad opened. Holding uses the supported alternate startup/shutdown action.

<img src="screens/engine-roster.png" width="280" alt="Engine roster with search, sorting, type filters, and stacked address badges"> <img src="screens/engine-keypad.png" width="280" alt="Engine TMCC ID keypad with Start Up, Shut Down, Close, and Set">

<img src="screens/roster-touch-keyboard.png" width="420" alt="On-screen search keyboard">

<img src="screens/deck-popup.png" width="900" alt="Deck Engine TMCC ID keypad confined to the right pane, with both original All Stop keys visible">

## Engine Controls

The cab shows the selected engine's name, road number, and TMCC ID above the locomotive image. **Current Speed** shows reported speed. The throttle thumb shows the target. Drag or tap the throttle track to set a target, or use **+** and **−** for individual speed steps when ramping is idle. The second slider controls the selected function, such as horn, brake, or momentum. A single supported function appears as a label. The horn slider returns to zero on release. Cab-1 engine and accessory relative throttles use **−5 through +5**, with zero at the center, and spring back immediately on release. Horizontal relative controls have **← / →** step keys when space permits; vertical controls use **− / +**. The throttle scale uses 20-step labels for Legacy and 5-step labels for TMCC. While ramping, the trough shows the remaining span between reported speed and target.

For absolute-speed throttles, **−** is disabled at zero and **+** at the maximum speed step. Cab-1 relative throttles keep both available because zero is the center.

CAB-1 engine, TMCC accessory, and operating-accessory relative controls share the same step-key gesture. A short **− / +** press sends −1 / +1. Short same-direction taps within 750 ms build the magnitude used by the next hold; after 150 ms, a hold selects that magnitude, up to five. Keep holding to repeat it. Finger movement inside the key preserves the hold; leaving the key cancels it. A short trough tap sends the relative value at that position. Press and keep holding, or drag and keep holding, to repeat the chosen value. Release or cancellation centers the thumb immediately and stops repetition, with no zero relative-speed command. This applies on Pi, Mac, and Deck. On Deck, an active finger gesture keeps control of the relative value while an idle joystick is polled.

The **Controls** tab changes with engine and control type. Corner marks show what happens on a hold. See [Button Decorators](#button-decorators).

Swipe the locomotive image to cycle through active engine tiles. Tap a tile to select its engine or tap its **×** to remove the tile. Double-tap the locomotive image to open **Engine Information**. On a Mac, use a double-click. A reported shutdown removes that engine's Active tile on every platform, while leaving the selected cab open. A later startup can restore its eligibility. Active engine lists contain engines only.

In Train scope, **Active Cars** shows the selected train's operating cars first, then purple tiles for other active trains. For example, select Train 20, then Train 53: the list shows Train 53's cars followed by Train 20. Tap Train 20 to show its cars followed by Train 53. The current train has no separate tile in its own list. This applies on Pi, Mac, and Deck. Deck Active engine/train/car selections and dismissals give a single haptic click when feedback is supported and enabled; scrolling does not.

<img src="screens/train-active.png" width="330" alt="Pi Train 20 with its operating car followed by the purple Train 53 tile">

<img src="screens/deck-train-active.png" width="900" alt="Deck Train 20 Active Cars with its operating car followed by Train 53, while the Engine pane excludes trains">

| Type | Distinctive controls |
| --- | --- |
| Diesel, Diesel Pullmor, Diesel Switcher | RPM and other sound and operating controls where supported. |
| Steam, Steam Pullmor, Steam Switcher | Whistle and steam-specific artwork and wording. Supported models offer Let Off, Water Injector, coal, and water controls. |
| Electric and Acela | Pantograph controls. The layout depends on protocol and engine type. |
| Passenger and FreightSounds | Car-specific sound and lighting controls. A standalone car has no active throttle. |
| Track Crane | Boom/Cab, Main/Roll, Aux Hook, outriggers, and work lights. Cab-1 uses a centered relative throttle and a direction toggle. The throttle returns to center on release. |
| Transformer | **Full On**, **Shut Down**, direction toggle, and track power controlled through speed steps. Its second tab is **Speed**. |
| Accessory engine type | A four-column Lionel-style numeric/function keypad and a narrow Cab-1 relative throttle. **Front** and **Rear** operate the corresponding couplers, and **Shutdown** keeps its complete caption. The **Speed/Vol** tab is omitted. Numeric keys and Horn repeat every 100 ms while held. Startup/shutdown are single actions; Aux 1 repeats while held. |

<img src="screens/steam.png" width="280" alt="Steam Controls tab"> <img src="screens/electric.png" width="280" alt="Electric Controls tab">

<img src="screens/acela.png" width="280" alt="Acela Controls tab"> <img src="screens/crane.png" width="280" alt="Crane Controls tab"> <img src="screens/transformer.png" width="280" alt="Transformer Controls tab">

<img src="screens/passenger.png" width="280" alt="Passenger car Controls tab"> <img src="screens/freight.png" width="280" alt="Freight car Controls tab">

<img src="screens/tmcc.png" width="225" alt="Tmcc"> <img src="screens/diesel-switcher.png" width="225" alt="Diesel Switcher"> <img src="screens/diesel-pullmor.png" width="225" alt="Diesel Pullmor">

<img src="screens/steam-switcher.png" width="225" alt="Steam Switcher"> <img src="screens/steam-pullmor.png" width="225" alt="Steam Pullmor">

<img src="screens/accessory-engine.png" width="300" alt="Accessory engine type with Front, Rear, and Shutdown captions and a centered relative throttle">

<img src="screens/deck-relative-cab1.png" width="900" alt="Deck CAB-1 crane with a spring-centered relative throttle and step keys">

<img src="screens/deck-accessory-engine.png" width="900" alt="Deck accessory-engine keypad with full Front, Rear, and Shutdown captions">

## Button Decorators

<img src="screens/button-decorators.png" width="900" alt="Current Crew, Start Up, and Boost buttons showing panel, alternate-action, and repeat decorators">

| Corner Mark | What Holding Does |
| --- | --- |
| Overlapping squares | Opens a panel, such as Crew Dialogs or Lights. |
| Plus sign | Runs an alternate hold action, such as extended startup/shutdown, railroad speed dialog, or resource refill, where supported. |
| Clockwise circular arrow | Marks a held/repeating action, as on Boost, Brake, repeating numeric keys, and Aux 1. Aux 1 repeats at 100 ms on Engine, Train, and TMCC Accessory panels. ASC2 **Hold** stays on while pressed and sends Off on release. |

Horn and Whistle use **+** for their secondary-slider hold action. The repeat arrow, alternate-action plus, and stacked-panel decorators stay in the upper-right corner. Pi decorators are larger for the 5-inch display; Deck decorators keep their approved size. The marks leave the main caption readable. The progress bar appears along the top of a key while it waits for a hold threshold; the key and its caption keep their size. A hold-only control does not automatically gain a double-tap action. Shared action keys respond to mouse, touch, and the keyboard activation keys accepted by that panel. A momentary Hold ends when its activating input is released or canceled.

## Throttle and Secondary Slider

The throttle handle is offset toward the left, with tick marks and speed numbers on the right. Its Target readout follows the selected speed. The highlighted segment spans the gap between Current Speed and Target in either direction.

The narrower secondary trough has its scale on the left and its thumb overhangs that side. The labels change with the selector. Horn shows 0–15, Brake shows 0–7, and Momentum shows Low, steps 1–6, and High on Legacy. TMCC momentum has Low, Med, and High.

<img src="screens/sliders-ramp-up.png" width="330" alt="Throttle ramping up from 42 to 120 with the Horn scale visible"> <img src="screens/sliders-ramp-down.png" width="330" alt="Throttle ramping down from 120 to 42 with the Horn scale visible">

<img src="screens/secondary-brake.png" width="330" alt="Secondary slider showing Brake steps from 0 to 7"> <img src="screens/secondary-momentum.png" width="330" alt="Secondary slider showing Low, intermediate steps, and High">

## Speed and Volume

The railroad speed presets run from **Restricted** through **Highball**. Tap to ramp to that preset. On supported engines, holding adds the tower request and engineer acknowledgment. **Normal** ramps to zero, **Roll** ramps to roll speed, and **Emergency** commands zero immediately with emergency dialog where supported.

Hold an enabled fuel, coal, or water gauge to refill. **Set Address** programs the selected address. The lower controls adjust master volume, blend, and effort where supported. Disabled or absent controls reflect the selected equipment's capabilities.

The combined tab is labeled **Speed/Vol**. Equipment with a single-purpose **Speed** or **Volume** tab keeps that label.

<img src="screens/speed-volume.png" width="300" alt="Speed/Vol tab with railroad speed presets, gauges, and sound controls">

<img src="screens/tmcc-speed-volume.png" width="225" alt="Tmcc Speed Volume"> <img src="screens/crane-speed-volume.png" width="225" alt="Crane Speed Volume"> <img src="screens/transformer-speed-volume.png" width="225" alt="Transformer Speed Volume">

<img src="screens/passenger-speed-volume.png" width="225" alt="Passenger Speed Volume"> <img src="screens/freight-speed-volume.png" width="225" alt="Freight Speed Volume">

## State Tiles and Engine Information

An open Engine/Train Info, Accessory Info, Switch editor, or Route Builder keeps your draft if another operator changes the record. Only editable fields changed externally turn red; the other fields keep their normal background. **Save** and editor **Clear** are unavailable while that record conflicts with the draft.

Choose **Reload** to replace the local draft with the latest values, then review and edit again. **Keep Editing** dismisses the notice and preserves your text; it does not overwrite the other operator's changes or enable a stale save. If the record was deleted or replaced, the action becomes **Reopen** so you can start from the current record before saving. Ordinary speed, direction, smoke, and other operating feedback do not trigger a conflict. Route protection also compares the saved element list, its order, and each turnout's Out orientation.

<img src="screens/edit-conflict-pi.png" width="300" alt="Pi Edit Switch retaining a local draft, with only the externally changed Road Name field red and Save disabled">

<img src="screens/deck-edit-conflict.png" width="900" alt="Deck pane-local Edit Switch conflict while an engine remains available in the other pane">

On Steam Deck, each pane remembers its own last Engine, Train, and visible scope across restarts. Selecting a different scope retains that pane's Engine and Train choices. These preferences use `cab/deck/left/` and `cab/deck/right/` in the existing Qt settings file: `~/.config/PyTrain/PyTrain.conf`, or `~/.var/app/io.github.cdswindell.PyCab/config/PyTrain/PyTrain.conf` inside Flatpak. The first launch after this change uses the previous shared engine as a fallback; subsequent choices are independent. A removed target opens its roster. Pi/Mac single-pane startup behavior is unchanged.

Tap an enabled state tile below the controls to edit its value. Dimmed tiles are unavailable for the selected engine. Slider editors use the cab's blue value grip and dark trough, with haptic ticks at distinct steps when supported and enabled. These are absolute draft controls: release retains the chosen level, and **Close** leaves it unapplied. On Deck, move that pane's joystick left/right to adjust; holding continues stepping. **A** activates **Set** when present, and **X** cancels without applying the draft. Momentum has no Set button: choose Low, Medium, or High to apply; A performs no action there.

| Tile | How to use it |
| --- | --- |
| Momentum | Choose **Low**, **Medium**, or **High**. For Legacy, the slider selects the value for **Medium**, stored in Base 3 rather than local GUI preferences. Low and High change only current momentum; Medium applies its saved value. Changing the Medium level writes the preset and current momentum together. |
| Brake | Set the train brake level or tap **Off** to send zero. |
| Smoke | Pick a level for Legacy or **On** and **Off** for TMCC. The choice applies immediately. |
| Speed Lim | Enter a number or move the slider, then tap **Set**. The panel shows the available range. **Clear** removes a set limit. |
| Effort and RPM | Set a level with the slider or use **Default**. The defaults are 12 for effort and 0 for RPM. |

<img src="screens/momentum.png" width="225" alt="Momentum"> <img src="screens/train-brake.png" width="225" alt="Train Brake"> <img src="screens/smoke.png" width="225" alt="Smoke">

<img src="screens/speed-limit.png" width="225" alt="Speed Limit"> <img src="screens/effort.png" width="225" alt="Effort"> <img src="screens/rpm.png" width="225" alt="RPM">

<img src="screens/deck-momentum.png" width="900" alt="Deck Momentum editor with heading and footer outside its scrolling body">

<img src="screens/deck-speed-limit.png" width="900" alt="Deck Speed Limit editor with its cab-style grip and footer inside the originating pane">

<img src="screens/deck-train-brake.png" width="900" alt="Deck Train Brake draft slider using the shared cab-style grip">

**Info** is an Engine/Train cab tab and shows roster fields, live status, and consist details. The other tabs remain available; the cab image keeps the same size, shape, and position across Controls, Speed/Vol, and Info. **Close**, beside Clear, returns to Controls, including when Info was opened from Speed/Vol. Double-tapping the image also opens information. Leaving a tab or choosing a title-menu destination with a pending draft prompts before discarding it.

**Engine Information** shows roster fields, live status, and consist details. Tap a field to edit it. On the Pi, **Road Name** opens a touchscreen keyboard with **Save**. **Road Number** opens a numeric editor. **Engine Type**, **Control Type**, and **Sound Type** show selectable choices. Scroll the engine type list as needed. For an existing engine, confirm the field editor to write the change. For a new engine, field edits are staged until you tap **Add Engine**. Its compact panel keeps **Set Address** in the upper-right corner and places equal-size Cancel and Add Engine buttons below the fields. Hold **Clear** for three seconds to clear an existing record. Leaving with pending changes can prompt you to keep editing or discard them.

After Set Address, incoming identity and configuration fill unedited Add Engine fields. Complete discovery opens the cab automatically when no draft edits remain and no field editor is open. Deliberate edits stay in the draft, and late replies for other engines cannot change the panel.

<img src="screens/engine-information-pi.png" width="280" alt="Engine Information and Real Time Status"> <img src="screens/create-engine.png" width="280" alt="Add Engine for an unused address">

<img src="screens/deck-engine-info.png" width="900" alt="Deck Engine Info with full-width identity fields and the Controls page's tab and image alignment">

<img src="screens/deck-train-info.png" width="900" alt="Deck Train Info with full-width fields in its fixed layout">

<img src="screens/engine-road-name-touch-keyboard.png" width="420" alt="Road Name editor with the on-screen keyboard">

<img src="screens/deck-road-name-keyboard.png" width="900" alt="Deck Road Name keyboard with Slash immediately left of Space, Comma immediately right, and reachable Save/Cancel footer">

<img src="screens/road-number.png" width="225" alt="Road Number keypad"> <img src="screens/engine-type.png" width="225" alt="Scrollable Engine Type choices"> <img src="screens/control-type.png" width="225" alt="Control Type choices"> <img src="screens/sound-type.png" width="225" alt="Sound Type choices">

On Deck, Road Name and Route Name keyboards show the cursor at the end of the existing name, ready to append. Cancel restores the original text.

In a regular Mac/PyCab window, **Road Name** opens a text editor for the physical keyboard.

<img src="screens/road-name.png" width="225" alt="Road Name">

## Sound, Dialogs, and Lights

- Hold **Bell** where supported to open Bell/Horn or Bell/Whistle Options. The panel offers tone cycling and playback controls where the protocol and engine support them.
- Hold **Crew** or **Tower** to browse spoken commands. A category button opens its list. **Back** returns to the categories and **Close** dismisses the panel. Speed choices in these dialog panels play the announcement only.
- Hold **Aux 2** on supported Legacy engines for the Lights panel. The available groups depend on engine type. TMCC Aux 2 uses a single action and has no Lights sublabel. The bottom row includes **Aux 2**, **Close**, and **Cab** where supported.
- Passenger cars provide separate **Conductor**, **Station**, and **Steward** dialog panels. Tap for a dialog or hold to choose one. The Conductor panel groups dialogs and actions.

On Deck, these panels use tighter gaps and devote the available height to complete choice rows. When choices overflow, the scrollbar has its own gutter and a single **↓ More Below** or **↑ More Above** hint shows the scroll direction. **B** returns from a category to its main panel, then closes from the main panel. **X** closes the whole dialog at either level, including lighting.

<img src="screens/deck-dialog-crew.png" width="900" alt="Deck Crew choices with compact gaps and retained emergency headers">

<img src="screens/deck-dialog-ack.png" width="900" alt="Deck Crew Acknowledge choices with a Back key and complete rows">

<img src="screens/deck-dialog-speed.png" width="900" alt="Deck Tower Speed choices with complete touch targets">

<img src="screens/deck-dialog-lights.png" width="900" alt="Deck lighting categories with the original All Stop visible">

Additional examples: [Tower categories](screens/deck-dialog-tower.png) and [Crew Station](screens/deck-dialog-station.png).

<img src="screens/bell-horn.png" width="225" alt="Bell and Horn Options"> <img src="screens/crew.png" width="225" alt="Engineer and Crew Dialogs"> <img src="screens/tower.png" width="225" alt="Tower Dialogs"> <img src="screens/lights.png" width="225" alt="Lights panel">

<img src="screens/conductor.png" width="225" alt="Conductor dialogs and actions"> <img src="screens/station.png" width="225" alt="Station dialogs"> <img src="screens/steward.png" width="225" alt="Steward dialogs">

<img src="screens/bell-whistle.png" width="225" alt="Bell Whistle"> <img src="screens/crew-acknowledge.png" width="225" alt="Crew Acknowledge"> <img src="screens/crew-arrive-depart.png" width="225" alt="Crew Arrive Depart">

<img src="screens/crew-status.png" width="225" alt="Crew Status"> <img src="screens/crew-conductor.png" width="225" alt="Crew Conductor"> <img src="screens/crew-station.png" width="225" alt="Crew Station">

<img src="screens/crew-steward.png" width="225" alt="Crew Steward"> <img src="screens/crew-etc.png" width="225" alt="Crew Etc"> <img src="screens/crew-general.png" width="225" alt="Crew General">

<img src="screens/tower-speed.png" width="225" alt="Tower Speed"> <img src="screens/tower-arrive-depart.png" width="225" alt="Tower Arrive Depart"> <img src="screens/lights-cab-lights.png" width="225" alt="Lights Cab Lights">

<img src="screens/lights-car-lights.png" width="225" alt="Lights Car Lights"> <img src="screens/lights-ditch-lights.png" width="225" alt="Lights Ditch Lights"> <img src="screens/lights-ground-lights.png" width="225" alt="Lights Ground Lights">

<img src="screens/lights-marker-lights.png" width="225" alt="Lights Marker Lights"> <img src="screens/lights-mars-lights.png" width="225" alt="Lights Mars Lights"> <img src="screens/lights-rule-17.png" width="225" alt="Lights Rule 17">

<img src="screens/lights-strobe-lights.png" width="225" alt="Lights Strobe Lights"> <img src="screens/lights-tender-lights.png" width="225" alt="Lights Tender Lights">

## Train Operations

Tap **Train** to browse the roster or return to the last train you operated. Select a train from the list or use its TMCC ID keypad. The cab includes **Controls**, **Speed/Vol**, and **Info**, with the fields and controls available for the selected train. Train rosters use the same searchable list, sort order, and horizontally scrollable type tabs as Engine rosters.

<img src="screens/train-roster.png" width="225" alt="Train Roster"> <img src="screens/train-keypad.png" width="225" alt="Train Keypad"> <img src="screens/train-controls.png" width="225" alt="Train Controls">

<img src="screens/train-speed-volume.png" width="225" alt="Train Speed Volume"> <img src="screens/train-information-pi.png" width="225" alt="Train Information">

<img src="screens/train-road-name-touch.png" width="420" alt="Train Road Name touchscreen keyboard">

## Accessory Operations

Tap **Acc** for **Accessories**. Search by name, road number, or TMCC ID, or use its numeric keypad. The filter tabs are ordered **All**, **Operating**, **Track Power / BPC2**, **Accessory / ASC2**, **Motors / AMC2**, **Sensor / IRDA**, then **TMCC** when populated. The four hardware types show their device code on a second line. Only module types reported in the layout appear; **Operating** is omitted when no configured operating accessories exist. ASC2 devices operating as switches appear in Switch scope instead.

Filters with no entries under the current search and Show Unnamed choice are hidden. If the selected filter becomes empty, the roster returns to All. TMCC contains generic accessories without an LCS device type or a configured operating panel; configured operating accessories appear under Operating and All.

**Show Unnamed** follows the same user-defined-record rule as Switches; an LCS association does not make an unnamed record named. Entering an exact TMCC ID can still reach a hidden device. For AMC2, Sensor Track, and TMCC/Command Control accessories, submitting an ID opens its controls directly.

**Row Height** shares the saved **Small** or **Large** choice with Switches and Routes. Small preserves the existing accessory row sizes; Large uses an easier-to-read layout with an enlarged ID badge at the left, a larger road name, and operating buttons below it on the right. Small is the default; saved Medium choices migrate to Small. Open the pinned **Options** tab to change these settings. Its panel is centered over the top of the roster, with Show Unnamed above Row Height in separate left-aligned rows. Changes update the roster immediately behind the panel; its tiles stay disabled and dimmed until Options closes.

Operating accessories appear first, alphabetically, under **All**. Each configured instance appears once, with its **OP** identity badge and a uniform white artwork card. On Pi and Deck, the card is as tall as the badge and uses a fixed width so names line up across differently shaped images. Other rows use the same stacked badge with an LCS type or **ACC** prefix. TMCC rows omit raw AUX state dumps, and AMC2 configuration details stay on Info rather than filling the roster.

In **Small**, Pi and Deck use compact tiles and inline control keys. Operating status sits under the title; Sensor Track rows show the configured action instead of a repeated device label. Names scroll when they do not fit. **Large**, on every platform, keeps the badge flush left, enlarges its ID and secondary labels, and places the larger name above right-aligned action buttons. Names wrap into available space beside the buttons. ASC2 keeps its larger title font and scrolls when necessary because its On, Off, Hold, and Edit keys need more room. Module/port information appears immediately below the road name, following its last wrapped line, in the smaller font. On/Off status stays centered below the ID badge.

BPC2 and ASC2 tiles use muted green for On and amber for Off across the whole background. An unknown state uses a neutral background. Address badge borders and hardware tab sublabels use category colors: purple for Track Power, amber for Accessories, silver for Sensor Tracks, and light teal for Motor Control. Operating accessory badges stay neutral.

Sensor Track rows distinguish the configured action from live track activity. Directional actions retain their Right ➟ Left and Left ➟ Right meanings. The configured option wraps when space is available; live activity does not repeat the configuration.

<img src="screens/accessory-roster.png" width="280" alt="Pi Small Accessory roster with aligned artwork cards and stacked ID badges"> <img src="screens/accessory-roster-large-pi.png" width="280" alt="Pi Large Accessory roster with wrapped names and controls below"> <img src="screens/accessory-keypad.png" width="280" alt="Accessory address keypad">

<img src="screens/deck-accessories.png" width="900" alt="Steam Deck Small operating and ASC2 accessory rosters in separate panes">

<img src="screens/deck-accessories-large.png" width="900" alt="Steam Deck Large operating and ASC2 accessory rosters with larger names and controls below">

### ASC2 and BPC2 roster controls

<img src="screens/accessory-lcs-roster.png" width="300" alt="Pi ASC2 accessory roster with power icons, Hold, and state feedback">

<img src="screens/deck-relays-large.png" width="900" alt="Deck Large BPC2 and ASC2 rows with port information beneath each name and power state below each badge">

<img src="screens/deck-relay-hold.png" width="900" alt="Deck ASC2 Hold preview with a green On tile and visibly depressed, selected Hold key">

Operate relay-backed accessories directly from their row. **On** and **Off** use the standard power icons, and their filled backgrounds show the reported state. ASC2 mixed-mode ports also have **Hold** with the clockwise-arrow decorator: pressing sends On, releasing sends Off. Holding the row body for the standard hold threshold performs the same momentary operation until release or cancellation; ordinary taps and scrolling do not energize it. On, Off, Hold, and Edit keep their own actions when pressed. BPC2 rows offer On/Off. Unknown state highlights neither action. Operation feedback keeps your place and the same highlighted accessory in the roster, so the next physical command still addresses that entry. Reordering retains that selection; if the entry disappears, selection clears instead of moving silently to a different address.

While Hold is active, the tile previews On with a green background and its Hold key stays visibly selected and depressed. On release, the key rises immediately and the tile previews Off while feedback catches up. This local indication does not acknowledge a physical relay response. A physical Hold keeps its original pane and address through focus or highlight changes; release goes to that original output.

The pencil **Edit** key opens State Info with direct Road Name and Road Number fields, configuration details, board information, and firmware. **Aa** title-cases the name. On a Mac, type with the system keyboard; on Pi/Deck, tap for the touch keyboard or numeric keypad. LCS-backed records show **Clear** disabled. Existing Accessory Info shows the same effective road number as its roster badge, including the TMCC-ID fallback for a missing number. Opening Info preserves the stored identity. Changes are written only with **Save**.

<img src="screens/asc2-info.png" width="280" alt="ASC2 accessory State Info with direct identity fields, mixed mode, port, and firmware"> <img src="screens/bpc2-info.png" width="280" alt="BPC2 State Info with numeric and named mode and board details">

### ASC2 Mode 1 uncoupling tracks

An ASC2 in **Mode 1 — Uncoupling (ACC)** uses one TMCC ID for eight outputs. Open its roster row, or enter its exact TMCC ID, to display **Uncouplers / Relays / ACC / Info**. **ACC** opens the standard accessory keypad with its relative throttle, addressed to the module’s base TMCC ID. Uncouplers contains keys **1–8**, each selecting the correspondingly numbered track output. Each activation sends one **CONTROL3** request to the module's base ID, with the selected sub-ID and a **one-second pulse**. Holding a key does not repeat; no separate Off command is needed. This follows [Lionel's single-address ASC2 operating guidance](https://control.lionel.com/lcs/products/asc2/).

**Relays** provides explicit On/Off control of all eight outputs using CONTROL2. Tap a relay to toggle it, or use All On/All Off. Unknown state is labeled explicitly. **Edit Group** lets you change several desired states before **Apply** sends one request; only changed outputs are included in the valid-bits mask. **Cancel** discards the draft. Leaving a draft prompts for Discard or Keep Editing. Filled green buttons reflect reported On states; group changes use amber. Device responses confirm requests, and unconfirmed outputs become unknown after a timeout. **Refresh** requests current relay states. CONTROL2 has no pulse-duration field; use Uncouplers for timed uncoupling pulses. The Relays page displays a prominent warning that latched relay operation will burn out uncoupling tracks.

A configured **Uncoupler Track** Operating accessory uses the same keypad when its `uncouple` assignment identifies a Mode 1 ASC2. Existing Mode 0 uncoupler assignments keep their press/release Hold control. No legacy GUI class is used to construct either Qt panel.

```json
{
  "gui": "uncoupler",
  "instance_id": "yard-uncouplers",
  "display_name": "Yard Uncoupling Tracks",
  "tmcc_ids": {"uncouple": 24}
}
```

The assignment above is the module's single TMCC ID, not eight consecutive accessory IDs. The actual board must report Mode 1 before the keypad is offered. **Configure**, beside the image, opens that ASC2 instance in LCS Device Manager with its current base ID and mode. Unnamed boards remain hidden unless Show Unnamed is enabled, but their exact ID can still open the controls directly.

### Configured operating accessories

Select a configured row for its larger accessory image and metadata-driven controls. **Controls** and **Info** are tabs below the image. Each operation has its own compact labeled frame. A known latching operation uses one button showing the next action: a green On graphic while off, and a red Off graphic while on. A pending indicator can appear while waiting for state feedback.

Dependent actions remain disabled until their power operation is on. The Fire Station, for example, has Power and Alarm; Alarm is unavailable while Power is off. Held, pulse, and repeating actions follow their registry definitions and decorators. Animated artwork plays according to the operation's hold, latch, or animation duration; a command pulse and visual animation duration are separate.

Stations use Power and a second latched operation. Passenger variants show **Arrive/Depart**; freight and brewery variants show **Load/Unload**. Those same operation names appear in roster status summaries.

<img src="screens/operating-fire-gated.png" width="280" alt="Fire Station with Alarm disabled while power is off"> <img src="screens/operating-fire.png" width="280" alt="Fire Station with enabled Alarm after power is on">

<img src="screens/operating-passenger.png" width="280" alt="Passenger station Power and Arrive/Depart controls"> <img src="screens/operating-brewery.png" width="280" alt="Brewery Power and Load/Unload controls">

**Info** for a configured operating accessory is read-only. It shows **Type:** from the registry and a table of **Key / Operation / Assignment**, including component TMCC IDs and LCS ports. These are configured instances from `accessory_config.json`; changing their definition is separate from editing a Base accessory record.

<img src="screens/operating-passenger-info.png" width="300" alt="Read-only Station Info with port keys, operations, and LCS assignments"> <img src="screens/accessory-operating.png" width="300" alt="Construction accessory controls from the registry">

### TMCC/Command Control accessories

Unassigned TMCC accessories open a four-column numeric/function keypad with coupler, Boost/Brake, Aux, Set, and Cab-1 relative throttle controls. Numeric keys and Aux 1 repeat at 100 ms while held, marked with clockwise arrows. These commands address **ACC**, not Engine scope. Horn, Bell, Startup, and Shutdown positions are not supplied for TMCC accessories. **Set** programs the current address. The **Info** tab displays editable State Info in the same page, with Controls still available and no redundant Close button. The roster's pencil Edit key opens this Info tab directly; Save leaves you on that accessory's Info page.

<img src="screens/tmcc-accessory.png" width="280" alt="TMCC accessory Controls and Info tabs above the keypad and relative throttle"> <img src="screens/tmcc-accessory-info.png" width="280" alt="TMCC accessory State Info with direct name and road-number inputs">

A configured TMCC operating accessory has **Controls / ACC / Info** tabs. **ACC** exposes that same full accessory keypad without replacing the surrounding accessory page. **Info** shows its overall TMCC ID once, the registry type, and the panel keys that operate each function.

The ACC throttle keeps its function label above larger **Direction**, **+**, and **−** buttons. Its relative command value remains visible in the slider handle. Relative step keys on engines and accessories share tap/hold behavior: quick same-direction taps increase the next held rate, up to magnitude five. Holding repeats that rate until release. Finger movement inside the key preserves the hold; leaving the key cancels it. Release centers the slider and stops repetition without sending a zero relative-speed command.

For the Smoke Fluid Loader, Lights use numeric 9 On and 8 Off. Because reliable light state is unavailable, separate On/Off buttons do not pretend to indicate feedback. The Fluid Boom control is spring-centered **−5…+5**, with its current relative command value in the handle. Tap the trough to send the relative command at that position, or drag and hold to repeat it. Release returns the thumb to zero immediately and stops repetition without sending a zero relative-speed command. Dispense sends Brake.

On Deck, **Controls** and **Info** keep the full-width accessory image. Selecting **ACC** uses a smaller image beside a full-height vertical boom throttle. Direction, +, and − keep their font size while giving more height to the trough. The pane's joystick follows the visible slider: left/right for a horizontal slider, up/down for a vertical slider. The other axis controls direction when a Direction key is available. Returning the Deck joystick to center stops repetition without sending an unnecessary RELATIVE_SPEED 0 command.

<img src="screens/deck-boom.png" width="900" alt="Deck Fluid Boom ACC tab with its full-height spring-centered throttle and smaller artwork">

<img src="screens/operating-smoke-loader.png" width="280" alt="Smoke Fluid Loader Lights, Dispense, and horizontal relative boom control"> <img src="screens/operating-smoke-acc.png" width="280" alt="Smoke Fluid Loader ACC tab with full keypad and throttle"> <img src="screens/operating-smoke-info.png" width="280" alt="Smoke Fluid Loader Info with overall ID, registry type, and command-key table">

### AMC2 motors and lights

**Motors** and **Lights** are separate tabs. Each channel has a vertical 0–100% slider with green On and red Off power icons above it. The whole channel uses a muted green background when on and amber when off. Off keeps the remembered slider level; On returns to it. Double-tap On to set 100%, or Off to set 0%, regardless of the previous value. An off channel's slider is dimmed but remains movable; moving it turns the channel on at the new level. Slider commands are sent on release.

The AMC2 controls fill the available height above the scope buttons. Taller screens get longer sliders; shorter screens compress the panel. Deck omits the large board image and uses smaller square power keys to leave more slider travel.

**Synchronize** raises the slower motor to the faster motor's speed while preserving its direction. It is below the motor controls on Pi/Mac; Deck labels it **Sync** and places it between the two motor panels to free their lower space for longer sliders. Off motors count as zero, regardless of their remembered slider level. The button is disabled whenever their running speeds already match, including both off or both at 100%.

**Info** is a third tab beside Motors and Lights. Its fixed layout shows editable name/number plus read-only AMC2 configuration, board information, and firmware without a scroll panel. On compact screens, the fields are arranged more tightly to keep them visible above the footer. **Configure**, right-aligned in the tabs row on Deck and beside the image on Pi/Mac, is a button that opens the current AMC2 configuration options, including output type and restore-on-power-up settings. Double-clicking, double-tapping, or holding an accessory image opens its Info tab; this applies to AMC2, Sensor Track, and configured Operating accessories. On Deck, **B** returns from AMC2 Motors, Lights, or Info to its roster through the same Back flow as other accessories. **Menu** opens Options and returns to the same AMC2 tab when Options closes.

<img src="screens/amc2.png" width="280" alt="Pi AMC2 Motors tab with vertical sliders and remembered On/Off levels"> <img src="screens/amc2-lights.png" width="280" alt="AMC2 Lights tab with four separate lamp controls"> <img src="screens/amc2-info.png" width="280" alt="AMC2 State Info with identity and underlying configuration">

<img src="screens/deck-motors.png" width="900" alt="Deck AMC2 motor controls with smaller power keys, longer sliders, and Sync between the panels">

### IR Sensor Track

The **Action** tab contains the available track actions, with paired Right ➟ Left and Left ➟ Right entries aligned in columns. On Deck, the track image is hidden and the options use tighter spacing so more fit; the list scrolls if needed. Pi/Mac retain the track image. The selected action has a filled background. The **Info** tab sits beside Action and shows editable name/number, current configuration, board information, and firmware in the same page. Leaving an Info tab with unsaved changes prompts you to keep editing or discard the draft. There is no redundant Configure button for the action list.

<img src="screens/sensor.png" width="280" alt="Pi IR Sensor Track Action list with aligned directional labels and the track image"> <img src="screens/sensor-info.png" width="280" alt="Sensor Track State Info including action configuration and firmware">

<img src="screens/deck-sensor.png" width="900" alt="Deck Sensor Track options without the large image, beside an independently usable engine pane">

### Add an accessory

**Add…** opens a compact, centered panel for TMCC ID, Road Name, and Road Number over the disabled roster. It follows the Add Switch layout, with instructions below the title and equal-size Cancel and Add Accessory buttons below the fields. For a TMCC/Command Control accessory, follow the PROGRAM-mode tip before **Add Accessory**. That action sends SET ADDRESS and writes the identity fields. If the road number is blank, it follows the entered TMCC ID when that ID loses focus or is accepted from its keypad. Once you supply your own road number, later ID changes preserve it.

<img src="screens/accessory-add.png" width="300" alt="Add Accessory with address, name, number, and programming instructions">

## Switch Operations

Search the switch roster by name, road number, or TMCC ID. Sort with **TMCC ID / Name / Road #**, initially TMCC ID. The **All / Thru / Out** tabs filter by reported position and update as switch feedback arrives. Enable **Show Unnamed** to include records that are not user-defined. Where known, LCS module information appears under the road name.

Large Switch and Route rows use enlarged badges at the left, with the reported state centered below. The larger name wraps above and beside the right-aligned action keys instead of scrolling. Small Switch and Route rows retain marquee scrolling.

Switch and Route state tabs remain visible when empty and show **None found** in the roster. Empty Engine/Train and Accessory type tabs are hidden instead.

Use **Row Height** to choose **Small** or **Large**. Row text and buttons resize together. The choice is shared by the Acc, Switch, and Route rosters and saved locally across restarts. Small is the default; older saved Medium choices migrate to Small. Open the pinned **Options** tab for Row Height and Show Unnamed, where available. The panel overlays the roster so you can preview changes immediately while the tiles remain disabled and dimmed. Use `-row-height small` or `-row-height large` to select an initial size at startup.

- Tap **Thru** for the straight path or **Out** for the diverging path. The selected action and rounded **SW** badge use green for Thru and amber for Out. Unknown state uses a neutral badge and highlights neither action. Unselected buttons retain their standard background.
- Double-tap the body of a tile to toggle the switch. An unknown switch goes to **Thru**. Swipe to scroll.
- Tap the pencil **Edit** key to change the road name or number, then **Save**. On the Pi, tap **Road Name** for the on-screen keyboard or **Road Number** for the four-digit keypad. **Add Switch** also opens a numeric keypad for its TMCC ID. Hold **Clear** for three seconds to clear the record.
- Tap **Add…** to create a record. For a Lionel Command Control switch, follow the PROGRAM-mode instruction before adding. If its address belongs to an ASC2 switch port, programming is disabled: the Command Control checkbox is unchecked/disabled and the action becomes **Save** for identity fields. **Set** is also disabled for ASC2 switch ports on the roster/keypad.

<img src="screens/switch-roster.png" width="225" alt="Switch roster"> <img src="screens/switch-keypad.png" width="225" alt="Switch keypad with Close and Set"> <img src="screens/switch-edit.png" width="225" alt="Edit Switch"> <img src="screens/switch-add.png" width="225" alt="Add Switch">

<img src="screens/switch-overwrite.png" width="225" alt="Switch Overwrite"> <img src="screens/switch-road-number.png" width="225" alt="Switch Road Number"> <img src="screens/switch-address-editor.png" width="225" alt="Switch Address Editor">

<img src="screens/switch-road-name-touch.png" width="420" alt="Switch Road Name touchscreen keyboard">

## Route Operations and Route Builder

The roster shows **Aligned** or **Unset** when alignment is known. Rounded **RTE** badges use green for Aligned and amber for Unset; unknown alignment has a neutral badge and blank status. Sort with **TMCC ID / Name / Road #**, initially TMCC ID. **All / Aligned / Unset** tabs filter the roster rather than changing its sort order. Tap **Align** or double-tap the body of a tile to align the route. Swipe to scroll the roster. **Add…** sits to the left of the title. The unused Set-key position remains blank to align search controls across scopes.

After you request alignment, the route row blinks until it reports **Aligned** or the request times out. This feedback appears on every platform. In Large, Aligned/Unset sits centered below the ID badge; equal-width Align and Edit keys are right-aligned below the name, with extra space between them. A long name wraps around the button area.

The **Options** tab opens Row Height above the roster tiles. The selector uses the same saved **Small** or **Large** setting as Switches and resizes row text and buttons together.

1. Tap the pencil **Edit** key on a route, **Add…** on the roster, or **Route Builder** in the title menu.
2. Enter the route TMCC ID (1–98), name, and route number. Tap a field on the Pi for its keyboard or keypad.
3. Use **Add…** to pick elements. A route holds up to 16 elements.
4. Tap an element to select it. Set a turnout to **Thru** or **Out**. Double-tap an Out tile, or double-tap or hold **Out**, to flip the left/right diagram. This edits the route element. **Move Left** and **Move Right** change its position in the sequence.
5. **Remove** deletes the selected element from the draft. **Clear All** empties the draft's element list. **Save** writes the route. Holding the footer **Clear** clears the stored record. **Cancel** leaves the editor and prompts before discarding unsaved changes.

While a route is being edited, its roster Add and Search/Sort actions are disabled. Deck gives Route Name more width than the ID/number fields and keeps the editor inside its originating pane. See [Steam Deck controls](#steam-deck-controls) for the Route Builder's physical bindings.

<img src="screens/route-roster.png" width="225" alt="Route roster"> <img src="screens/route-keypad.png" width="225" alt="Route TMCC ID keypad"> <img src="screens/route-builder.png" width="225" alt="Route Builder with three-rail element graphics"> <img src="screens/route-picker.png" width="225" alt="Add to Route element picker">

<img src="screens/discard-changes.png" width="225" alt="Keep Editing or Discard confirmation">

<img src="screens/route-roster-large-pi.png" width="280" alt="Pi Large Route roster with wrapped titles, state below each badge, and matching Align/Edit keys"> <img src="screens/switch-roster-large-pi.png" width="280" alt="Pi Large Switch roster with wrapped names and evenly spaced Thru/Out/Edit keys">

<img src="screens/deck-rosters-large.png" width="900" alt="Deck Large Switch and Route rosters in separate panes">

<img src="screens/route-address-editor.png" width="225" alt="Route Address Editor"> <img src="screens/route-name-touch-keyboard.png" width="225" alt="Route Name Editor"> <img src="screens/route-number-editor.png" width="225" alt="Route Number Editor">

## Manage PyTrain

Open **Manage PyTrain** from the title menu. The panel shows the layout name, local IP, and PyTrain version. A client also shows the server version when available.

- Hold **Reload Database** for one second to resync the Base 3 database. **Reloading…** flashes while the sync is active.
- **Reload Accessories** and **Refresh Images** update their respective data and briefly display a status message.
- **Button Haptics**, under Local Feedback, enables local feedback for accepted on-screen actions, including touch-keyboard/keypad keys, tabs, checkboxes, and combo choices. Canceled drags, disabled keys, held repeats, physical keyboard activation, and ordinary physical controller buttons remain silent. Discrete slider drags acknowledge changed integer values; relative sliders request stronger clicks farther from neutral, and Deck quilling-pad movement has 16 requested gain levels. Level feedback is capped at 20 requests per second per output channel. These are output requests; perceived strength and separation between levels still need device checks. The Button Haptics control is hidden or disabled when no supported output is available; its saved preference is retained when hardware becomes unavailable. See [Local button haptics](HAPTICS.md) for coverage and platform limits.
- **Controls & Bindings**, on Deck, opens the profile-aware physical-control guide.
- **Logging** and **Debugging** show their active state with checkboxes. Choose **Local** or **All** before a maintenance action to target this node or the layout's PyTrain nodes.
- **Restart**, **Reboot**, **Update PyTrain**, **Upgrade Pi OS**, **Quit**, and **Shutdown** require a three-second hold. The progress bar fills across the top of the key and turns amber during the final half-second. Stop trains before actions that interrupt control.

You can close Manage PyTrain while a sync or refresh is in progress; its watcher continues to report completion without holding the GUI open. Deck shows a scrollbar and one directional **↑ More Above** or **↓ More Below** hint. The hint follows the last scroll direction midway through the panel. X closes Manage PyTrain with the default profile.

<img src="screens/manage.png" width="300" alt="Manage PyTrain with database, logging, local feedback, and maintenance controls">

<img src="screens/deck-admin.png" width="900" alt="Deck Manage PyTrain with a directional scroll hint, its own emergency header, and the other pane visible">

## LCS Device Manager

Open **LCS Device Manager** from the title menu or **LCS…** in Switches or Accessories. When a selected roster entry belongs to an LCS module, **LCS…** opens the owning module's reported configuration. A message identifies the selected port and the module's base address: configuration applies to the whole module. If several modules serve that entry, choose the intended module from the presented list. Without a known association, the module-type chooser opens.

**My Modules** shows modules that have reported themselves. **Row Height**, beside the **My LCS Modules** title on the right, changes the row height and text size using the same saved Small or Large preference as the Acc, Switch, and Route rosters. The startup `-row-height` option applies here too. Sort with **TMCC ID**, **Module Type**, or **Scope**.

To configure a module, select its type and tap **Next**. The first page shows **AMC2**, **ASC2**, **BPC2**, **IR Sensor Track**, and **STM2** together. On Deck, this is a fixed page: all five touch targets, the selected module's warning, and **Cancel / My Modules / Next** remain visible without scrolling. Pi retains its portrait arrangement. Selecting BPC2 displays the warning that configuration switches every track-block relay off; turn the intended blocks back on afterward.

Choose the base TMCC ID and mode, then review the assigned addresses, any overlaps, and the options for that device. Changing the address recalculates the current assignment and overlap information. A mode change updates the base-ID field to its valid range while preserving unfinished typed input. Late module discovery fills untouched settings and becomes the initial draft, leaving deliberate edits intact. Follow the programming instructions on **Review and Configure** before tapping **Configure**. Use **Back** to revise a choice or **Cancel** to leave.

The device details, Options, Review and Configure, and My Modules pages still scroll when their contents exceed the available height. Their footer stays visible. On Deck, drag with a finger, use the pane's joystick or trackpad, or follow the single **↑ More Above / ↓ More Below** hint and scrollbar. The fixed module-type page does not pan in response to those scrolling controls. On scrolling configuration pages, the controller highlight follows its choice and clips to the visible body as you scroll with a finger. Review and Configure uses larger manual-step text, status feedback, and action buttons, with additional spacing on tall screens. Sending Configure and waiting for its response do not block scrolling or the other pane.

<img src="screens/lcs.png" width="280" alt="Pi LCS chooser with all five module types and the BPC2 warning"> <img src="screens/lcs-modules.png" width="280" alt="My LCS Modules inventory">

<img src="screens/deck-lcs-chooser.png" width="900" alt="Deck fixed LCS chooser showing all five module types, the selected BPC2 warning, and Cancel, My Modules, and Next">

<img src="screens/lcs-device.png" width="225" alt="LCS device address and mode"> <img src="screens/lcs-options.png" width="225" alt="LCS configuration options"> <img src="screens/lcs-review.png" width="225" alt="LCS Review and Configure">

<img src="screens/deck-lcs.png" width="900" alt="Deck LCS device details with a scrolling body and fixed Cancel, Back, and Next footer">

<img src="screens/deck-lcs-modules.png" width="900" alt="Deck My LCS Modules with the shared Row Height preference beside the title and module sorting below">

<img src="screens/deck-lcs-from-port.png" width="900" alt="Deck LCS configuration opened from an ASC2 port, identifying the entire module and its base address">

<img src="screens/deck-lcs-review.png" width="900" alt="Deck LCS Review and Configure with programming instructions above the fixed footer">

## Steam Deck

A Steam Deck installation opens a single **1280 × 800** Qt window with two independent cab panes. Each pane can show a different scope, engine, accessory, or editor. The focused pane has a cyan border and starts on the right. Touching a pane or using a focus binding changes focus; most face-button actions apply to that pane, while each joystick and trackpad has its own pane target.

Engine and Train operating panels place active targets in a scrollable column to the right of the throttle. Train-linked cars appear in that column. The engine image has more height, control keys are slightly shorter, and the scope bar is more compact than on Pi. Pi and regular Mac layouts retain their portrait arrangement. Deck accessory motor panels and vertical relative throttles also use the available height rather than reserving space for a large board image.

Every Deck roster has a beveled **Search/Sort** key. Its lower caption shows the selected sort order. The pane-sized panel contains the familiar search field, address/keypad controls, and TMCC ID / Name / Road # sorting. Closing it retains the query and order. An active query and clear key appear beneath the roster title. Pi/Mac keep these controls inline. Filter tabs can scroll horizontally and reserve scrollbar space only when needed; Options stays pinned beside them. The vertical scrollbar and its gutter appear only when the roster overflows. A fitting Engine, Train, Switch, Route, or Accessory list uses that width for its rows. This includes a short Train list after filtering or changing category.

<img src="screens/deck-roster-overflow.png" width="900" alt="Deck fitting Train roster without a vertical scrollbar or gutter beside an overflowing Engine roster with a scrollbar">

<img src="screens/deck-search-sort.png" width="900" alt="Deck Search/Sort panel confined to its originating pane below All Stop">

<img src="screens/deck-rosters-small.png" width="900" alt="Deck Small Switch and Route rosters with compact actions and more entries visible">

### Steam Deck controls

The defaults below describe the bundled controller profile. Context can change a key's action; the in-app **Controls & Bindings** guide shows the resolved assignments for your loaded profile. It opens to the current roster, operating page, or editor context. For example, **A** operates an engine's Sequence Control on Controls, but confirms an Info choice in its editor.

| Control | Default behavior |
| --- | --- |
| Left / right joystick | Operates or navigates its corresponding pane. On an engine, up/down adjusts throttle and left/right controls direction. Relative sliders follow their visible horizontal or vertical orientation. |
| Left / right trackpad | Quilling horn for its pane where supported; scrolls supported long panels while they are open. |
| L3 / R3 | Focuses the corresponding pane. Press again when that pane is already active to open contextual Help. |
| L3 + R3 | Opens Controls & Bindings. |
| L1 + R1 | Layout-wide All Stop. |
| Menu (three lines) | Toggles a roster or its Options/previous operating page as appropriate. From Switch, Route, and Accessory rosters it opens Options; press again to return to the previous filter, or All if none is known. |
| A / B / X / Y on an engine | Sequence Control / Bell / Reset / Horn. X and Y repeat where supported. |
| D-pad on an engine | Up Boost, Down Brake, Left Smoke Down, Right Smoke Up. |
| L2 / R2 on an engine | Shutdown / Startup, with supported short/held variants. On BPC2/ASC2 they operate Off/On immediately. |
| B on accessory operating pages, including AMC2 and TMCC | Back. From Options, returns to the previously open accessory page. |
| D-pad Up/Down in a roster | Changes the highlighted row; A or Right normally selects it. Switches use A/Right for Thru and X/Left for Out. Y opens the highlighted Switch or Route editor. |
| A in an editor with an available Save/Apply action | Saves or applies when A has no existing panel action. Info choice confirmation, Add to Route, LCS Next/Configure, and Route Builder Thru keep their specialized A assignments. |
| X in an editor or popup | Close/Cancel, preserving unsaved-edit confirmation where applicable. |
| B in an editor or popup | Back; when no Back action is present, follows the current popup's Cancel/Close action. Info choices and Add to Route cancel without applying the highlighted item. Route Builder retains its context-specific B action below. |

Tapping a roster tile or one of its action/Edit buttons selects that entry on every platform. Its light-blue border remains when you return; background colors continue to show operating state. Changing a roster's category tab keeps the highlight only if that entry remains visible. Otherwise the first visible entry becomes the selection; an empty category has no actionable target. A hard-button action applies to the displayed highlighted row.

On BPC2/ASC2 roster rows, **A or D-pad Right** turns the highlighted output On; **X or D-pad Left** turns it Off. **B** holds a supported ASC2 output On until released; **Y** opens the record editor. These operating keys leave the roster visible. The tile turns green and selects On while Hold is active, then returns to Off on release. Received feedback updates the tile without replacing its pressed key.

In Info choice fields, D-pad Up/Down highlights an option. **A or Right** applies it; **B**, **X**, or **Left** cancels the choice without applying it.

In LCS configuration, D-pad Up/Down moves the highlight, **Right** marks a choice, and **Left** undoes the last mark. **A** invokes the displayed **Next** or **Configure** action using the chosen settings, or **Close** on My Modules. **B** invokes **Back** where that action is available. On My Modules, **Right** opens the highlighted module's configuration.

On the Sensor Track Action page, Up/Down previews a highlighted option. **A or D-pad Right** applies it and returns to the roster. **X or D-pad Left** cancels and returns without changing the previous option. **B** returns to the roster.

In **Add to Route**, D-pad Up/Down highlights a candidate, **A or Right** adds it, **Y** clears the highlight, and **B**, **X**, or **Left** cancels back to Route Builder without adding the highlighted item. A nested search keyboard or keypad owns its input before the parent picker.

In Route Builder, D-pad Left/Right and the pane's joystick Left/Right select an element. Hold **L1 or R1** while moving the joystick horizontally to reorder it. **Y** sets the selected switch element Out; **A** sets it Thru; **B** flips an already-Out element between its left/right drawings. **X** uses Cancel and its unsaved-edit guard. These edit the draft rather than sending turnout commands.

<img src="screens/deck-route-builder.png" width="900" alt="Deck Route Builder in one pane while an engine remains visible in the other">

### Controls & Bindings

Open the guide from **Manage PyTrain**, the configured help chord, or another press of the active pane's joystick. It opens to the appropriate tab and puts the current roster, operating panel, or editor context first. Its two columns have a subtle divider, a scrollbar, and one arrowed More Above/Below hint. Both original All Stop keys stay visible and operational.

Swipe vertically or use either joystick up/down to scroll. Either joystick left/right or D-pad Left/Right changes tabs; a stick must return to center between tab changes. D-pad Up/Down pages through the content. X closes with the default profile and restores the existing page and pane focus.

<img src="screens/deck-help.png" width="900" alt="Two-column Deck Controls and Bindings guide opened to the Accessories context below both emergency headers">

<img src="screens/deck-help-editor.png" width="900" alt="Profile-driven Dialogs and Admin Help with generic A Save/Apply, X Cancel/Close, and B Back assignments">

<img src="screens/deck-help-route-picker.png" width="900" alt="Help opened from Add to Route, showing A/Right Add, Y Clear, and B Back to cancel without applying">

Both Qt and the legacy Deck frontend use the same JSON profile format. Copy [steam_deck_default.json](../../src/pytrain/gui/controller/steam_deck_default.json), customize the copy, and launch with `-controller-profile /path/to/my-deck.json`. Restart to load it. Operating commands, axes, touchpads, chords, context-specific actions, and `ui` navigation roles are configurable; there is no graphical binding editor. The guide is generated from the resolved profile, including custom assignments. [BUTTON_INPUT.md](BUTTON_INPUT.md) describes the format and input behavior in more detail.

### Installation and device checks

Use the source/Conda launch command above, or launch an installed package with `PYTRAIN_PLATFORM=steamdeck` or `-deck`. An external Flatpak must include the Qt extra/platform plugins and preserve controller/device access; this checkout does not contain its manifest. Software screenshots and native Qt tests do not verify physical touch precision, haptic strength, SteamOS-reserved controls, Gamescope behavior, or the installed package. See the [controller test plan](STEAM_DECK_CONTROLLER_TEST_PLAN.md) for physical checks and the [handoff](STEAM_DECK_HANDOFF.md) for implementation history.

The legacy frontend remains available with `-legacy` or `PYTRAIN_LEGACY_GUI=1`.
