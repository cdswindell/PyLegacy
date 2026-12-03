# PyCab and PyControls handoff

Prepared December 2, 2026, for continuing work from another location.

## Start here

- Repository: https://github.com/cdswindell/PyLegacy
- Active branch: `qt-ui-rearchitecture`. Continue on this branch; do not switch to
  `master` merely because it is the user's general default.
- Latest code/documentation fix before this handoff: `07a902c03`.
- All work through that commit was committed and pushed. This handoff is being
  added in a subsequent commit on the same branch.
- macOS working checkout: `/Users/davids/Documents/dev/PyLegacyEnv/PyLegacy`.
- The chat's attached worktree was
  `/Users/davids/.codex/worktrees/merge-master-into-qt/PyLegacy`, but the actual
  implementation work was done in the working checkout above. Do not accidentally
  resume in the older worktree.
- Read the current `AGENTS.md` before changing anything.

At the new location, use the appropriate checkout and virtual environment:

```sh
git fetch origin
git switch qt-ui-rearchitecture
git pull --ff-only origin qt-ui-rearchitecture
git status --short
python -m pip install -e '.[qt-gui]'
```

Preserve any local changes before switching or pulling. The editable installation
ensures the launchers use this checkout. Fully quit and restart the GUI after
pulling QML changes; a running application retains its previously loaded QML.

## Current result

PyCab and PyControls share a selective HP-calculator-inspired key appearance.
The user likes the result on the Mac. The Pi also renders the pressed-key fix
correctly after updating and restarting.

The agreed visual rules are:

- Use beveled keys on the Control and Speed/Volume operating keypads, including
  the accessory ACC keypad in PyCab and PyControls.
- Keep Add, Reset, and All Stop beveled as explicit exceptions.
- Use simpler buttons for navigation, sorting, Admin, wide actions such as
  Thru/Out, Info editable fields, Clear, and the address-entry keypad.
- Never bevel the sides. Use only the upper edge and lower caption facet.
- Put keypad captions such as digits, Boost, Brake, and coupler labels on the
  lower bevel. Aux identifiers remain on the main face; Aux sublabels occupy
  the lower bevel.
- Use subtle perspective only on lower-bevel captions. Main-face labels and
  combo text remain flat. Tabs remain unbeveled.
- Retain the approved icon assets, including the front/rear coupler relief PNGs.
- When pressed, omit the center glow completely, dim the lower caption, remove
  its raised text effect, and preserve the small downward motion.
- Beveled keys must not acquire a cyan outline from focus or selection.
- Do not implement haptic or sound feedback. The user explicitly declined it;
  the Pi displays do not have speakers.

The final tab adjustment reduces the cab tab spacing from 6 to 3 pixels. At three
columns, each tab gains approximately two pixels of width, giving Speed/Volume
more room without widening the panel or changing tab height.

## Recent commits

| Commit | Change |
| --- | --- |
| `07a902c03` | Ruff formatting of the Python example in the layout documentation |
| `cd393f704` | Slightly wider cab page tabs |
| `f90ce5b27` | HP-style pressed shading and removal of beveled-key focus outlines |
| `7707bab1b` | Narrow spelling suppression for the socket API name in a discovery test double |
| `43a14a61b` | Merge of `origin/master` into this branch, without conflicts |
| `26b694b34` | Restrict bevel styling to operating keypads and Add/Reset/All Stop |
| `6660d541c` | Consistent caption bands, icon clearance, Aux sublabels, larger address-dialog labels |

The master merge includes `b6c65a066`, which adds UDP-first Base3 discovery with
legacy TCP scanning as a fallback. This is separate from PyTrain server mDNS
service discovery.

## Earlier completed work to preserve

### PyControls startup and layout

- Public class: `QtControlsGui`, replacing the earlier `QtLayoutGui` naming.
- Launcher: `pycontrols`; `pycontrols-qt` also exists. The old discussion used
  `pylayout`/`pylayout-qt`, so do not copy those names into new instructions.
- Single-dash startup options are supported. Double-dash aliases remain accepted.
- The panel dropdown is sorted alphabetically. First-screen lookup is case
  insensitive and accepts supported panel keys/display names.
