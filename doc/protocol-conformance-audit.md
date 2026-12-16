# Lionel protocol conformance audit

Review baseline: PyLegacy `98d30d3bd`, December 15, 2026. Scope: the shared Lionel Legacy protocol revision 1.22 and the archived LCS module specifications. The user reviewed and approved corrections for all eight findings, which are now implemented, along with the additional RECOVERY-001 stream-recovery fix. The detailed defect evidence below describes the original baseline; the current implementation and verification status are recorded separately. Tests construct and parse packets in memory and send nothing to a layout.

The authoritative local documents, original paths, hashes, and code correlations are listed in [the shared reference index](/Users/davids/Documents/dev/PyTrainReference/Lionel/README.md). These private documents remain outside this repository. Page numbers below are document/PDF page numbers. The STM2 `.doc` is an alternate copy, not an additional protocol revision.

## Findings and resolutions

Severity describes the demonstrated consequence in code, not an estimate of a particular layout's exposure. Confidence is high for each listed finding: a specification table or framing rule and an independent inert fixture demonstrate the discrepancy. Specification contradictions are listed separately rather than treated as implementation errors.

| ID | Severity | Component | Applied correction | Status |
| --- | --- | --- | --- | --- |
| SPEC-001 | High | BPC2 CONTROL2/CONTROL4 | Serialize the independent valid mask. | Resolved |
| SPEC-002 | Medium | ASC2 CONTROL3/CONTROL4 | Preserve encoded time 1; map encoded time 100 to the one-second default sentinel. | Resolved |
| SPEC-003 | Low | WiFi response-broadcast display | Display zero as enabled and one as disabled. | Resolved |
| SPEC-004 | High | Common PDI framing | Consume each escape and its following literal exactly once. | Resolved |
| SPEC-005 | Low | TMCC1 identifier helper | Compare the complete two-byte HALT word before prefix classification. | Resolved |
| SPEC-006 | Medium | SensorTrack DATA parser | Read both bytes of the validity masks and runtime; require both runtime bytes. | Resolved |
| SPEC-007 | Medium | Legacy cylinder effects | OFF is `20`; ON is `21`. | Resolved |
| SPEC-008 | Medium | Legacy Rule 17 lighting | OFF remains `F4`; AUTO is `F5`; ON is `F6`. | Resolved |
| RECOVERY-001 | Recovery limitation | PDI listener | Restart unfinished frames at an unescaped SOP while preserving escaped bytes across reads. | Resolved |

The following eight finding sections preserve the baseline code observations, packet comparisons, and proposed corrections used during review. They are historical evidence, not a list of remaining defects. All associated expected-failure markers have been removed.

### SPEC-001: BPC2 selected-port mask is replaced

**Reference:** BPC2 specification, pp. 10/12, CONTROL2/CONTROL4 `Values` and `Valids` fields. The mask selects which outputs the values affect. **Code:** `src/pytrain/pdi/bpc2_req.py:168`, `Bpc2Req.as_bytes`: `valids = self.values if self.valids is not None else 0`.

For device 6, values `00` and valids `26`, the independently calculated frames are:

| Action | Expected | Actual |
| --- | --- | --- |
| CONTROL2 | `D1 41 06 11 00 26 82 DF` | `D1 41 06 11 00 00 A8 DF` |
| CONTROL4 | `D1 41 06 13 00 26 80 DF` | `D1 41 06 13 00 00 A6 DF` |

An all-off values byte should still select ports via the nonzero mask. Suggested correction: serialize `self.valids` into its own field. Regression cases deliberately use different values and mask bytes so copying one into the other cannot pass.

### SPEC-002: ASC2 minimum nonzero pulse becomes default

**Reference:** ASC2 specification, pp. 11/12, CONTROL3/CONTROL4 time: units of 1/100 second; zero selects the one-second default. **Code:** `src/pytrain/pdi/asc2_req.py:215-216,227-228`, `Asc2Req.as_bytes`, converts the scaled value `1` into `0`.

For device 7, output/sub-ID 1 and time 0.01 seconds:

