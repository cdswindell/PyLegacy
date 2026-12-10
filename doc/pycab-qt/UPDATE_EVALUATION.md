# Qt Update evaluation

Evaluated December 9, 2026. Scope: investigate the existing path only. No updater code was changed, and no real git pull, pip installation, process replacement, or device update was executed.

## What the Qt application already does

Qt has an Update implementation. The [Admin controller](../../src/pytrain_ui/qt/admin_controller.py) dispatches the request from a worker. For a normal local client, the existing `me` administration path asks the server to return the targeted command. The runtime callback claims the administration exit and asks the Qt host to close.

The [Qt launcher](../../src/pytrain_ui/qt/pycab.py) then shuts down the runtime and calls `perform_gui_admin_action()` in its final cleanup. That method clears API ownership before running the deferred command. Thus the runtime's normal API-mode update guard is not, by itself, evidence that Qt ignores Update. The git/pip work runs after the Qt event loop exits.

The [core updater](../../src/pytrain/cli/pytrain.py) already supports both installation types:

- An installed package upgrades the detected PyTrain distribution, including `pytrain-ogr-deck` when that is the installed distribution.
- A source checkout runs `git pull` and installs the selected requirements file.

Distributor-managed installations may intentionally disable self-update through `PYTRAIN_DISABLE_SELF_UPDATE`. Flatpak has its own branch and should retain the existing host wrapper, update-request marker, and exit-status-42 relaunch mechanism.

## Reproduced source and restart defects

### 1. Source detection and update directory can disagree

[Source detection](../../src/pytrain/__init__.py) locates the imported package's checkout independently of the current working directory. However, `update()` runs both `git pull` and `pip install -r ...` with `cwd=os.getcwd()`.

If the launcher starts in an application directory while importing the Qt checkout elsewhere, source detection chooses git mode but git runs in the application directory. It can update the wrong repository or fail because that directory has no repository. The requirements-file lookup also uses that working directory; on Deck, a missing no-GPIO requirements file there falls back to the default requirements file.

A mocked execution confirmed that a different imported source root does not change the updater's command directory. This does not establish the actual current directory of the user's Deck launcher.

### 2. Failed update commands still lead to a restart

All pip/git subprocesses use `check=False`, and their return codes are not tested. A mock returning exit code 1 for every subprocess still reached `relaunch(UPDATE)`.

Consequently, a failed pull or dependency installation can look like a completed update/restart without installing new code. Subprocess output may be present in the launch log, but the unsuccessful command does not stop this restart path.

### 3. GUI relaunch does not preserve the Python launch mode

For a GUI-owned runtime, `relaunch()` executes the interpreter with `sys.argv`. This cannot reconstruct every supported startup form:

| Original startup | Current relaunch consequence |
| --- | --- |
| `python -c 'startup code'` | Python exposes `-c` in `sys.argv`, without the original code argument. A mocked relaunch produced an interpreter invocation ending in bare `-c`. |
| `python -m pytrain_ui.qt.pycab ...` | Python exposes the resolved `pycab.py` filename in `sys.argv`. Restarting that file directly loses its package context. |
| Installed console entry point | Its wrapper may be runnable as a Python file; this launch form requires separate verification. |

The generated [Deck launcher](../../src/pytrain/cli/make_gui.py) currently uses `python -m pytrain_ui.qt.pycab`. The [Qt module](../../src/pytrain_ui/qt/pycab.py) imports `.app` relatively. Running that file directly with `--help` reproduced `ImportError: attempted relative import with no known parent package`, before any GUI or train operation.

This establishes a restart defect for the generated module-based Qt launch path. An older user-supplied startup traceback also included `<string>`, consistent with a code-string launcher, but the current physical Deck startup command was not inspected and should not be inferred from that older trace alone.

## What remains unverified on the user's Deck

The current launcher command, process working directory, installation metadata, environment policy, and targeted Update callback have not been collected from the physical device. These distinguish failure before the command returns from failure during update or relaunch.

A packaged installation also updates only the published distribution. It does not acquire unpublished Qt branch commits. After repository separation, updating the core distribution alone will not update `pycab-qt`; package ownership must be explicit.

## Suggested future repair scope

Subject to a separate implementation request:

1. Preserve a structured original launch command, including module/code-string ownership, for GUI restart.
2. Run source updates from the imported checkout and resolve requirements from that checkout.
3. Check subprocess results and report a failed stage instead of presenting failure as a successful update/restart.
4. Verify local-client command roundtrip, normal installed-package upgrade, source checkout update, generated Deck launch, and failure recovery with intercepted subprocesses.
5. Retain Flatpak's existing wrapper-based updater and keep distribution policy checks explicit.

The [repository migration plan](REPOSITORY_MIGRATION_PLAN.md) covers the later separation of GUI, core, and Flatpak build/update ownership. This evaluation does not authorize or perform that migration.