- `QtControlsGui(first_screen="Routes")` supports use from a buttons file.
- The default control scale is `1.0`, matching the old GUI's `make_gui.py` default.
- Pi fullscreen dimensions are detected from the device at runtime; explicit
  width and height are unnecessary there.
- Multiple independent layout panes are supported.

Examples:

```sh
pycontrols -server SERVER_IP -first-screen Routes -columns 1
pycontrols -server SERVER_IP -windowed -width 480 -height 800
```

```python
from pytrain_ui.qt import QtControlsGui

controls = QtControlsGui(first_screen="Routes", columns=1)
```

Use the surrounding buttons-file/runtime conventions when embedding the class;
this is the construction API, not a replacement for runtime initialization.

### Rosters and operating panels

- Runtime Columns selection is shared across the five tile roster panels and
  saved locally. `-columns 1` through `-columns 4` supplies an initial preference.
- The actual maximum is constrained by available panel width and measured text,
  badges, images, and padding. Small Pi panels offer at most two columns; larger
  panels can offer up to four.
- Fewer columns enlarge road names and tile content independently of the global
  scale. Names may wrap to two lines. Design assumptions include 32-character
  road names and four-digit road numbers.
- Road numbers follow names with a `#`, suppressing leading zeros.
- Operating Accessories supports columns and accessory thumbnails.
- State updates preserve the active tile and scroll position.
- Show Unnamed appears only for Power Districts, Switches, and Accessories;
  it does not apply to Routes or Operating Accessories.
- Tile state text belongs at the bottom of the TMCC ID badge. Operating
  Accessories only presents an overall power state when a single power control
  clearly defines it.
- Tile scrolling and its scrollbar/gutter are only needed when tiles overflow.
- Operating-accessory controls sit directly below their image.
- Fixed operating panels/keypads must fit their available space without being
  placed in scrolling panels. StateInfo must never scroll in any scope.
- Shared headings, tabs, motor controls, accessory keypad artwork, Back/title
  rows, Launch Pad controls, and Admin typography were enlarged for the 5-inch Pi.
- Launch Pad control buttons fit in one row; status text was enlarged to a
  60-pixel base size. Siren/Klaxon use their animated assets during operation.
- Admin uses two columns, larger controls and network information, more spacing,
  and a hold-to-Quit action. All Nodes broadcasts Quit through the existing runtime.

### Discovery investigation

A Pi Wi-Fi client temporarily could not discover an Ethernet-connected PyTrain
server, although an explicit server address worked and a Mac could discover it.
Packet capture showed the Pi's mDNS request and the server's response. Discovery
then worked, including after reboot. The user requested leaving it alone.
Do not reopen that investigation without a new failure report.

## Verification already completed

For `f90ce5b27`, the pressed-state change passed:

- Full unit suite: 11,107 passed, 35 skipped, 46 Qt GUI cases deselected.
- Full native Qt suite: 46 passed.
- PyCharm inspections of the modified test file: clean.
- Native rendering checks: darker center while pressed, dimmed bevel caption,
  unchanged neutral border, downward motion, and unchanged key dimensions.

For the tab-width change, the full unit suite and four relevant native Qt checks
passed. The subsequent documentation formatting fix passed repository-wide Ruff
lint and formatting checks and the full unit suite. Two existing pytest warnings
concern fixture/staticmethod decorator order in unrelated tests.

There are no known failing committed tests. A temporary extra focus-policy change
was investigated after a Pi screenshot showed an outline, then discarded when
the user discovered the Pi was running older code. It is not part of the branch.
Do not reapply it without fresh evidence.

## What remains

There is no outstanding authorized feature implementation at handoff. These are
follow-up validation and maintenance items:

1. Pull the latest branch and confirm the slightly wider Speed/Volume tab looks
   comfortable on the physical Pi. The user confirmed that updating removed the
   Brake outline; the final tab-width adjustment has not yet received an explicit
   Pi visual confirmation.
2. Continue checking readability on the actual 5-inch screen. VNC enlarges the
   image and is not sufficient to judge physical label size or touch comfort.