| Action | Expected | Actual |
| --- | --- | --- |
| CONTROL3 | `D1 3D 07 12 01 01 A8 DF` | `D1 3D 07 12 01 00 A9 DF` |
| CONTROL4 | `D1 3D 07 14 01 01 A6 DF` | `D1 3D 07 14 01 00 A7 DF` |

Suggested correction: preserve encoded time one; retain intentional default/profile semantics. In particular, CONTROL3's constructor normalizes input time zero to 1.0 seconds and serializes `64`, which is a valid equivalent one-second duration. That normalization is not this defect. Passing zero and 0.02-second boundary fixtures accompany the expected failures.

### SPEC-003: WiFi broadcast status labels have inverse polarity

**Reference:** WiFi specification, p. 10, RESPBCASTS response: `0` enabled, `1` disabled. **Code:** `src/pytrain/pdi/wifi_req.py:72`, `WiFiReq.payload`, labels one ENABLED and zero DISABLED.

Receiving `D1 36 01 12 00 B7 DF` should display `Broadcasts ENABLED`; receiving `D1 36 01 12 01 B6 DF` should display `Broadcasts DISABLED`. The current labels do the opposite. This is a display/interpretation finding; these fixtures do not demonstrate incorrect transmitted flag bytes. Suggested correction: reverse the label predicate.

### SPEC-004: PDI unstuffing retains escape state too long

**Reference:** PDI Command Reference, p. 3, STF (`DE`) escapes the following character. **Code:** `src/pytrain/pdi/pdi_req.py:130-134`, `PdiReq._calculate_checksum`, uses the preceding byte without resetting escape state after consuming an escaped literal.

The legal framed example `D1 36 01 12 DE DE DE DE 3F DF` contains the logical body `36 01 12 DE DE`. The helper instead returns `36 01 12 DE DE DE`. The checksum is `3F`. This can corrupt payloads independently of a module's command handling. Suggested correction: use an explicit consume-next-byte state, resetting after each escaped byte; preserve framing/checksum rules. The test calls the pure framing helper because no public method exposes the complete unstuffed logical body.

### SPEC-005: TMCC1 HALT helper classification cannot match

**Reference:** Legacy revision 1.22, pp. 4/6, system HALT `FE FF FF`, distinct from routes. **Code:** `src/pytrain/protocol/tmcc1/tmcc1_constants.py:58-64`, `TMCC1CommandIdentifier.classify`, compares a single first byte against the full-word value `FFFF`. That comparison cannot succeed; `FF FF` falls through to ROUTE.

Suggested correction: recognize the complete HALT word before prefix classification. This finding is deliberately limited to the helper. The request decoder can special-case HALT elsewhere; this audit does not claim that all HALT traffic is misrouted. A separate passing literal HALT encoding test protects the valid wire bytes.

### SPEC-006: SensorTrack two-byte prefix fields are truncated

**Reference:** SensorTrack specification, p. 10, DATA `Valid1`, `Valid2`, and `Runtime` each occupy two bytes; runtime range is 0–65535. **Code:** `src/pytrain/pdi/irda_req.py:113-114,123`, `IrdaReq.__init__`, slices `[3:4]`, `[5:6]`, and `[15:16]` rather than preserving both bytes.

The isolated prefix frame `D1 32 02 10 81 02 04 08 00 02 00 00 00 00 00 00 34 12 E5 DF` should retain little-endian values `0281`, `0804`, and `1234`; the parser stores `81`, `04`, and `34`. The fixture intentionally ends after runtime: it isolates the common leading fields and is not presented as a complete historical DATA record. Suggested correction: preserve the documented field widths, verifying the newer record variants before changing subsequent offsets. Runtime currently has no public accessor; its regression case narrowly inspects the decoded storage.

### SPEC-007: cylinder-clearing effect values are reversed

**Reference:** Legacy revision 1.22, p. 15, effects-trigger table: cylinder clearing OFF `20`, ON `21`. **Code:** `src/pytrain/protocol/multibyte/multibyte_constants.py:311-312,359-360` assigns ON `20`, OFF `21`.

