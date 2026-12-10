# PyCab-Qt migration and master integration handoff

Prepared December 10, 2026. Start here in the new chat.

## Purpose and current authorization

David wants **new branch creation, integration back into PyLegacy's `master`, and the Qt repository migration handled in a new chat**. This chat prepared this handoff only. It did not create or switch branches, merge, create a repository, publish packages, or alter Flatpak automation for the migration.

This document incorporates the [repository migration plan](REPOSITORY_MIGRATION_PLAN.md), refreshes its source baseline, and turns its proposed backport/extraction sequence into an execution checklist. The detailed plan remains supporting reference. Its older source SHAs/file counts and its suggestion to work directly on master are superseded here: David has now explicitly requested a new branch and later merge.

The intended result is:

1. Incorporate the Qt branch's shared/core PyTrain fixes into PyLegacy `master`, retaining the existing Tk/GuiZero application.
2. Move the Qt application to **`cdswindell/PyCab-Qt`**, distribution **`pycab-qt`**, retaining the **`pytrain_ui`** import namespace.
3. Supply PyTrain through the existing **`pytrain-ogr-deck`** variant after making it truly usable without GPIO/Tk dependencies; preserve the ordinary **`pytrain-ogr`** Pi/Tk distribution.
4. Provide stand-alone Qt GUI configuration tools with the useful capabilities of `make_gui`.
5. Make **PyCab-Flatpak** consume the GUI and compatible core packages, preserving its existing host-controlled Update/restart protocol.

Tk deprecation/removal and the graphical Operating Accessory Configurator remain separate future work. No Tk retirement is part of this migration.

## Checkout, references, and validation baseline

Use `/Users/davids/Documents/dev/PyLegacyEnv/PyLegacy`, not the older `/Users/davids/Documents/ChatGPT/PyTrain` working directory. Interpreter: `../bin/python`. Current branch: `qt-ui-rearchitecture`. The handoff was checked in as `037f7524b`. The later momentum/session update described below must also be included in the migration source; verify the working tree and upstream before branch work.

| Reference | Verified value |
| --- | --- |
| Qt extraction/source baseline | Latest verified `origin/qt-ui-rearchitecture` tip containing the momentum/session update below; `e0d57eb8e` is the earlier GUI baseline |
| Qt branch | `origin/qt-ui-rearchitecture`; refresh and record its exact SHA before migration |
| Local `master` | `ab03787233ff3fc0822ee64b1bef9d3308b10767`, three commits behind origin |
| Remote `master`, rechecked through GitHub December 10 | `78325d1fea705b90029324aeffab45c0262b3fdd` |
| Source/destination merge base | `b6c65a066ed7ae086bc1db52f3e86881ed327ac5` |
| Earlier consolidation audit baseline | `eaed639218d76cfb45cbeb932b0797db47655561`; historical reference, not the extraction tip |
| PyCab-Flatpak `master`, rechecked December 10 | `f535feade2052591350a2393ff16437eee41a26c` |
| Latest published Flatpak, rechecked December 10 | `v2.16.7`, published December 2 |

