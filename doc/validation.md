# Validating layout state and Base 3 configuration

`validate` checks PyTrain's synchronized state and its received Base 3 configuration.
It reports findings through the normal PyTrain logger. It does not repair records,
change configuration, operate devices, clear caches, or save corrected state.

## Usage

Inside the PyTrain CLI:

```text
validate
validate engine
validate engine 12
validate train 550 -verbose
validate route 3
validate switch
validate accessory 7
validate lcs
validate asc2 10 -verbose
```

The same arguments work with the installed standalone `validate` program. Standard
connection options follow the existing CLI conventions:

```shell
validate -server 192.168.1.100
validate engine 12 -base 192.168.1.124
validate asc2 10 -client -verbose
```

From a source checkout, use `python cli/validate.py` or
`python -m src.pytrain.cli.validate`. Installing the updated package registers the
`validate` console script.

With no scope, validation includes engines, trains, switches, accessories, routes,
and LCS devices. Supported device scopes are `asc2`, `amc2`, `bpc2`, `stm2`, and
`irda`. `lcs` selects all device types. Scope names accept unique abbreviations.
Use a specific object scope or device type before an ID; `validate lcs 10` is
ambiguous and is rejected. For a device scope, the ID identifies the configured
parent device, whose configured ports are also checked.

A single-object check validates the selected object rather than running all checks
and filtering the output. It snapshots the other loaded records as context. For example,
`validate engine 12` checks the train assignment and relevant consist membership;
`validate route 3` expands that route's subroutes. Linked-list membership is checked using
the full scope, even when checking one object; only the selected object's absence
is reported.

## Logging and unavailable evidence

Without `-verbose`, the command logs detected problems and inconclusive checks.
`-verbose` (also `--verbose`) adds per-object progress, undefined field details,
port counts, and a final issue/inconclusive count. Each scope or selected object
with no validation errors receives a short confirmation, even without verbose.
If checks were inconclusive, the confirmation includes their count; it does not
claim that those checks passed. With no scope, confirmations are reported for each
object scope and LCS device type, including empty scopes. Findings do not change the
standalone program's exit status; consumers should use the log messages.

Invalid values use readable field names and `expected: <value>; found: <value>`
wording. Examples of findings and confirmations:

```text
Engine 12: Speed incorrect; expected: 0 - 199 or 255 (undefined); found: 200
Engine 10: assigned to pseudo-train 101, but no matching 4D train found
Engine 737: assigned to Train 450, but not listed in its consist
Engine 21: assigned to Train 20, but engine's Train TMCC ID is incorrect; expected: 20; found: 255
Train 20: Engine 21's Train TMCC ID is incorrect; expected: 20; found: 255
Train 550: Invalid Pseudo-train ID; expected: 100 - 127 or 255; found: 99
Route 9: Record type incorrect; expected: 2; found: 255
Engine 74: no validation errors found
Switch: no validation errors found
Engine 74: Invalid Train TMCC ID; expected: 1 - 98 or 255; found: 0
Switch 7: not found in the switch linked list starting at record 100
Route 3: Switch 8 has conflicting THRU/OUT settings after subroute expansion
```

Unavailable configuration and unavailable sentinel replies are explicitly labeled
`inconclusive`; they are not proof of corrupt data. Standalone execution waits for
initial synchronization, like the other administrative commands. If an interactive
session is still synchronizing, validation reports that condition and should be
retried after synchronization completes.

Validation operates on detached snapshots rather than modifying live state. The
snapshot is captured separately under each object's lock, not as one atomic
snapshot of the whole layout. If configuration is changing during validation,
rerun it after those changes finish.

## Checks

- State IDs, store keys, configuration identity, record types, and 4D record numbers.
  Legitimate road-number aliases are skipped when their canonical state exists.
  Engine markers 12/14 and train marker 13 are accepted for 4D records, alongside
  the standard 4/3 markers retained by library-created defaults; 2D records use
  the standard scope markers.
- Raw field ranges and recognized enum values, including string capacity and
  recorded lengths. Byte storage limits are checked for numeric mapped fields.
- Membership of named, configured 2D records in their actual scoped linked list, starting
  from record 100. Different ordering or backward pointers alone are not errors.
  Only objects absent from the traversed list are reported. A visited set prevents
  cycles from hanging validation. IDs 1–98 are checked; 101 terminates the list.
  Unnamed records receive `Road Name and/or Road Number not set` rather than an
  index-membership error, matching `reindex`'s inclusion rule. They still receive
  the other applicable validation checks.
  An unavailable header makes membership inconclusive rather than proving absence.