The independent parameter-table fixtures assert OFF `20` and ON `21` in both ENGINE and TRAIN scopes, including the full packet checksum. Engine 1 OFF should encode `F8 03 74 FB 02 20 FB 02 64`; it currently encodes `F8 03 74 FB 02 21 FB 02 63`. Suggested correction after review: confirm no later authoritative erratum supersedes this table, then swap the two constants while preserving enum names and alias relationships.

### SPEC-008: Rule 17 AUTO and ON values are reversed

**Reference:** Legacy revision 1.22, p. 18, lighting-control table: Rule 17 OFF `F4`, AUTO `F5`, ON `F6`. **Code:** `src/pytrain/protocol/multibyte/multibyte_constants.py:584-586,643-645` assigns AUTO `F6`, ON `F5`.

The independent parameter-table fixtures retain OFF `F4` and assert AUTO `F5`, ON `F6` in both scopes, including full packet checksums. Engine 1 AUTO should encode `F8 03 7D FB 02 F5 FB 02 86`; it currently encodes `F8 03 7D FB 02 F6 FB 02 85`. Suggested correction after review: confirm no later authoritative erratum supersedes this table, then swap AUTO/ON constant values. The unchanged OFF case helps distinguish the two-row error from a group offset error.

## Coverage and interpretation

| Reference | Reviewed implementation and independent checks | Result / limit |
| --- | --- | --- |
| Legacy revision 1.22 pp. 4–9 | TMCC1/TMCC2 single-word command tables, ENGINE/TRAIN framing, numeric/speed/relative endpoints, assignment/orientation, momentum/brake/boost, sound/bell/horn, startup/shutdown, HALT | Literal packet tests; SPEC-005. Not all train-building operations are exposed as engine enums. |
| Legacy pp. 10–18 | Multibyte framing/checksum, worked cab-light packet, dialog, RailSounds effects/masks, physical effects and lighting parameter rows | Independent per-row literal fixtures in both scopes; SPEC-007/008. |
| PDI Command Reference | GET/SET/response roles, frame delimiters, checksum and escape handling | Literal module frames; SPEC-004. |
| AMC2 | Command/action tables and motor/accessory CONFIG/control grouping | Literal enum/role fixtures; no confirmed AMC2-specific defect. |
| ASC2 | Command/action tables, timed relay/group controls | Literal enum/role and timing boundary fixtures; SPEC-002. |
| BPC2 | Command/action tables, independent values/valid-mask relay controls | Literal enum/role and packet fixtures; SPEC-001. |
| CSM2 | Composed BPC2/STM2/SER2 functions and command/action tables | Supported through logical module primitives; absence of `csm2_req.py` is not evidence of missing wire support. Device-specific limits still matter. |
| SensorTrack | Command/action tables, CONFIG/DATA fields, leading two-byte masks/runtime | Literal enum/role and DATA prefix fixtures; SPEC-006. Later BLE record variants are outside the historical document. |
| SER2 | Command/action tables, generic `Ser2Req` in `lcs_req.py` | Literal enum/role and GET CONFIG fixture; no confirmed specific defect. |
| STM2 PDF and alternate DOC | Command/action tables, CONFIG/INPUT framing | Literal enum/role and GET CONFIG fixture; no confirmed specific defect. |
| WiFi | Command/action tables, RESPBCASTS polarity | Literal enum/role and received-response fixtures; SPEC-003. |

This is a static and inert-fixture reconciliation, not certification of physical modules, firmware timing, all optional records, or every malformed input. The tests use independent literal expected command fields/frames rather than computing expected values from the production constants they are checking. Shared framing arithmetic is separately checked against a published worked example. No claim is made that every possible parameter/address combination has been exhausted.

## Specification ambiguities and intentional differences

