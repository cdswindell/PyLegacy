# Documentation cleanup review

Reviewed December 10, 2026, against the Qt implementation at `84ea00804` and the new [QT_ARCHITECTURE.md](QT_ARCHITECTURE.md). This reviews the nine Markdown documents directly under `doc/` and the sixteen preexisting Markdown documents under `doc/pycab-qt`, with notes about related evidence/assets. **No existing documents or assets were deleted.**

The goal is a smaller, clearer set of current references. A file's age, size, or lack of incoming links is not by itself evidence that its decisions or unresolved findings can be discarded. Git retains historical versions if a completed investigation is removed from the active documentation tree.

## Recommended first cleanup

These are the strongest deletion candidates. The replacement documents already exist; repair the named references in the same cleanup commit.

| Candidate | Why it can leave the active tree | Replacement and required action |
| --- | --- | --- |
| [`doc/qt-ui-handoff.md`](../qt-ui-handoff.md) | December 2 handoff pinned to `07a902c03`. It includes superseded visual rules and explicitly says not to implement haptics, which conflicts with the current application. | Use [QT_ARCHITECTURE.md](QT_ARCHITECTURE.md), the [manual](README.md), and [MIGRATION_HANDOFF.md](MIGRATION_HANDOFF.md). No incoming tracked reference to its filename was found before this review. |
| [`doc/qt-gui-thread-audit.md`](../qt-gui-thread-audit.md) | Early audit whose findings/disposition are superseded by the detailed G01–G11 register and implemented worker architecture. Keeping both can make completed work appear open again. | Keep [GUI_THREAD_RISKS.md](GUI_THREAD_RISKS.md), especially its explicit G10/G11 acceptances, and the architecture's threading sections. No incoming tracked reference to the old audit's filename was found before this review. |
| [`STEAM_DECK_HAPTICS.md`](STEAM_DECK_HAPTICS.md) | December 6 feasibility investigation describes an application that sends no haptic output and recommends the initial SDL experiment. That is historical, not the present implementation. | Keep [HAPTICS.md](HAPTICS.md). Redirect references in `STEAM_DECK_HANDOFF.md` and `STEAM_DECK_CONTROLLER_TEST_PLAN.md`. If retaining the old standalone capability-check script is useful, move only that historical diagnostic into an appendix clearly labeled as such. |

These are documentation-only removals; they do not authorize removing similarly named source modules, controller profiles, diagnostic commands, or tests.

## Consolidate before deleting

| Document | Recommendation | Information/dependency to preserve first |
| --- | --- | --- |
| [`doc/qt-ui-rearchitecture.md`](../qt-ui-rearchitecture.md) | Delete after reconciling its remaining checklist. It mixes the original design, launcher/API instructions, and stale project status. | Current architecture and buttons-file selection API are now described in `QT_ARCHITECTURE.md`; keep `doc/qt-layout-controller.md` for PyControls instructions. Preserve outstanding physical-hardware acceptance, external train-consist discovery, legacy GUI retirement, and Operating Accessory Configurator work in a current backlog/handoff. Preserve its link to the consist-discovery plan. Its old same-repository package-split proposal is superseded by the new-repository migration decision. |
| [`QT_CONSOLIDATION_REVIEW.md`](QT_CONSOLIDATION_REVIEW.md) | Remove or archive after extracting its closure record. | The early sections describe R1–R8 defects that later follow-up sections mark implemented; reading only the findings gives the wrong current status. Preserve the completion/accepted-decision summary and regression-test pointers in the architecture or a compact change record. Redirect links from both migration documents, the controller plan, and Deck handoff. |
| [`RESET_LATENCY.md`](RESET_LATENCY.md) | Optional removal of a completed investigation. | Preserve useful measured boundaries and durable regression pointers, particularly the distinction between ordinary Reset and emergency Halt. Referencers: `BUTTON_INPUT.md`, controller plan, and Deck handoff. Its historical timings are evidence for a particular build, not a current performance promise. |
| [`THROTTLE_FEEDBACK_REVIEW.md`](THROTTLE_FEEDBACK_REVIEW.md) | Optional removal of a completed profiling report. | Retain the conclusion and relevant regression references if performance history is wanted. Redirect its Deck handoff link. Do not remove throttle/cancellation tests with the report. |
| [`STEAM_DECK_HANDOFF.md`](STEAM_DECK_HANDOFF.md) | Replace with a short current handoff, then consider removing the long chronological version. Do not delete directly. | It contains accumulated behavior decisions, acceptance records, and many references. More importantly, [AGENTS.md](../../AGENTS.md) explicitly requires agents to read this exact path before Deck work. Preserve that entry point or update the project instruction deliberately, then repair the manual, migration, controller, and risk-document links. The architecture replaces its explanation of structure, not every user decision in its history. |
| [`REPOSITORY_MIGRATION_PLAN.md`](REPOSITORY_MIGRATION_PLAN.md) | Consider merging into `MIGRATION_HANDOFF.md` after the migration starts; retain for now. | The newer handoff updates source baselines and sequencing but explicitly incorporates the detailed plan's package ownership, neutral-module boundaries, stand-alone configuration tools, release order, and rollback work. Removing the detailed plan now would lose part of the requested future execution plan. |
| [`doc/test-suite-audit.md`](../test-suite-audit.md) and its evidence directory | Archive as a unit if the completed performance audit no longer needs to be active documentation. Do not delete only the data directory. | `tests/README.md`, a tracked audit plan, and `final-rankings.md` refer to the report. The JSON/log/Markdown files in `doc/test-suite-audit-data/` are measurement provenance used by that report. Keep a concise optimization summary and repair references before removing the evidence package. |

