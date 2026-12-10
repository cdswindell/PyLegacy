# PyCab-Qt extraction ledger

Source Qt merge: `497bf9f9d9395e149d3588382d55a36a1ce617d1`.
Destination master: `78325d1fea705b90029324aeffab45c0262b3fdd`.
The original `qt-ui-rearchitecture` branch is retained. Master is not changed by this PR.

`file-dispositions.json` records each original delta and its source. The core PR
includes all shared runtime/protocol/state fixes, registry definitions, matching retained Tk
consumers, shared domain models, and corresponding regressions. Qt source,
Qt tests and presentation documentation are extracted to PyCab-Qt. The checkout
`cli/pytrain.py` sys.path workaround is omitted. Tk make_gui retains the Pi launch forms; its retired Deck aliases are rejected.
PyCab-Qt owns handheld input, Qt configuration, and Qt launch generation.

Shared APIs now live under `pytrain.accessories` and `pytrain.controls`. Legacy accessory/model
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

Current validation results and test-file hashes are recorded in validation.json.

Both core variants build. A clean no-GPIO environment loads the runtime and all
accessory types without GPIO/Tk/GuiZero imports. Qt extraction is prepared locally;
its push is held until PR #27 is merged and the first new PyTrain package builds from that merge are complete. See RELEASE_DECISIONS.md:
core and GUI 3.0.0 are being considered, and no actual release versions are selected.
This PR is not a package release or physical platform acceptance.

The Tk Steam Deck interface and Controls help panel are retired. Controller input,
profiles, bindings, help labels, their four regression modules, and deckinfo.py move
to PyCab-Qt. The retained Tk accessory keypad and Qt mappings share only five
neutral panel identifiers in pytrain.controls.panel_types. PyTrain no longer
requires pygame. Its generic no-GPIO builder and packaging regressions remain in
core as scripts/build_nogpio.py and tests/test_nogpio_packaging.py.

Before merging, master was archived at tag archive/pre-pycab-qt (78325d1).
The release workflow was disabled during that push and then restored.
The root cli/pytrain.py remains byte-for-byte identical to master.