- Legacy quilling intensity is printed as 0–16 in a four-bit field. Only 0–15 fits. This requires clarification; the implementation must not be widened mechanically.
- `SHUTDOWN_DELAYED` intentionally aliases numeric 5; `SHUTDOWN_DELAYED_NOP` exposes the native `01FD` command. Matching enum names alone would incorrectly flag this as an opcode error.
- `RESET` and `RESET_ONLY` share wire bytes. `RESET_ONLY.is_ignore_impacts` suppresses generation of dependent outgoing commands in `CommandReq`; it does not promise that subsequent received packets leave all component state unchanged. `DependencyCache` in `db/component_state_store.py` models controller-observed impacts. This audit does not remove that behavior or treat the alias as a duplicate error.
- Legacy absolute-32 and assignment-to-train forms without ordinary engine enum entries are API/coverage gaps, not demonstrated wrong encodings of implemented entries. Consist construction and reporting require separate behavior-level review.
- AUX3, BLE/DCDS, Base3/D4 and synthetic ramping have later or implementation-specific provenance. Their absence from revision 1.22 is not evidence that those implementations are wrong.
- AMC2 p. 6's motor example contradicts its own motor index/percentage table. BPC2 p. 10's described selected relays do not match mask `26`; p. 12 examples use action `11` for CONTROL4 although its table says `13`. Fixtures follow the tables and do not reproduce those example inconsistencies.
- STM2 p. 10 response examples omit the action and use SET `4D` where the command table specifies RX `4E`. WiFi p. 10 configuration examples use GET `34` where the SET table specifies `35`. SER2 p. 4 prose says response `32` while its command table specifies `3A`. These are document inconsistencies, not confirmed implementation errors.
- SensorTrack's odometer description says four bytes while another value description and p. 13 say 24 bits. Its later record structure also evolved. Resolve those format/version questions before treating subsequent offsets as proven defects.

## Regression-test policy

During the pre-fix review, confirmed findings used narrowly scoped `pytest.mark.xfail(strict=True)` cases with specification-correct assertions. As each correction was approved and verified, its marker was removed. All SPEC-001 through SPEC-008 and RECOVERY-001 cases now run as ordinary passing tests. Independent literal expected fields and packets remain unchanged except where the approved one-second ASC2 sentinel changes an equivalent encoding. Existing tests that explicitly preserved defective behavior were corrected rather than weakened.

Future changes should retain specification-derived expected bytes, exercise complete packet decoding and relevant boundaries, run the full suite, and inspect modified tests in PyCharm. The documented ambiguities and API gaps above remain separate follow-up work; resolving these findings does not establish hardware or firmware certification.

### Parameter-table inventory

The multibyte fixtures cover 157 implemented documented rows in both ENGINE and TRAIN scopes: 71 dialog rows (pp. 13–14), 18 RailSounds effects rows (p. 15), all 18 masking rows (p. 17), 20 effects rows (p. 17), and all 30 lighting rows (p. 18). Parameter indexes are frozen from p. 12. Remaining documented API gaps are:

- Dialog: 19 of 90 nonreserved rows lack enum members: conductor All Aboard `30` (constant exists), scene keys `37`–`3C`, sequence controls `56`–`59`/`5C`–`5D`, and station-car scene keys `77`–`7C`.
- RailSounds: list start/end/next/previous `00`–`03` and selection range `C0`–`FF` (including named subway stops on p. 16) have no corresponding enum commands. The ground-light breaker `2A` appears under `WORK_BREAKER`; naming deserves clarification but the encoded value matches.
- Physical effects: four original subway controls `20`–`23` exist as `_CAB2` constants without enum members. Public subway commands use later `28`–`2B`/`2E`–`2F` values outside this table. Original pantograph `10`–`13` rows are available through `_CAB2` enum members and tested; later `18`–`1F` modes are outside this historical reference.

LCS action fixtures independently transcribe 90 action-table rows (71 unique members plus repeated CSM2 mappings) and 44 command-table rows (24 unique members). They check literal opcode bytes and GET/SET/response capabilities. These table checks complement the targeted complete-packet and parser fixtures; they do not assert complete behavioral coverage for every field.

## Original audit verification (before corrections)