“Archive” can mean relying on the Git history instead of adding another archive directory, provided the retained summary records the relevant source revision and conclusions.

## Keep as current or unique references

| Document | Reason to retain |
| --- | --- |
| [`README.md`](README.md) | Current operator manual, screenshots, and behavior reference. It serves a different audience/purpose from the architecture. |
| [`doc/qt-layout-controller.md`](../qt-layout-controller.md) | The main PyControls operating/configuration guide, including launch flags, pane menus, scaling, Columns, and buttons-file examples. The PyCab manual does not replace this content. |
| [`WORKSPACE_INPUT.md`](WORKSPACE_INPUT.md) | Focused public input API contract and named actions for current/future handheld adapters. |
| [`BUTTON_INPUT.md`](BUTTON_INPUT.md) | Shared button lifecycle, gesture/hold semantics, controller profiles, and relative-step contract. Trim historical inventories if desired; retain current semantics. |
| [`CATALOG_AND_NATIVE_FIXTURES.md`](CATALOG_AND_NATIVE_FIXTURES.md) | Focused ownership/performance evidence and explicit native-fixture conventions. It is short and useful for maintenance; architecture links to it. |
| [`GUI_THREAD_RISKS.md`](GUI_THREAD_RISKS.md) | Records what was fixed and what David consciously accepted. G10/G11 acceptance must survive cleanup. It could be shortened while retaining the register and decision evidence. |
| [`HAPTICS.md`](HAPTICS.md) | Current haptic design, native/SDL behavior, gain/level feedback, and troubleshooting. Research history can be trimmed separately. |
| [`STEAM_DECK_CONTROLLER_TEST_PLAN.md`](STEAM_DECK_CONTROLLER_TEST_PLAN.md) | Physical-device acceptance checks and binding coverage that automated Qt tests cannot establish. Keep the current checklist/chart; historical result logs are candidates for trimming. |
| [`SCREENSHOTS.md`](SCREENSHOTS.md) | Explains capture provenance and what screenshots do and do not validate. Keep with the manual's image set. |
| [`MIGRATION_HANDOFF.md`](MIGRATION_HANDOFF.md) | Current requested execution handoff for core integration, PyCab-Qt extraction, and Flatpak cutover in another chat. |
| [`UPDATE_EVALUATION.md`](UPDATE_EVALUATION.md) | Still-unresolved native source/package Update findings. It explicitly distinguishes evaluation from implementation and from the planned Flatpak mechanism. |
| [`doc/validation.md`](../validation.md) | Current core validation CLI reference, linked from the repository README. Not superseded by GUI architecture. |
| [`doc/ramp_claims.md`](../ramp_claims.md) | Core distributed ramp-ownership/timing contract. GUI command scheduling does not replace it. |
| [`doc/engine_state_known_issues.md`](../engine_state_known_issues.md) | Unique Core findings, characterization evidence, and owner decisions. It is pinned to an older baseline and needs revalidation before treating its “Open” list as current. Lack of incoming links does not justify deleting unresolved findings. |
| [`doc/train-consist-discovery-plan.md`](../train-consist-discovery-plan.md) | Unique packet evidence and proposed future server-side reconciliation work. Its opcode interpretations need updating to the current `ASSIGN_TRAIN`/`ROAD_SPEED` decoding; that makes it a correction candidate, not a safe deletion. |

## Assets and nested reference material

- Keep `doc/pycab-qt/screens/` with the manual and screenshot reference. Before removing any image, check Markdown **and HTML** image references; the manual uses `<img src=...>` extensively.
- Keep the two GPIO/I2C PDFs in `doc/reference/` while the existing hardware/Tk implementation is retained. They are not obsolete merely because the Deck does not use GPIO.
- `doc/design-references/2026-11-08/` is historical design evidence. It can be archived separately if no longer useful, after checking its README and the original architecture-document links.
- This review did not establish that `doc/fonts/` or `doc/images/` is safe to remove. Fonts/images are assets, and some may have callers outside the two reviewed documentation directories; perform a usage/license check before treating them as unused.
- Raw test-performance evidence is optional historical material, but report/data links should be preserved or removed together as described above.

## Suggested cleanup sequence

1. Review the three strongest candidates and remove them in one documentation-only change, repairing the two haptics-document links.
2. Move the original architecture checklist's unresolved items into the active handoff/backlog, then remove `doc/qt-ui-rearchitecture.md`.
3. Shorten the Deck handoff while preserving its required path and unique decisions; keep the focused API, risk, haptic, and verification documents.
4. Decide whether historical profiling/consolidation reports are useful enough to retain. Remove them only after carrying forward their conclusions and repairing links.
5. Consolidate the two migration documents when their next execution chat no longer needs both. Preserve publication, rollback, and package-boundary detail.
6. Check relative links, HTML image sources, exact filename references in `AGENTS.md` and tests/scripts, and the remaining documentation index after each removal.

The recommended steady-state set is the operator manual, PyControls guide, architecture, focused input/haptic/threading contracts, physical acceptance plan, screenshot provenance, active migration handoff, and unresolved Core/Update work. Historical per-chat instructions and completed-investigation narratives need not all remain active documents.
