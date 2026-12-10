# PyCab-Qt extraction ledger

Source Qt merge: `497bf9f9d9395e149d3588382d55a36a1ce617d1`.
Destination master: `78325d1fea705b90029324aeffab45c0262b3fdd`.
The original `qt-ui-rearchitecture` branch is retained. Master is not changed by this PR.

`file-dispositions.json` records each original delta and its source. The core PR
includes all shared runtime/protocol/state fixes, registry definitions, matching Tk
consumers, shared controller models, and corresponding regressions. Qt source,
Qt tests and presentation documentation are extracted to PyCab-Qt. The checkout
`cli/pytrain.py` sys.path workaround is omitted. Tk make_gui and its template retain
master behavior; PyCab-Qt owns Qt configuration and launch generation.

Shared APIs now live under `pytrain.accessories` and `pytrain.controls`. Legacy
imports remain compatible. Qt resolves accessory configuration from registry
metadata without loading Tk classes. Shared images/fonts remain packaged by core.

The no-GPIO distribution is renamed to `pytrain-ogr-nogpio`, with hardware and
GuiZero dependencies excluded. Install only one core variant in an environment.
Core tag releases no longer dispatch Flatpak releases; PyCab-Qt owns that trigger.

Run `tox -p` or `pytest` for the default suite. Run `tox -e tk-gui` or
`pytest --tk-gui tests/gui` for Tk tests. Shared models remain in the default suite
under `tests/controls`. Qt tests are owned by the new repository.

Python 3.11–3.14 is the compatibility target. Local verification does not substitute
for hardware/platform acceptance. Preserve accessory configuration and custom
engine images in the cache; no destructive cache/settings migration is performed.

Tk-specific CLI tests also require --tk-gui. The original Qt implementation
remains on qt-ui-rearchitecture; this PR adds no pytrain_ui namespace.
The GUI host can preserve its exact interpreter/module launch through
set_gui_restart_command. Local native GUI Update targets the GUI package;
Flatpak Update remains owned by the host launcher.

Validation: default core 8,104 passed / 35 skipped; explicit Tk suite 2,617 passed.
The two staticmethod-fixture warnings predate this migration. Both core variants
build, and a clean no-GPIO environment loads the runtime and all accessory types
without GPIO/Tk/GuiZero imports. PyCharm inspections are still being reconciled;
this is a draft PR, not a completed release or platform acceptance.
