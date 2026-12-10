# PyCab-Qt repository migration plan

Prepared December 9, 2026. Status: proposed plan; migration execution has not begun.

Move the Qt application to **`cdswindell/PyCab-Qt`**, published as **`pycab-qt`**, while retaining the **`pytrain_ui` import namespace**. Use the existing `pytrain-ogr-deck` distribution for the non-GPIO core dependency after correcting its dependency metadata and import boundaries. A third core distribution or separate core repository is unnecessary.

Keep the Tk/GuiZero application in PyLegacy and preserve its supported behavior. Tk deprecation, GUI redesign, and the deferred Operating Accessory Configurator are outside this migration.

This document authorizes no migration actions. It records the proposed file ownership, backports, configuration tools, validation, and release sequence for review. Creating repositories, changing production code or packaging, installing packages, publishing, and changing Flatpak release automation are future implementation steps.

## 1. Source baselines and destination reconciliation

The consolidation migration baseline is [`eaed639218d76cfb45cbeb932b0797db47655561`](https://github.com/cdswindell/PyLegacy/commit/eaed639218d76cfb45cbeb932b0797db47655561). Root reported 11,563 passing unit tests and 139 native scenarios verified across the complete-suite and affected reruns associated with that work. This does not mean a single clean invocation ran all 139 scenarios. Tests were not rerun for the read-only planning audit.

At the documentation handoff, the checkout head was [`c621c24bf924fc9ff194e6f50c037b87f51ffb3e`](https://github.com/cdswindell/PyLegacy/commit/c621c24bf924fc9ff194e6f50c037b87f51ffb3e), which adds the fixed Deck LCS chooser. Keep that subsequent Qt change in the extraction ledger. The core inventory below remains anchored to the consolidation baseline; refresh the ledger for any later approved changes before extraction.

| Audited reference | Commit or release |
| --- | --- |
| Consolidation migration baseline | `eaed639218d76cfb45cbeb932b0797db47655561` |
| Checkout head at documentation handoff | `c621c24bf924fc9ff194e6f50c037b87f51ffb3e` |
| Local `master` during the audit | `ab03787233ff3fc0822ee64b1bef9d3308b10767` |
| Local `origin/master` during the audit | `78325d1fea705b90029324aeffab45c0262b3fdd` |
| Current PyCab-Flatpak `master` inspected through GitHub | `f535feade2052591350a2393ff16437eee41a26c` |
| Latest published Flatpak inspected through GitHub | `v2.16.7`, published December 2, 2026 |

The local `master` was stale. The audited `origin/master` already contains:

- `b6c65a066`: Base3 UDP discovery before the TCP fallback.
- `eb4899fdb`: option-prefix parsing and the `-v` version alias.
- `78325d1fe`: the static engine-discovery callback.

The Qt baseline contains the UDP discovery change but lacks the latter two master changes. Refresh the destination before applying backports. Preserve its newer parser and callback behavior; do not replace complete destination files with the Qt snapshot.

The original comparison against local `master` identifies 41 changed `src/pytrain` paths. Two discovery paths are already incorporated in `origin/master`. A raw comparison against `origin/master` instead shows 40 paths, including the master-only `utils/argument_parser.py` difference. Track source changes and destination changes separately so that a reverse difference is never treated as a backport.

## 2. Non-GPIO core packaging

[The existing package manifest](../../pyproject.toml) and [Deck build script](../../scripts/build_deck.py) already build `pytrain-ogr` and `pytrain-ogr-deck` from the same source and version. The Deck override currently excludes only `rpi-lgpio` and `spidev`.

It still installs `gpiozero`, `colorzero`, `RPLCD`, `luma.oled`, `smbus2`, and GuiZero. The current variant therefore avoids native Pi GPIO drivers; it is not a truly GPIO-dependency-free core.

Metadata exclusions alone are insufficient:

- `src/pytrain/__init__.py` eagerly imports `Block` and the GPIO classes. `Block` imports `gpiozero`.
- `src/pytrain/cli/pytrain.py` eagerly imports `GpioHandler` and invokes it during shutdown.
- Qt imports some shared constants from actual Tk/GuiZero implementation modules.
- Configured accessory data and verification share a module with legacy GUI class resolution and construction.

Make hardware imports lazy, preserve the legacy public exports, and let core shutdown clean up already-owned GPIO resources without requiring GPIO packages to be installed. Keep ordinary cleanup failures best effort and retain genuine cancellation propagation. A request to use an unavailable optional subsystem should produce an actionable dependency message.

| Distribution | Proposed responsibility |
| --- | --- |
| `pytrain-ogr` | Preserve the existing Pi/core/Tk installation and its hardware dependencies. |
| `pytrain-ogr-deck` | Provide the same core source, including retained legacy source, with GPIO-facing dependencies excluded and optional subsystems imported only when used. Qt operation must not require Tk or GuiZero. |
| `pycab-qt` | Own `pytrain_ui`, QML, Qt-specific assets and configuration tools. Depend on a compatible released Deck core, PySide6, `pygame-ce`, and Pillow explicitly. |

Review every runtime dependency before trimming it. Removing GuiZero may remove the transitive dependency that currently supplies Pillow; the Qt artwork code needs an explicit Pillow dependency. The GUI package should own its Qt/controller/image dependencies rather than relying on unrelated core dependencies to supply them.

Do not co-install `pytrain-ogr` and `pytrain-ogr-deck`: both distributions own the same `pytrain` files. Start with a dedicated Qt environment containing `pycab-qt` and `pytrain-ogr-deck`. Existing Pi/Tk environments continue using `pytrain-ogr`.

If a Qt process must also host physical GPIO controls, settle that installation profile explicitly, for example through an optional GPIO extra on the Deck distribution. Do not solve that requirement by installing both core distributions. This choice does not require a third core distribution.

## 3. Repository and package ownership

Move all tracked `src/pytrain_ui/**` to PyCab-Qt. At the consolidation audit this is 203 tracked files: 60 Python files, 97 QML files, and the QML relief artwork. Retain `pytrain_ui` as the import namespace to preserve buttons-file imports and avoid an unrelated namespace migration.

Also move Qt-focused tests and native fixtures, Qt documentation, appropriate preview/reference assets, and Qt-specific CI. Keep protocol, state-store, shared model/profile, GPIO, and Tk regression tests in PyLegacy. Tests that span both packages should run in the GUI repository against installed core wheels; retain their core contract coverage in PyLegacy.

Make package discovery explicit. A pattern such as `pytrain*` also matches `pytrain_ui`; the core wheel must exclude that namespace. Each distribution must own only its intended Python namespace and console scripts. Build from clean source trees and inspect wheel contents before publication.

| Core PyLegacy entry points | PyCab-Qt entry points |
| --- | --- |
| `pytrain` and existing core tools | `pycab-qt` |
| `pycab`, retaining Tk behavior | `pycontrols-qt`; optionally `pycontrols` |
| `make_gui`, retaining Tk configuration | `make_pycab`, the proposed Qt configuration command |

Do not let both wheels install competing `pycab` or `make_gui` scripts. Update Qt documentation, desktop entries, generated launchers, and Flatpak commands to invoke an explicitly owned Qt entry point.

Give the new repository its own package metadata, SCM version file, license/notices, build/release configuration, and dependency declarations. Preserve source provenance to the original repository and exact extraction commits. A filtered temporary clone can preserve relevant history if desired; never rewrite the PyLegacy working checkout or published history as part of extraction.

### 3.1 Shared models and support currently under `pytrain.gui`

Qt currently consumes the following shared code. Expose it through GUI-independent core modules, with compatibility imports at the existing paths for Tk and user code.

| Current location | Required treatment |
| --- | --- |
| `gui.accessories.accessory_registry`, `accessory_type`, accessory definitions/bootstrap | Shared operation metadata, validation, registry, and types remain in core. |
| `gui.accessories.configured_accessory` | Separate configuration records, loading, verification, and operation assets from `GuiCtorSpec`, class resolution, and GUI construction. Keep legacy construction adapters with Tk. |
| `gui.controller.engine_add_session`, `route_draft` | Shared GUI-independent editing models remain in core. |
| `gui.controller.lcs_device_registry`, `lcs_id_map`, `lcs_sequence_builder` | Shared LCS device facts, occupancy, validation, and programming sequences remain in core. |
| `gui.controller.lcs_config_panel` | Extract `PRESS_DELAY`, `VERIFY_DELAY`, `VERIFY_POLL_DELAY`, `READBACK_TIMEOUT_MSEC`, and `SCOPE_LABEL`. Qt currently imports a Tk panel merely for these values. |
| `gui.controller.engine_gui_conf` | Extract `SENSOR_TRACK_OPTS`; this module currently imports a Tk gauge widget. |
| `gui.controller.steam_deck_input`, `control_labels`, `ui_bindings`, `accessory_bindings`, `steam_deck_default.json` | Shared profile parsing, routing, labels, and default bindings remain independent of either renderer. |

Suitable proposed neutral homes are `pytrain.accessories`, `pytrain.controls`, and `pytrain.configuration`. Final module names are routine implementation choices. Avoid importing Qt or Tk from the neutral models, and retain compatibility imports for the current Tk application and existing buttons files.

Keep common images and fonts in the core wheel initially, with a neutral resource API. This avoids duplicating or synchronizing shared assets across repositories. Preserve the changed PyCab icons and FreightSounds flag for Tk too. Qt-owned QML relief assets move with PyCab-Qt.

Resolve packaged assets through resource APIs rather than source checkout searches. Preserve existing cache and user-override precedence. Moving shared asset directories is not required for the initial extraction if a neutral resource API can expose them safely without importing Tk.

### 3.2 Public integration contracts

Document and test the initial supported interface between the distributions:

- PyTrain construction/current runtime access, startup-GUI registration, and main-thread ownership.
- `gui_owns_admin_lifecycle`, `admin_exit_requested`, `request_local_quit()`, `request_local_restart()`, `perform_gui_admin_action()`, and `server_version`.
- State-store reads and replacement/deletion behavior; `StateChangeHub` scope subscriptions, coalescing, draining, and cleanup.
- Command/PDI construction and delivery, including `BaseReq.update_comp_data(..., before_send=...)` and its per-delivery fence after packet preparation.
- Shared accessory/configuration, route, engine-add, LCS, profile, cache, resource, host, and network support.

Review cross-package use of protected members during extraction. Replace necessary access with focused public methods or contain a documented compatibility adapter; do not spread assumptions about core internals through new GUI modules.

Qt objects, signals, QML, controllers, snapshot loaders, worker scheduling, presentation preferences, and renderer-specific input behavior belong to PyCab-Qt. Preserve best-effort teardown and the current ownership of emergency delivery, editor conflicts, catalog capture, and QML shutdown.

## 4. Complete core delta inventory

The following groups account for all 41 paths relative to the audited local `master`. Paths are relative to `src/pytrain/`. Every path needs an explicit final disposition: incorporated, already present, or deliberately relocated with equivalent behavior retained.

| Group | Paths |
| --- | --- |
| Runtime/import/lifecycle support (3) | `__init__.py`; `cli/pytrain.py`; `protocol/command_base.py` |
| State observation and LCS repair (3) | `db/component_state.py`; `db/component_state_store.py`; `db/state_changes.py` |
| Route and editor support (4) | `db/components.py`; `gui/controller/route_draft.py`; `gui/controller/engine_add_session.py`; `pdi/base_req.py` |
| Protocol/runtime behavior fixes (5) | `pdi/asc2_req.py`; `protocol/command_req.py`; `protocol/sequence/speed_ramp.py`; `protocol/tmcc1/tmcc1_constants.py`; `protocol/tmcc2/tmcc2_constants.py` |
| Shared accessory registry (1) | `gui/accessories/accessory_registry.py` |
| Accessory definitions (9) | `gui/accessories/defs/control_tower_defs.py`; `gui/accessories/defs/culvert_handler_defs.py`; `gui/accessories/defs/fire_station_defs.py`; `gui/accessories/defs/freight_depot_defs.py`; `gui/accessories/defs/gas_station_defs.py`; `gui/accessories/defs/hobby_shop_defs.py`; `gui/accessories/defs/milk_loader_defs.py`; `gui/accessories/defs/smoke_fluid_loader_defs.py`; `gui/accessories/defs/station_defs.py` |
| Retained Tk accessory behavior (3) | `gui/accessories/accessory_base.py`; `gui/accessories/culvert_gui.py`; `gui/accessories/smoke_fluid_loader_gui.py` |
| Shared controller/profile support (5) | `gui/controller/control_labels.py`; `gui/controller/steam_deck_default.json`; `gui/controller/steam_deck_gui.py`; `gui/controller/steam_deck_input.py`; `gui/controller/ui_bindings.py` |
| Retained Tk import fix (1) | `gui/components/touch_list.py` |
| Shared artwork (3) | `gui/images/en-US_pycab_large.png`; `gui/images/en-US_pycab_small.png`; `gui/images/engine_gui/freight-special-flag.png` |
| Qt launch coupling to relocate (2) | `cli/make_gui.py`; `installation/launch_pytrain.bash.template` |
| Already on audited `origin/master` (2) | `utils/base_discovery.py`; `utils/ip_tools.py` |

The `pdi/base_req.py` entry includes the final consolidation commit's `before_send` hook. Do not omit it when extracting only earlier commits.

The Qt launcher probe in `make_gui.py` and its template insertion are Qt-specific coupling, not general core requirements. Account for both changes, then transfer that responsibility to the Qt configuration tool. Retain the equivalent Qt launch behavior in PyCab-Qt and the established legacy configuration behavior in core. Do not silently discard a modified core file simply because its final owner changes.

## 5. Dependency-ordered backport commits

Use the refreshed main `master` checkout, following the user's default preference. No separate branch or worktree is required. Reconcile cleanly before switching away from any active work. The implementation should create focused backport commits rather than merge the entire Qt branch.

| Order | Proposed commit scope | Main validation gates |
| --- | --- | --- |
| 0 | Refresh destination; record exact source/destination SHAs; preserve newer master changes. Mark the two UDP discovery paths already incorporated. | Option-prefix and `-v` parsing, discovery behavior, static engine callback. |
| 1 | Protocol transmission, ASC2 parsing/timing/valid masks, RESET_ONLY semantics, and speed-ramp echo timing. | ASC2 encoding/decoding and pulse/latch distinctions; AUX-prefix count; held-reset impacts; ramp echo behavior. |
| 2 | Shared state invalidations and existing-condition integration. | Scope filtering, coalescing, deletion/replacement, subscriber shutdown, unchanged legacy watchers and route propagation. |
| 3 | LCS CONFIG cache locking and port-association repairs. | Initial sync, post-sync CONFIG arrival, BPC2/ASC2 modes, address limits, conflicting module ranges, IRDA association. |
| 4 | Route-direction helpers, unnumbered draft/address validation, engine number defaults, and BaseReq's per-delivery fence. | Route graph/flags; invalid-address rejection; replacement during preparation and delivery; synchronous/asynchronous paths. |
| 5 | Accessory registry/definitions and matching Tk consumers together. | Registry validation; pulse/hold/latch/gate behavior; culvert AUX2; smoke-loader analog behavior; Tk power-gated artwork. |
| 6 | Controller/profile/UI bindings and legacy Deck integration. | Default/older custom profiles; polling and hold-repeat cadence; emergency priority; focus/target ownership. |
| 7 | Lazy legacy exports/version caching and generic GUI lifecycle support. | CLI, API hosts, Tk, main-thread startup GUI, local/all-node actions, quit/restart/update, cleanup failures and cancellation. Preserve master's parser/static callback fixes. |
| 8 | Remaining Tk import/artwork and launch compatibility; finish the 41-path reconciliation. | Tk startup, installed-wheel resources, generated legacy/Qt launch paths, source provenance and inventory review. |

Some commits touch different hunks of the same file, especially `component_state_store.py` and `cli/pytrain.py`. Apply source changes with destination context and review them as logical units. Record original source commit references in each backport message. Never use a wholesale Qt-file replacement to resolve a conflict with a newer master fix.

After behavior parity, make separate structural commits for neutral shared modules, optional GPIO import/cleanup ownership, corrected Deck dependency metadata, and GUI extraction. Keeping relocations separate from behavior fixes makes review and rollback practical.

### 5.1 Required checks before check-in and push

Follow [the repository instructions](../../AGENTS.md):

1. Run the smallest relevant unit/native selection first, expanding when failures or shared changes justify it.
2. Run the full unit suite with `../bin/python -m pytest`.
3. Run whole-repository `../bin/python -m ruff check .` and `../bin/python -m ruff format --check .` before every check-in; fix findings and rerun.
4. Run PyCharm inspections, including warnings and weak warnings, on every new or changed test. Review American English, assertions, and any narrowly justified suppressions.
5. Review each commit's production/test scope and source provenance. Push validated, dependency-complete batches.

Use the existing tests as regression evidence: ASC2/protocol tests, state changes and LCS port sync, route draft/components, accessory registry, controller/UI bindings, PyTrain Admin/startup/lifecycle, version resolution, and installed resource/launcher tests. Transfer matching tests with their final owner; avoid relying on a Qt-only test to protect a core wire-format change.

At the end, reconcile every source path/hunk against the final destination and document any relocation. File equality to the Qt snapshot is not the acceptance criterion because newer master changes must survive.

## 6. Stand-alone Qt configuration tools

Provide a stand-alone `make_pycab` command with the useful configuration capabilities of `make_gui`, without importing Tk or inheriting the Pi-only `make_base.py` workflow wholesale.

Required capabilities:

- Cab, two-pane Deck, single-panel controls, and configurable multi-pane controls.
- Client/discovered-server mode and direct Base3 server mode.
- Initial scope/address; window dimensions/fullscreen; pane selection; scale/columns; Launch Pad IDs; row preferences; custom controller profile.
- A safely quoted launcher, optional desktop/autostart entry, and optional Qt buttons file using the existing `QtCabGui`/controls interface.
- Preview, install, remove, and optional immediate start.
- Backups for replaced user files and removal limited to files owned by this configuration tool.
- Desktop autostart opt-in on Deck.
- Clear validation of options unsupported by the current Qt launcher; do not silently lose SER2, cache-sync, or custom buttons behavior.

Use packaged templates and resources, the chosen interpreter, and canonical package imports. Do not generate checkout-relative imports or `src.pytrain` imports. Keep the direct GUI launch path for ordinary use and the startup-GUI registration path for supported buttons-file integration.

Preserve current data identities and locations during extraction:

- Qt organization/application names currently set to `PyTrain`.
- Settings keys including `cab/row_height`, `controls/tile_columns`, `cab/last_engine_id`, and `cab/last_engine_bt`.
- `PYTRAIN_CACHE_DIR`, accessory configuration, user controller profiles, product metadata, engine images, and Qt artwork cache.
- Flatpak XDG directories and host-visible runtime/log locations.

This migration does not include building the separately deferred graphical Operating Accessory Configurator.

## 7. Current Flatpak source and required changes

The current public repository was inspected through connected GitHub tools at [`f535feade2052591350a2393ff16437eee41a26c`](https://github.com/cdswindell/PyCab-Flatpak/commit/f535feade2052591350a2393ff16437eee41a26c), on its default `master` branch. Its latest published production bundle was [`v2.16.7`](https://github.com/cdswindell/PyCab-Flatpak/releases/tag/v2.16.7).

[The manifest](https://github.com/cdswindell/PyCab-Flatpak/blob/f535feade2052591350a2393ff16437eee41a26c/io.github.cdswindell.PyCab.yml) currently uses Freedesktop runtime/SDK `26.08`, builds Tcl/Tk and Python `3.14.8`, installs a lock containing `pytrain-ogr-deck==2.16.7`, and copies core GUI fonts/icons. Its packaged [buttons file](https://github.com/cdswindell/PyCab-Flatpak/blob/f535feade2052591350a2393ff16437eee41a26c/buttons.py) constructs the legacy `SteamDeckGui`.

[The sandbox wrapper](https://github.com/cdswindell/PyCab-Flatpak/blob/f535feade2052591350a2393ff16437eee41a26c/pycab-flatpak) sets `PYTRAIN_PLATFORM=steamdeck`, disables in-sandbox self-update, establishes persistent cache/runtime directories, and invokes `pytrain -headless ... -buttons ...`. No `-base` means client; `-base [IP]` means Base3 server mode.

Replace the application payload with `pycab-qt` plus its exact compatible core, Qt, controller, and image dependencies. Change the sandbox wrapper to invoke the Qt entry point while preserving its mode selection, environment, cache/runtime locations, and relevant forwarded options. Stop using the legacy packaged buttons file as the application entry point.

After import tests prove Qt no longer imports Tk, remove Tcl/Tk build modules and the `import tkinter` build assertion from this Flatpak. This does not remove Tk from the core project. Retain the existing Freedesktop runtime initially and verify the needed Qt platform plugins, QML modules/Basic style, rendering libraries, fonts, and controller support.

Resolve the lock on the manifest's actual Linux architecture and Python version. Verify PySide6 wheel availability before retaining Python `3.14.8`; if the interpreter changes, update the manifest, lock workflow, development/release builders, and documentation together. Test both an installed wheel environment and the actual Steam Deck sandbox.

### 7.1 Retain exit 42 and the existing update marker

[The host `pycab-steam` launcher](https://github.com/cdswindell/PyCab-Flatpak/blob/f535feade2052591350a2393ff16437eee41a26c/pycab-steam) already owns update and restart:

1. Run `io.github.cdswindell.PyCab`.
2. Exit status **42** requests a relaunch.
3. If the persistent **`pycab-update-request`** marker exists, remove it and inspect the latest stable GitHub release.
4. Require a valid newer release and both `PyCab.flatpak` and `PyCab.flatpak.sha256`, with expected release-asset URLs.
5. Download, validate the checksum, and reinstall the user bundle.
6. Refresh the host launcher from the installed bundle when available.
7. Relaunch, using the existing reconnect delays; if the update fails, relaunch the existing installation.
8. On a normal Quit, remove any pending update marker and exit normally.

Keep the application ID, exit status, marker path/name, release metadata paths, asset names, persistent storage, and host wrapper. The Qt Admin controller already uses the core Flatpak helper and normal runtime restart flow. Retain that integration. Do not invent a second updater or install packages inside the running sandbox.

### 7.2 Retarget the existing release machinery before core publication

[Automatic Flatpak release](https://github.com/cdswindell/PyCab-Flatpak/blob/f535feade2052591350a2393ff16437eee41a26c/.github/workflows/auto-release.yml) currently polls PyLegacy release tags hourly and accepts `pytrain-release` dispatches. It waits for core PyPI distributions, generates a Deck lock, commits it, tags the Flatpak, and dispatches its release workflow.

Gate or retarget that workflow before the migration's core release. Otherwise publishing a core tag can automatically publish the old Tk application. Resume automation only after it consumes the intended GUI and core releases.

Update these assumptions in the Flatpak repository:

- `requirements-lock.txt` and `update-lock.sh`: resolve GUI plus compatible core, not a core-only application identity.
- `.github/workflows/update-lock.yml`: accept/record GUI and core versions and use the manifest's actual interpreter/platform.
- `.github/workflows/build-development.yml` and `build-dev.sh`: accept independent GUI and core refs; build and record both exact artifacts.
- `.github/workflows/release.yml`, `build-release.sh`, and `publish-release.sh`: validate both distributions, source provenance, and independent bundle numbering.
- `.github/workflows/auto-release.yml`: trigger from the intended GUI release policy and verify a compatible published core instead of assuming each core release is an application release.

The current development flow checks out PyLegacy only and builds one Deck wheel. Extend that flow instead of replacing its verified bundle/checksum installation and host launcher mechanism.

## 8. Versions, build order, and publication

Track three identities:

| Identity | Meaning |
| --- | --- |
| C | PyTrain core version and server compatibility. |
| G | `pycab-qt` application version. |
| F | Flatpak bundle/revision version. |

Declare a tested core compatibility range in the GUI metadata, such as `pytrain-ogr-deck>=C,<next-breaking-core-version`. The Flatpak lock pins exact C and G versions. Keep core/server compatibility checks based on the core version, not the GUI version.

The GUI can start its own version series. The Flatpak must retain supported numeric bundle tags and **increase beyond the installed `v2.16.7`**. Do not use `v0.1.0` as its bundle tag merely because the new GUI starts at `0.1.0`; the existing updater intentionally regards that as older.

Include C, G, F, the core source SHA, and the GUI source SHA in `build-info`. Give the GUI its own SCM version file. Display core/server compatibility separately from GUI and bundle versions.

Proposed execution order, after implementation is authorized:

1. Freeze the audited source and inventory, including the subsequent fixed Deck chooser and later approved changes.
2. Land and review the logical core backports on refreshed master.
3. Land neutral shared APIs, optional hardware imports/cleanup, and corrected Deck metadata.
4. Build both core distributions and verify installed wheels.
5. Gate the old automatic Flatpak release path, then tag/publish core C.
6. Create PyCab-Qt from the reviewed extraction; retain provenance, licenses, tests, docs, and assets.
7. Build, test, and tag/publish GUI G against C.
8. Update Flatpak lock/build/development/release machinery to consume C and G independently.
9. Build a development Flatpak and complete physical acceptance.
10. Publish monotonic bundle F; then resume revised automation.

Do not delete the original Qt source from the core repository until the standalone wheel and dependent integration checks pass. Once extraction is accepted, remove it from the core source/build ownership in an explicit final cleanup commit. Keep the historical Qt branch available during acceptance.

### 8.1 Native Update ownership after separation

Today PyTrain's native update path updates its selected core distribution or pulls the current checkout. That does not automatically update a separate PyCab-Qt installation. Evaluate package/source ownership before enabling native GUI Update after extraction.

Do not let an update pull the wrong repository, install competing core distributions, or report that the GUI was updated when only core changed. Resolve the native package/source policy through the existing lifecycle and update integration. The Flatpak remains on its existing host wrapper, exit-42, and marker protocol.

## 9. Cutover validation and acceptance

Required package and compatibility gates:

- Fresh minimal environment imports and runs core plus Qt with no GPIO, Tk, or GuiZero packages installed.
- Standard Pi distribution still runs current Tk entry points, generated buttons, and `make_gui` behavior.
- Core and GUI wheels own no competing Python files or console scripts.
- Installed wheels run from outside both source trees, with no accidental `PYTHONPATH` dependence.
- QML, relief artwork, shared images/fonts, profile JSON, templates, and resources are packaged and found.
- Older custom controller profiles continue to work.
- GUI tests cover minimum supported core, latest supported core, client/Base3 modes, and server compatibility.
- Existing emergency delivery fences, stale-editor protection, shutdown order, shared catalog ownership, and two-pane isolation remain covered.
- Persistent settings, controller profiles, cache/configuration, engine identity restoration, and user overrides survive install/update/restart.
- Flatpak normal Quit, local Restart, Update, failed-update recovery, host launcher synchronization, and client/server argument forwarding pass.
- Physical Pi/Mac layouts remain the approved baseline; actual Deck touch, controllers, Gamescope, rendering, and packaged update/restart receive operator acceptance.

Run complete native Qt regression coverage at the final cross-package gate, with the repository's modified-test inspections. Report complete-suite and targeted reruns accurately; do not imply all native scenarios ran in one clean invocation unless that was actually observed.

Preserve accepted **G10** and **G11** from [the consolidation review](QT_CONSOLIDATION_REVIEW.md): the dormant synchronous Admin getter and pre-event-loop startup delays are not migration cleanup targets. Preserve the Pi layout and Deck/Mac-preview profile boundaries in [the handoff](STEAM_DECK_HANDOFF.md). Use [the physical controller plan](STEAM_DECK_CONTROLLER_TEST_PLAN.md) for device acceptance.

## 10. Freeze, review, and rollback

Keep a ledger of source/destination SHAs, per-path disposition, backport commits, core compatibility range, exact GUI/core wheel versions and hashes, Flatpak lock, bundle/checksum, and configuration backup. Review the ledger before the extraction cleanup and again before publication.

Avoid irreversible configuration migrations in the first extracted release. Freeze only the migration snapshot and release candidates, not unrelated core development; if master advances, reconcile and rerun affected compatibility checks before release.

Retain the previous core/GUI artifacts and Flatpak bundle/checksum until cutover is accepted. Use revert commits on master rather than rewriting history. If a backport batch fails verification, repair or revert that batch before advancing dependent work.

The normal Flatpak updater refuses downgrades. For a production correction, publish known-good contents under a newer bundle revision. Direct reinstall of the saved older bundle remains the manual recovery path; preserve user configuration and data in either case.

## 11. Decisions before publication

The repository and distribution names are selected: `PyCab-Qt` and `pycab-qt`. Retaining `pytrain_ui` is the recommended implementation default.

Finalize these during implementation before publication:

- Minimum supported core release and upper compatibility boundary.
- Independent GUI version and monotonic Flatpak bundle/revision number.
- Whether the Qt process must also host GPIO, or runs in a dedicated non-GPIO environment.
- Native package/source Update ownership after the split.

The default is to improve the existing Deck core variant, preserve standard Pi/Tk installation behavior, retain the Qt import namespace and existing Flatpak identity/update protocol, and make no Tk deprecation changes.