- Engine/train membership in both directions, missing/deleted references,
  duplicate consist members, multiple train membership, head/tail assignments,
  position/direction bits, protocol flags, and accessory/train-linked references.
- Hybrid 4D consists: each 2D engine's pseudo-train assignment must uniquely resolve
  to the owning 4D train. 4D engine assignments resolve by Base 3 record number,
  including record number zero.
- Route component references, component capacity, direct/indirect cycles, and
  conflicting switch positions after subroute expansion.
- LCS deletion protection, configuration availability, type/parent ownership,
  mode-dependent scope/address coverage, missing port states, overlapping claims,
  and configured spans outside the supported address range. Sensor Track accessory
  proxies use their parent IRDA configuration rather than a separate accessory
  configuration record.

Duplicate names or road numbers alone are not errors. Deleted state tombstones
are not checked as active objects, but references to them are reported.

## Record type versus record number

`record_type` is the marker at byte offset `0x02` inside the configuration
record. It identifies the database record category and is separate from the
engine's locomotive type. Standard 2D engine/train markers are 4/3. Received 4D
engine records include markers 12 and 14, and 4D train records use 13. These
values are read from the Base 3; validation does not rewrite them.

A 4D object's `record_no` is its internal database slot assigned by the Base 3,
not its TMCC ID. There is no fixed expected record number for an engine or train.
Zero is valid. Validation checks the range 0–65534, uniqueness within the scope,
and consistency with references. The value 65535 (`0xFFFF`) is an unset-reference
sentinel, not a valid assigned record number.

For a 4D engine, `train_record_no` identifies the containing train's database slot.
It must resolve to that train's record number. Neither this value nor the object's
own record number is something users should choose or change to satisfy validation.

## Field scales and special values

Checks use the raw Base 3 fields before the state properties convert or clamp them.
In particular, Base 3 stores TMCC speeds on the same 0–199 scale as Legacy speeds;
a displayed TMCC speed uses 0–31.

| Raw configuration field | Accepted values |
| --- | --- |
| Speed, target speed, speed limit, maximum speed | 0–199, or 255 for undefined |
| Smoke | 0–3, or 255 for undefined |
| Train brake | 0–15, or 255 for undefined; command scale is 0–7 |
| Momentum | 0–127, or 255 for undefined; command scale is 0–7 |
| Train unit, 4D train unit | 0–7, or 255 for undefined |
| Road name length | 0–31, or 255 for undefined |
| Road number length | 0–4, or 255 for undefined |
| Control, sound, engine type/class | Known protocol values, or 255 |
| Fuel and water | 0–255; 255 means full and is valid |
| Packed RPM/labor, status/lighting and other byte fields | 0–255 |

`None` is treated as unavailable rather than an out-of-range number. Some fields
have only a known storage width, not a documented semantic range. Validation does
not invent narrower limits for those fields or reserved bits. The combined
RPM/labor byte can also represent sound state on passenger/freight cars, so its
full byte range is accepted. Engine class 255 is the recognized Universal class.

## Implementation

`ValidateCli` extends `CliBase` and `ValidateCmd` extends `CommandBase`. The installed
console script, source launcher, and interactive command registry use that same
implementation. `StateValidator` in `src/pytrain/db/validation.py` contains the
checks and retains structured `Finding` objects as well as logging them.

State lookups do not create records. Train relationships are resolved from snapshot
maps, not lazy indexes. The only outbound requests constructed by validation are
`BASE_MEMORY` reads of record 100 for relevant alphabetical lists. These subscribe
to the specific scope/address and wait up to 15 seconds total; subscriptions are
removed afterward. The PDI dispatcher delivers these headers to the explicit
scope/address reader while keeping them out of scope-wide component updates.
A missing usable reply is inconclusive, even if the header exists on the Base 3. No write flags, control
commands, repair routines, or reindex operations are used.

The command checks what the existing state/configuration models preserve. It
does not reread every Base 3 record or reconstruct fields discarded during packet
parsing. Future protocol fields should gain semantic checks only when their
encoding and sentinel conventions are established. Add boundary/sentinel tests
and relationship tests when extending the validator.


## Repair of unset train assignments