3. If further visual refinement is requested, evaluate small lower captions,
   empty lower bands on text-only keys, mixed coupler-caption wrapping, and the
   vertical Master/Blend/Effort icon details. These were design observations,
   not authorization for more changes.
4. Refresh stale passages in `doc/qt-layout-controller.md`. It still mentions
   scrolling accessory keypads/short windows, three-column roster limits, and
   single-line scrolling road names, despite later fixed-layout, up-to-four-column,
   and two-line-name work. Audit the implementation before rewriting those
   passages. The final Ruff fix only changed quote formatting in an example.
5. If a reported visual issue cannot be reproduced, verify the running launcher,
   imported package path, checkout revision, and a complete application restart
   before changing shared QML. That resolved the last Pi outline report.

Do not add more startup options casually. The user's priorities are a simple GUI,
readability on small physical displays, runtime adjustment, and few startup knobs.

## Files most likely needed next

| File | Purpose |
| --- | --- |
| `src/pytrain_ui/qt/qml/ButtonFace.qml` | Shared flat/beveled background, glow, border, pressed displacement |
| `src/pytrain_ui/qt/qml/BevelCaption.qml` | Lower-caption perspective, dimming, text relief, displacement |
| `src/pytrain_ui/qt/qml/FunctionButton.qml` | Operating key artwork, captions, hold/repeat behavior |
| `src/pytrain_ui/qt/qml/CabButton.qml` | General action buttons and explicit bevel opt-in |
| `src/pytrain_ui/qt/qml/CabView.qml` | Cab keypads, Reset, tab spacing, shared layout |
| `src/pytrain_ui/qt/qml/AccessoryCabKeys.qml` | Accessory operating keypad |
| `src/pytrain_ui/qt/qml/PanelMetrics.qml` | Shared action-label/icon sizes and caption-band metrics |
| `src/pytrain_ui/qt/qml/LayoutTiles.qml` | PyControls tile layout, columns, scrolling |
| `src/pytrain_ui/qt/qml/StateInfoView.qml` | Fixed Info layout and editable fields |
| `src/pytrain_ui/qt/controls_gui.py` | Public QtControlsGui embedding API |
| `src/pytrain_ui/qt/pycab.py` | Shared startup options |
| `src/pytrain_ui/qt/pycontrols.py` | PyControls launcher |
| `tests/ui/test_qt_layout_native.py` | Real PyControls layout, key geometry, and pressed rendering |
| `tests/ui/test_qt_gui_startup_window.py` | Real cab startup, key geometry, and styling scope |
| `tests/ui/test_qt_keypad_pointer.py` | Address-entry pointer behavior and footer sizing |
| `doc/qt-layout-controller.md` | Existing startup and layout documentation; contains stale passages |

## Required workflow for the next agent

- Read and obey the current `AGENTS.md`, including American English, import rules,
  shutdown behavior, specific subscriptions, gestures, and fixed StateInfo layout.
- The user explicitly requires checking formatting before every commit. Run both
  repository-wide Ruff checks; Python examples in Markdown are checked too.
- Run the full unit suite after changes. Run relevant native Qt checks for QML
  changes; broader shared-control changes warrant the full native Qt suite.
- Run every modified/new test. Inspect every modified/new test file with PyCharm,
  including warnings and weak warnings, and fix all findings. Use only narrowly
  justified suppressions. Avoid stale inspection copies/caches when rechecking.
- Native tests embed Python child programs in raw string literals. If formatting
  those children, preserve compatible outer/inner triple-quote delimiters and
  parse the resulting test file before running it.
- Do not issue live train commands during tests. Use the existing fake runtime
  and mocked transport fixtures.
- Commit and push completed, verified work on this branch and tell the user the
  commit hash so the Pi can pull it. Be explicit about any unverified behavior.

From the macOS checkout, using its existing sibling virtual environment:

```sh
../bin/python -m ruff check .
../bin/python -m ruff format --check .
../bin/python -m pytest
PYTHONPATH="$PWD:$PWD/src" ../bin/python -m pytest -o addopts= -m qt_gui -q
```

The last command runs the separately marked native Qt tests; the default pytest
configuration deselects them. Use the equivalent virtual-environment interpreter
at the new location.