- Installed full unit suite: **8237 passed, 35 skipped, 2 deselected, 19 strict expected failures** (12.72 seconds).
- New conformance cases: **657 passed, 19 strict expected failures** (676 total).
- Repository-configured Ruff formatting check passed for all three new test files; `git diff --check` was clean. Test names, comments, and docstrings received an American English language review.
- PyCharm 2026.2.6 inspections of all three new test files completed with **zero findings**, including warnings and weak warnings, using the built-in Default profile. The isolated inspection project accepted six exact Lionel/protocol spellings (TMCC, quilling, SensorTrack, MOTORCONFIG, RESPBCASTS, IRDA) in its project dictionary; grammar and all other inspections remained enabled. Hashes of every inspected file matched the installed source. Only the two protected-member accesses needed narrowly scoped, explained suppressions.

The full suite required normal local filesystem/process permissions: a sandbox-only attempt failed unrelated cache-distribution and multiprocessing-logging tests; the normal-permission rerun above passed. At that original audit stage, no production code had changed. Subsequent user-approved production corrections are summarized in the current status table above. Raw specification files remain outside the repository.

## Complete-packet and stream-recovery coverage

`tests/pdi/test_pdi_wire_packets.py` adds independent literal complete-packet fixtures for ASC2 controls, BPC2 selected outputs, STM2 switch responses, and Wi-Fi broadcast responses. Encoding checks use fixed expected wire bytes; decoding checks use `PdiReq.from_bytes` and assert actual fields. These are synthetic specification-derived vectors, not recorded hardware traffic.

Eleven ASC2 vectors cover reserved payload bytes and all three initial reserved-checksum values (`D1`, `DE`, `DF`), including an escaped literal `DE` immediately before the checksum escape. Corrupted checksums and missing framing delimiters are rejected.

Receive-stream tests run the production listener worker and `offer` path without a hardware reader, using a queue sink instead of the downstream dispatcher. Coverage includes every split point in four representative frames, one-byte delivery with processing checkpoints, concatenated packets, leading noise, rejected checksums and unsupported commands, and recovery after unfinished packets. Test cleanup joins each worker and verifies singleton reset.

### RECOVERY-001: recovery at a fresh unescaped start

Previously, the unfinished prefix `D1 3D 07 11` followed by two valid Wi-Fi responses caused the listener to consume the first response as part of the unfinished packet. The combined checksum failed, losing that response; only the second arrived.

The approved replacement retains escape state across transport reads. An escaped SOP/EOP/STF is literal data. A fresh unescaped SOP abandons only the unfinished candidate and starts a new packet. The original listener loop is retained as comments above its replacement, as requested. Incomplete input waits on the condition instead of spinning.

The expected-failure marker has been removed. Passing cases cover fresh starts after an escaped literal `DE` and twenty split-point recovery cases. A separate test preserves the important dangling-STF distinction: the following `D1` is literal, so recovery occurs at the subsequent complete frame. All wire bytes, including escape bytes, still reach the existing checksum validation.

## Current verification

- Full suite: **8,355 passed, 35 skipped, 2 deselected** in 13.24 seconds. **No failures or expected failures remain.**
- SPEC-008 AUTO and ON cases now pass in both ENGINE and TRAIN scopes; OFF remains covered by passing assertions. All audit and recovery expected-failure markers have been removed.
- Ruff formatting checks passed for the final modified Python files; `git diff --check` passed.
- PyCharm inspections of the final updated TMCC conformance test file reported **zero findings**, with warnings and weak warnings enabled. Its inspected SHA-256 matches the checkout. Other modified/new test files were inspected during the preceding review steps, with results corrected before completion.
- Inspections used the built-in Default profile in an isolated project. Legitimate Lionel/protocol terms were accepted in the project dictionary, and only narrowly explained suppressions were used for required protected accesses, runtime cases with inaccurate nonoptional annotations, and the inherited thread-start monkeypatch. No inspections were globally disabled.

All eight original findings and RECOVERY-001 are resolved. The specification ambiguities, later-format questions, and documented API gaps remain outside these fixes. No physical-layout or firmware validation is claimed. All work remains local and uncommitted; no layout commands were sent.