The [remote core commit](https://github.com/cdswindell/PyLegacy/commit/78325d1fea705b90029324aeffab45c0262b3fdd), [Flatpak source commit](https://github.com/cdswindell/PyCab-Flatpak/commit/f535feade2052591350a2393ff16437eee41a26c), and [published bundle](https://github.com/cdswindell/PyCab-Flatpak/releases/tag/v2.16.7) are pinned evidence, not promises about future branch tips. Refresh refs in the new chat.

The Qt package now has **211 tracked files: 61 Python, 104 QML, and 46 PNG** under `src/pytrain_ui`. The earlier plan's 203-file count is stale. Moving only the earlier consolidation snapshot would lose approved later fixes.

At `e0d57eb8e`, **11,610 unit tests passed**, 35 skipped; the two existing staticmethod-fixture warnings remain. Native GUI coverage comprises a 166-scenario complete run plus corrected affected reruns and three added scenarios, bringing the matrix to 169. This was not one clean 169-scenario invocation. All initially failing scenarios passed final affected reruns. All 14 modified/new test files had zero PyCharm findings, including warnings and weak warnings; whole-repository Ruff and whitespace checks passed. Those results belong to the Qt baseline, not to the future integrated core or extracted wheels.

## December 10 momentum and pane-session follow-up

Do not extract only `e0d57eb8e`. Include David's `e2c144f94` converter and the following Qt/core update:

- Base 3 is the authority for the adjustable Medium momentum preset. The GUI no longer reads or writes `cab/medium_momentum/...`; obsolete local entries are ignored.
- `EngineData.set_momentum` and its `EngineState` caller prepare the GUI editor's writes: Low/High affect only current momentum at `0x18`; unchanged Medium copies the exact raw preset from `0x17`; changing Medium combines preset/current into one two-byte write starting at `0x17`. Request delivery remains on the existing fenced worker path. Engine and Train, including D4 records, share this implementation.
- Discovery's uninitialized preset correction retains its raw `0x63` default; it must bypass command-level conversion rather than scale that byte again.
- Deck panes independently retain visible scope plus Engine/Train history under `cab/deck/left/` and `cab/deck/right/` in the same Qt settings file. Preserve these keys and the one-time legacy-engine fallback when extracting the GUI. Pi/Mac single-pane behavior stays unchanged.
- Native test subprocesses isolate their Qt settings so restart checks do not overwrite personal preferences.

The updated full unit suite passed 11,714 tests, with 35 skips and the two preexisting fixture warnings. All 12 affected native GUI scenarios passed, including three-process pane restart coverage, both startup profiles, scope navigation, discovery, and state-slider dialogs. All six modified/new test files had zero PyCharm findings, including warnings and weak warnings. Whole-repository Ruff and whitespace checks passed. The older validation paragraph above describes its own baseline.

## Read these references

- [AGENTS.md](../../AGENTS.md): repository requirements; reread before implementation.
- [Qt architecture](QT_ARCHITECTURE.md): current PyCab/PyControls composition, ownership, data flow, and extension rules.
- [Detailed migration plan](REPOSITORY_MIGRATION_PLAN.md): package ownership, original 41-path inventory, neutral APIs, configuration tools, Flatpak workflow changes, release and rollback details.
- [Qt handoff](STEAM_DECK_HANDOFF.md): dated implementation history; the final December 10 section is the current presentation/input baseline. Older open-work notes can be superseded by later entries.
- [Qt manual](README.md), [screenshots/provenance](SCREENSHOTS.md), and [controller test plan](STEAM_DECK_CONTROLLER_TEST_PLAN.md).
- [Consolidation review](QT_CONSOLIDATION_REVIEW.md): R1–R8 were implemented, with regression coverage; do not treat them as pending migration tasks.
- [GUI thread risks](GUI_THREAD_RISKS.md): G01–G09 fixes and explicit G10/G11 acceptance.
- [Native Update evaluation](UPDATE_EVALUATION.md): evaluated only; repair was not implemented.
- [Input API boundary](WORKSPACE_INPUT.md) and [haptics](HAPTICS.md): preserve shared ownership, cancellation, profile-driven bindings, and feedback behavior.

## Phase 0: freeze and reconcile before creating branches

Read-only kickoff commands, with no checkout/merge side effects:

```sh
cd /Users/davids/Documents/dev/PyLegacyEnv/PyLegacy
git status --short --branch
git remote -v
git fetch origin
git rev-parse HEAD origin/master origin/qt-ui-rearchitecture
git merge-base origin/master origin/qt-ui-rearchitecture
git log --oneline origin/qt-ui-rearchitecture..origin/master
```

Preserve uncommitted handoff/user changes explicitly; do not reset, clean, or stash them blindly. Record the exact source tip, destination tip, common ancestor, and any additions made after this handoff. Keep the original Qt branch available throughout migration. The new repository's existence, visibility, default branch, and publication setup have not been established by this handoff; inspect before creating or overwriting anything.

Master contains two commits absent from the Qt tip:

- `eb4899fdb`: option-prefix parsing and the `-v` alias.
- `78325d1fe`: static engine-discovery callback.

The shared UDP-discovery fix `b6c65a066` is already on both histories. Preserve all three behaviors. Comparing entire files from Qt against master can incorrectly reverse the newer parser/callback work.

Use three comparisons in the migration ledger:

```sh
git diff --name-status <common-ancestor> <qt-source-sha> -- src/pytrain
git diff --name-status <common-ancestor> <master-sha> -- src/pytrain
git diff --name-status <master-sha> <qt-source-sha> -- src/pytrain
```

After the momentum update there are 42 source-side core paths. Recompute destination-side changes and direct source/destination differences after refreshing master; direct comparisons include master-only paths such as `utils/argument_parser.py` and are not a backport ledger. The earlier 41-path count compared against stale local master and included two discovery paths already present remotely.

## Phase 1: branch for focused core integration, then merge to master

Suggested branch name: **`codex/qt-core-backports`**, created from freshly updated PyLegacy master in the new chat. David's explicit branch request overrides the usual preference to work directly on master. Use this checkout; no extra worktree is necessary. If an isolated worktree is needed later, follow the desktop worktree-location and attachment instructions.

Example branch setup for the future execution chat, after protecting local changes:

```sh
git switch master
git pull --ff-only origin master
git switch -c codex/qt-core-backports
```

**Merge the reviewed integration branch back to master; do not merge the entire `qt-ui-rearchitecture` branch into master.** The Qt branch mixes renderer code, core fixes, launcher changes, docs, assets, tests, and history. A whole-branch merge would defeat the planned separation and could replace the retained Tk entry points.

Make dependency-complete logical commits in this order:

| Batch | Core work and required regressions |
| --- | --- |
| 1 | Protocol sends, ASC2 encoding/timing/valid masks, RESET_ONLY, and ramp echo behavior; preserve AUX prefix counts and pulse/hold/latch distinctions. |
| 2 | State invalidations, scope filtering, coalescing, deletion/replacement, condition integration, and subscriber shutdown; keep existing legacy watchers and route propagation. |
| 3 | LCS CONFIG cache locking, post-sync discovery and port mapping, address/mode limits, range conflicts, and IRDA associations. |
| 4 | Route graph/direction helpers, engine-add/route drafts, address/number validation, and BaseReq's per-delivery `before_send` fence. |
| 5 | Accessory registry/definition changes with their matching Tk consumers, including culvert AUX2, smoke-loader analog behavior, gates, and artwork. |
| 6 | Profile parsing, configurable UI bindings, default JSON, shared labels/input routing, and legacy Deck integration. Include the latest `ui.state_slider` role and DEBUG diagnostics. |
| 7 | Import/version/lifecycle support, startup GUI ownership, local/all-node Admin actions, restart/quit cleanup, and cancellation; reconcile around master's parser/static callback fixes. |
| 8 | Remaining retained-Tk import/artwork changes; account for Qt-only `make_gui`/launch-template coupling by transferring equivalent responsibility to the future Qt configuration tool. |

Mixed Qt commits generally cannot be cherry-picked wholesale. Apply selected hunks with destination context; include corresponding core/legacy tests and original source commit references in each new commit. Record incorporated, already-present, or deliberately-relocated status for every path/hunk. Never resolve a conflict by replacing a newer master file wholesale with the Qt version.

Create separate follow-up structural commits for neutral shared modules, optional hardware imports, and package metadata. Review/push complete validated batches. If using a PR, default it to draft. Once the integration branch is verified, merge it into refreshed master with a normal reviewed merge (a merge commit preserves the integration boundary), verify the result, and push master. Do not rewrite published history or mark omitted Qt commits as merged with an `ours` strategy.

### Current source-side core ledger

Paths are relative to `src/pytrain/`, comparing the common ancestor to the Qt source including the momentum update. `A` means added, `M` modified. All are pending migration disposition; inclusion here is not authorization for whole-file replacement. Matching tests and top-level packaging/release changes must be inventoried separately.

| Change | Path | Migration disposition |
| --- | --- | --- |
| M | `__init__.py` | Pending |
| M | `cli/make_gui.py` | Pending |
| M | `cli/pytrain.py` | Pending |
| M | `db/comp_data.py` | Pending; include the momentum-setting converter and combined write |
| M | `db/component_state.py` | Pending |
| M | `db/component_state_store.py` | Pending |
| M | `db/components.py` | Pending |
| M | `db/engine_discovery_service.py` | Pending; preserve raw initialization bytes with the new converter |
| M | `db/engine_state.py` | Pending; include the GUI momentum-write caller |
| A | `db/state_changes.py` | Pending |
| M | `gui/accessories/accessory_base.py` | Pending |
| M | `gui/accessories/accessory_registry.py` | Pending |
| M | `gui/accessories/culvert_gui.py` | Pending |
| M | `gui/accessories/defs/control_tower_defs.py` | Pending |
| M | `gui/accessories/defs/culvert_handler_defs.py` | Pending |
| M | `gui/accessories/defs/fire_station_defs.py` | Pending |
| M | `gui/accessories/defs/freight_depot_defs.py` | Pending |
| M | `gui/accessories/defs/gas_station_defs.py` | Pending |
| M | `gui/accessories/defs/hobby_shop_defs.py` | Pending |
| M | `gui/accessories/defs/milk_loader_defs.py` | Pending |
| M | `gui/accessories/defs/smoke_fluid_loader_defs.py` | Pending |
| M | `gui/accessories/defs/station_defs.py` | Pending |
| M | `gui/accessories/smoke_fluid_loader_gui.py` | Pending |
| M | `gui/components/touch_list.py` | Pending |
| M | `gui/controller/control_labels.py` | Pending |
| M | `gui/controller/engine_add_session.py` | Pending |
| M | `gui/controller/route_draft.py` | Pending |
| M | `gui/controller/steam_deck_default.json` | Pending |
| M | `gui/controller/steam_deck_gui.py` | Pending |
| M | `gui/controller/steam_deck_input.py` | Pending |
| A | `gui/controller/ui_bindings.py` | Pending |
| M | `gui/images/en-US_pycab_large.png` | Pending |
| M | `gui/images/en-US_pycab_small.png` | Pending |
| A | `gui/images/engine_gui/freight-special-flag.png` | Pending |
| M | `installation/launch_pytrain.bash.template` | Pending |
| M | `pdi/asc2_req.py` | Pending |
| M | `pdi/base_req.py` | Pending |
| M | `protocol/command_base.py` | Pending |
| M | `protocol/command_req.py` | Pending |
| M | `protocol/sequence/speed_ramp.py` | Pending |
| M | `protocol/tmcc1/tmcc1_constants.py` | Pending |
| M | `protocol/tmcc2/tmcc2_constants.py` | Pending |

Preserve source commits after the old audit, especially `a8f48a3a4`, `eaed63921`, `dfab3f3bb`, `bf987ae86`, `ee421f25a`, and `e0d57eb8e`; inspect their relevant core hunks instead of assuming the old ledger captures their final contents. The two Qt-launch-coupling paths still require explicit relocated-behavior entries, not silent omission.

## Phase 2: make the existing non-GPIO core distribution real

There is already a build path: [scripts/build_deck.py](../../scripts/build_deck.py) builds `pytrain-ogr-deck` from the same source/version as `pytrain-ogr`. **No third core package or separate core repository is needed.** The current Deck override excludes only `rpi-lgpio` and `spidev`; it still requires GPIO/Tk-facing packages. Correcting dependency metadata alone will not fix eager imports.

- Make `pytrain` imports, `Block`, GPIO exports, and CLI `GpioHandler` usage lazy/optional while retaining legacy public exports. Shutdown should clean up resources already owned without requiring absent GPIO packages. Preserve best-effort cleanup and genuine cancellation propagation.
- Separate configured-accessory data/validation/assets from legacy GUI construction. Move shared route/engine-add/LCS models, device facts, controller profiles/input/labels, and constants into GUI-independent core modules. Proposed homes are `pytrain.accessories`, `pytrain.controls`, and `pytrain.configuration`; preserve compatibility imports at existing Tk paths.
- In particular, extract LCS panel timing/scope constants and `SENSOR_TRACK_OPTS` so Qt does not import Tk implementation modules merely to read constants.
- Keep shared images/fonts in core initially, exposed through a neutral resource API with existing cache/override precedence. Move QML relief artwork with the Qt package.
- Preserve Tk `pycab` and `make_gui` ownership in the standard core distribution. Qt uses explicitly owned `pycab-qt`, `pycontrols-qt` (optionally `pycontrols`), and proposed `make_pycab` entry points.
- Make package discovery explicit: `pytrain*` also matches `pytrain_ui`. After accepted extraction, the core wheel must not own the GUI namespace/scripts.

Build and inspect **both** core wheels. Install only one of `pytrain-ogr` / `pytrain-ogr-deck` per environment because they own the same `pytrain` files. Use a dedicated non-GPIO Qt environment by default. If Qt must also host hardware controls on Pi, settle an optional hardware installation profile; do not co-install the two overlapping distributions.

## Phase 3: extract PyCab-Qt with provenance and installed-package tests

Create or use `cdswindell/PyCab-Qt` in the new chat, with a proposed **`codex/pycab-qt-extraction`** working branch in that repository. Transfer all current `src/pytrain_ui/**`, Qt tests/native fixtures, GUI docs/reference images, Qt assets, and appropriate CI. Keep core, protocol, state, GPIO, and Tk tests in PyLegacy, with cross-package contract tests where needed. Preserve LGPL notices, asset provenance, source SHAs, and a per-path disposition ledger.

A temporary filtered clone may preserve relevant history; do not filter or rewrite the source working checkout or published PyLegacy history. Keep the current `pytrain_ui` namespace and canonical imports. Add independent package metadata, SCM version file, explicit PySide6 / pygame-ce / Pillow dependencies, QML/package data, console scripts, and wheel/sdist CI. Verify Python and wheel compatibility on the actual target platform/interpreter; do not assume the core's current `>=3.10` declaration is sufficient for every Qt dependency.

Document/test the cross-package contracts: runtime construction/current access; startup GUI/main-thread ownership; `gui_owns_admin_lifecycle`, `admin_exit_requested`, local Quit/Restart, `perform_gui_admin_action`, and server version; StateChangeHub subscription/coalescing/draining; state deletion/replacement; command/PDI APIs and delivery fences; shared models/profiles/resources/cache/network support. Replace necessary protected access with focused public APIs or one documented compatibility adapter.

Run from an installed wheel outside both source trees with no incidental `PYTHONPATH` or `src.pytrain` imports. Cover minimum/latest supported core versions, client and Base3-server modes, default/older custom profiles, images/fonts/templates, and shared command semantics. Keep Qt widgets, QML, workers, snapshots, presentation preferences and device-specific renderer behavior in the GUI repository.

Do not delete the original GUI tree until standalone wheels, integration checks, and acceptance pass. Remove duplicate core ownership afterward in a separate explicit cleanup commit; retain the historical Qt branch during acceptance.

## Phase 4: stand-alone GUI configuration

Implement proposed **`make_pycab`** in the GUI package. Preserve legacy `make_gui` in PyLegacy. Required capabilities from the earlier plan:

- Cab, two-pane Deck, single controls panel, and configurable multi-pane controls.
- Discovered/client and direct Base3-server modes; initial scope/address; dimensions/fullscreen; pane selection; scale/columns; Launch Pad IDs; row preferences; custom profile.
- Safely quoted launcher, optional desktop/autostart integration, optional supported buttons file, preview/install/remove/start operations, and backups for replaced user files.
- Removal restricted to tool-owned files; Deck desktop autostart opt-in.
- Packaged resources/templates and the chosen interpreter, with canonical installed imports and no checkout-relative paths.
- Explicit validation for unsupported SER2/cache-sync/custom-button options rather than silently dropping them.

Preserve `PyTrain` organization/application settings identities, `cab/row_height`, `controls/tile_columns`, last engine/address/Bluetooth settings, `PYTRAIN_CACHE_DIR`, accessory configurations, custom profiles, product/image caches, user overrides, Flatpak XDG storage, and host runtime/log paths. No irreversible settings migration in the first release.

## Phase 5: Flatpak cutover and release ordering

Retain the application identity **`io.github.cdswindell.PyCab`** and the existing [host launcher](https://github.com/cdswindell/PyCab-Flatpak/blob/f535feade2052591350a2393ff16437eee41a26c/pycab-steam). Its protocol was rechecked December 10:

1. Exit **42** requests relaunch.
2. The persistent **`$HOME/.var/app/io.github.cdswindell.PyCab/data/pycab-update-request`** marker requests an update.
3. The host inspects the latest stable release, requires newer numeric bundle version plus `PyCab.flatpak` and `PyCab.flatpak.sha256`, checks expected asset URLs and the checksum, then reinstalls the user bundle.
4. The host refreshes its launcher from the bundle, reconnects/relaunches, and falls back to the existing installation after an update failure. Normal Quit clears a pending marker and exits.

Keep that mechanism, release metadata paths, persistent storage, restart behavior, and `PYTRAIN_DISABLE_SELF_UPDATE` policy. Do not add an in-sandbox pip updater or a competing GUI updater.

The audited manifest currently packages the legacy app. Replace its payload with `pycab-qt` and a compatible `pytrain-ogr-deck`, Qt, controller, and image dependencies. Update the sandbox wrapper to invoke the Qt entry point while preserving `PYTRAIN_PLATFORM=steamdeck`, client/default versus `-base [IP]` server mode, forwarded options, and cache/runtime setup. Retire the packaged legacy buttons file as the application entry point. Remove Tcl/Tk build modules/assertions only after fresh-environment import tests prove they are unnecessary. Retain the Freedesktop runtime initially; verify Qt plugins/QML Basic style, rendering libraries, fonts, controller/hidraw permissions, and actual sandbox behavior.

The plan audited Python `3.14.8` and runtime/SDK `26.08` at the pinned Flatpak source. Recheck wheel availability and resolve the lock for its actual architecture/interpreter. If changing Python, change manifest, lock resolution, builders, and documentation together.

**Before publishing the migration's core release, gate or retarget the existing automatic Flatpak release path.** It polls PyLegacy tags and accepts `pytrain-release` dispatches; a core publication could otherwise release the old Tk payload. Update `requirements-lock.txt`, `update-lock.sh`, update-lock/development/release workflows and build/publish scripts to record independent GUI/core refs and exact artifacts. Verify both repositories' dispatch/release assumptions before resuming automation.

Track independent identities **C** (core), **G** (GUI), and **F** (Flatpak). GUI metadata declares the tested core range; Flatpak pins exact C/G. Keep server compatibility tied to C. Record C/G/F plus source SHAs in build-info. A new GUI `0.x` version must not reset the Flatpak bundle below installed `v2.16.7`; F must increase monotonically.

Release order: verified core backports and neutral APIs → installed core wheels → gate old Flatpak release automation → publish C → build/test/publish G → update exact Flatpak lock/build pipeline → development bundle and physical acceptance → publish newer F → resume revised automation.

## Native Update findings remain a separate policy decision

[UPDATE_EVALUATION.md](UPDATE_EVALUATION.md) found three reproduced issues: source detection and command working directory can disagree, subprocess failures are ignored before restart, and relaunch loses module/code-string launch mode. No repair was implemented. A package update also cannot fetch unpublished Qt branch work, and after separation a core-only update does not update the GUI package.

Define source/package ownership and launch preservation before enabling native Update for the separated GUI. Do not let it pull the wrong repository, install both overlapping core distributions, or report a GUI update when only core changed. Flatpak continues using the existing host protocol above. Do not expand the migration into an unrelated native updater rewrite without a user instruction.

## Behavior to preserve during moves and merges

- Approved Pi/Mac/Deck geometry, shared stacked badges, Small/Large rows, wrapping and ASC2 marquee behavior; title limit 32 and road number four digits excluding `#`.
- All Stop visibility/operation in each pane, emergency queue fences, held-input cancellation and rearm. Admin is the own-All-Stop exception.
- Relative throttles −5..+5, immediate return, no Relative Speed 0 release command, off-GUI delivery, no duplicate repeat streams or roster rebuilds; absolute state sliders retain drafts.
- Stale-editor protection on metadata and route element lists, with external-change highlighting; operating speed/smoke feedback does not create an edit conflict.
- Category-safe roster selection/scroll retention, keyboard Hold release/feedback, haptic preference/capability gating, custom profile bindings and matching Help.
- December 10 state-slider controls, dialogs, name cursor, and larger Pi decorators.
- Shutdown hides Active engine tiles. Engine Active lists exclude trains. Train Active Cars lists contain that train's operating cars followed by purple other-train tiles, excluding the current train; Train 20/53 switching works on every platform.
- G10's unused synchronous Admin interface getter remains accepted with its warning; G11 startup probes/delays remain explicitly accepted. Do not reopen them as migration cleanup.

## Validation, completion, and rollback checklist

Before each check-in, run whole-repository Ruff lint and format checks; after changes, run the full unit suite. Use the smallest affected native scenarios during development and the full native matrix at final cross-package cutover. Every new/changed test needs execution and PyCharm inspections including warnings and weak warnings, with zero findings. Commands in the current environment:

```sh
../bin/python -m pytest
../bin/python -m ruff check .
../bin/python -m ruff format --check .
../bin/python -m pytest -m qt_gui
```

Adjust interpreter/environment paths for each fresh destination. Preserve assertions; report actual complete runs versus affected reruns accurately. Hardware checks are separate from headless Qt evidence.

Completion gates:

- Every source/destination path/hunk has recorded disposition and provenance; newer master fixes survive.
- Core and GUI wheels own no competing namespace files or scripts and run outside source trees.
- Non-GPIO Qt environment works without GPIO/Tk/GuiZero; standard Pi/Tk and `make_gui` behavior still work.
- New GUI tools/configuration, resources, older custom profiles, settings/cache preservation, server/client modes, public APIs, shutdown and emergency behavior pass.
- Flatpak Quit, Restart, Update, failed-update recovery, host synchronization and mode/argument forwarding pass in the installed sandbox; Deck/Pi/Mac acceptance is recorded.
- Core integration branch is merged/pushed to master, GUI/Flatpak branches have reviewed final commits, and tags/releases/locks record compatible C/G/F and artifact hashes.

Keep a migration ledger with source/master/backport/extraction SHAs, file dispositions, test/inspection results, wheel hashes, release identities, bundle/checksum and configuration backups. Revert failed batches on master instead of rewriting history. Retain the original Qt branch and prior artifacts until cutover is accepted. The normal updater refuses downgrades: recover through a newer bundle revision carrying known-good contents, or manually reinstall a retained bundle while preserving user data.

## Decisions that can wait until their implementation phase

Names are already selected: PyCab-Qt / pycab-qt. Recommended defaults are the existing non-GPIO core variant, retained `pytrain_ui`, distinct GUI scripts, existing Flatpak identity/Update protocol, and preserved Tk behavior. Finalize the minimum/maximum core compatibility range, GUI version, monotonic bundle revision, optional GPIO-hosting profile, and native Update ownership before publication. These do not block starting the core delta audit and backports.

## Suggested opening instruction for the new chat

> Read `doc/pycab-qt/MIGRATION_HANDOFF.md` and the linked migration plan in `/Users/davids/Documents/dev/PyLegacyEnv/PyLegacy`. Continue from the latest Qt source containing the momentum/session update, refreshing remote refs and recording its exact SHA first. Create the reviewed core integration branch, carry the shared PyTrain changes back into master while preserving Tk and newer master fixes, then carry out the PyCab-Qt / pycab-qt extraction and Flatpak package cutover in the documented order. Preserve the original Qt branch, existing Flatpak exit-42/update-marker protocol, settings, and accepted G10/G11 behavior. Validate and report each completed phase and any publication decisions that need me.