Startup repair is disabled by default. Start a server with `pytrain.py -base -repair`
to enable it. The startup `-repair` option is server-only: on a client it logs a
warning and is ignored. `StartupState` defaults to `repair=False`, which also
avoids collecting repair snapshots.

### Interactive resync

Enter `resync -repair` (or `resync_repair`) on a client or server to run a fresh
scan and repair operation on that instance. The client coordinates its own scan
and decisions. It sends ordinary PDI requests through the existing server proxy;
it does not forward an administrative RESYNC request. The server transports those
requests to the Base 3 and distributes the replies to all clients as usual.

To explicitly request execution on the server instead, use `resync server -repair`
or `resync_repair server`. These use the administrative state-update transport.
Neither form changes the server's startup `-repair` setting. Plain `resync` keeps
its existing routing and behavior. Resync returns immediately; only initial
startup waits for synchronization (unless `-no_wait` is set). `StartupState` owns
the background scan; there is no extra wrapper thread. An instance already
running a scan logs and ignores another request until its scan finishes.

Clients must receive fresh 4D discovery counts and first/end record pointers as
well as component records. The server forwards these discovery replies without
publishing them as engine/train state. Update both client and server to include
this forwarding support before testing client-side repair.

### Repair eligibility and writes

After a fresh scan, a 2D engine is eligible only when both its Train TMCC ID and
train unit are 255 (undefined), and exactly one active train's consist identifies
it as an engine member. Accessory and train-link entries do not establish
membership. A 2D train supplies its normal ID; a hybrid 4D train must supply a
valid pseudo-train ID that no other active 4D train owns. Position and orientation
come from the consist member's low three flag bits.

`CompData.field_to_updates` creates one update package for bytes `0x1C` and
`0x1D`, followed by a complete `BaseReq` engine-record reread. A guard rejects
packages outside those two bytes before any write; linked-list bytes 0 and 1 are
never part of this repair. The normal PDI dispatch path applies the reply on the
server and forwards it to clients. The startup walker is unsubscribed before
refetching so those replies cannot restart discovery. No locomotive reset or
programming commands are sent.

Repairs require complete, correlated engine/train replies from the current scan,
including complete 4D discovery when enabled. Timeouts, failed/truncated replies,
missing records, ambiguous membership, invalid pseudo IDs, and partially populated
assignments do not authorize writes. Assignments changed in live state during
discovery are preserved. Four-digit engines use a different assignment field and
are excluded. With 4D discovery explicitly disabled, only the scanned 2D rosters
participate. Programmatic client scans supply their normal proxy through
`StartupState(request_sender=...)`, while listening on the local PDI listener.

Repairs and skipped ambiguous cases are logged. Live state is not changed
optimistically; a Base 3 reread supplies the updated values. `validate` remains
read-only and does not initiate repairs.

### Administrative command definitions

Synthetic variable-command IDs `0xFE00` through `0xFEFF` are reserved for PyTrain
administration. `0xFE00` is RESYNC with a one-byte options payload: bit 0 enables
repairs; all other bits must be zero. This leaves 255 IDs available. The `0xF100`
through `0xF1FF` range remains reserved for ramp coordination. These are command
IDs, not packet prefixes or Lionel commands; no sync-command slot is consumed.

`PyTrainCommandReq` is a generic envelope. Add commands by declaring an ID,
payload length, optional default bytes, simple one-byte range, and execution
policy using `PyTrainCommandDef` in `PyTrainCommandEnum`. Register the name in
`ADMIN_COMMAND_TO_ACTION_MAP` and add its interpretation to the administrative
handler. The request envelope needs no command-specific changes.

`PyTrainCommandDef` defaults to `server_only=True`. Such requests are forwarded
when entered on a client and refused if delivered to a client for execution.
RESYNC declares `server_only=False`, allowing local execution on either role.
`PyTrainCommandReq.server_only` and `can_execute(is_server=...)` expose this policy
to both senders and receivers. The startup CLI restriction is independent of an
interactive request's execution policy.

Construct requests with `PyTrainCommandReq.create(command, data_bytes=...)`.
Explicitly forwarded requests use the state-update transport and existing
variable-command checksum/decoder. Fixed engine/address-1 framing is only an
envelope; it never selects a locomotive. SYNC handles administration independently
of device-state updates or command rebroadcasts. Unknown IDs, flags, framing, and
invalid checksums are rejected. The `resync_repair` registry entry and reverse
lookup share the same synthetic RESYNC command, whose default payload enables
repairs. Explicit payload zero disables repairs for that scan.
