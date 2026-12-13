# Acknowledged cache distribution

`PyTrain.current().publish_accessory_config(content, **options)` publishes UTF-8
JSON bytes for the shared layout's `accessory_config.json`.
`PyTrain.current().invalidate_cache_file(cache, path, **options)` invalidates one
cache-relative file. Both APIs are synchronous: call them from a worker thread,
then deliver the receipt to the UI thread. They do not reload accessory objects
already in memory.

```python
from pytrain.cli.pytrain import PyTrain

# Execute in the application's worker, not its UI event handler.
receipt = PyTrain.current().publish_accessory_config(
    b'{"accessories": []}',
    expected_hash=previous_server_hash,
)

receipt = PyTrain.current().invalidate_cache_file("engine_info", "12345.json")
```

The optional `expected_hash` is the SHA-256 hex digest of the server's currently
stored file. Passing `None` requires the server file to be absent. Omitting the
option allows an unconditional operation. A mismatch returns `conflict` without
changing or propagating the requested file.

Clients route requests through the connected server. The server serializes
operations, journals an accepted revision, and captures the currently registered
client set. It then waits for each captured node's application receipt. It does
not run a transaction across all nodes. Newly connected nodes obtain the latest
server state through background cache synchronization.

## Configuration and backups

Publication updates the configured shared cache and any existing top-level
`accessory_config.json` in each node's working directory. These are the standard
canonical configuration search locations. Before replacing different existing
bytes, the node saves a sibling `accessory_config.json.backup-<sha256>` file.
Backups contain the prior bytes and are reused only if their content matches.
An identical retry creates no additional backup and retains the accepted
revision, while still retrying every captured peer.

The cache and active file are replaced atomically one file at a time. If backup
creation or either replacement fails, that node reports failure; another node
may already have applied the revision. A retry repairs the same accepted
revision. Caller-selected alternate configuration filenames are outside this
canonical-file API.

Validation uses no GUI imports. JSON must be a list, or an object containing an
`accessories` list. Entries must be objects with nonempty `instance_id` and `type`
strings, and instance IDs must be unique. Accessory-specific resource validation
and in-memory reload remain the caller's responsibility.

## Receipt contract

The receipt is a dictionary. Inspect `status`, `accepted`, and every member of
`nodes`; server acceptance alone is not success across the layout.

| Field | Meaning |
| --- | --- |
| `status` | `committed`, `unchanged`, `partial`, `conflict`, `unavailable`, `unsupported`, `timeout`, `offline`, or `failed` |
| `accepted` | `True` means the server journal accepted the revision; `False` means rejection or definite unavailability; `None` means a lost response leaves acceptance unknown |
| `epoch`, `revision` | Server authority identity and accepted ordered revision, when available |
| `hash` | Desired/server SHA-256 digest; `None` denotes absence |
| `nodes` | Captured targets: `server` and `host:sidecar_port`; each target has an independent outcome |

A confirmed node contains `status: confirmed`, `revision`, `hash`, `active_hash`,
`active_path`, and `backups` (original-path to backup-path mapping). Publication
success requires both stored and active hashes to match. Invalidation confirms
cached-file absence; a separate top-level configuration is not deleted.
A failed target instead reports an error or its `unsupported`, `offline`, or
`timeout` status. Older sidecars lack the versioned capability and are never
reported as confirmed. A timeout may occur after a write, so retry/reconcile
rather than assuming that nothing changed. Network requests have bounded
connection/read timeouts; total operation time also depends on the captured
number of clients.

`committed` and `unchanged` with complete node receipts confirm the captured
set. `partial` means the server accepted the revision but at least one node did
not confirm it. Nodes absent from the captured set are not silently counted as
successful. Repeat the operation to obtain current acknowledgments; an unchanged
server file does not skip lagging clients.

## Invalidation, regeneration, and reconnects

Registered caches are `engine_info`, `engine_images`, and `config`. Paths must be
relative, contain no traversal or hidden components, and resolve inside the
configured cache root. Configuration distribution registers only
`accessory_config.json`. Each publication is limited to 4 MiB; aggregate sidecar
payloads retain the existing cache transport limit. An invalidation touches the
specified file, not unrelated cache entries.

The hidden `.cache-distribution.state` journal retains authoritative content or
an invalidation marker. Background snapshots cannot overwrite managed files or
resurrect invalidated files. Restart repairs interrupted applications from the
journal. Ordinary per-resource repair failures are logged and retained as failed
outcomes while listener startup and repair of other resources continue. A later
explicit retry can repair that resource. Offline clients reconcile the latest authority when they reconnect;
they cannot upload an old generation to undo an acknowledged operation.

Existing derived-cache writers call `CacheSyncManager.notify_cache_changed()`
after writing. For a managed path, that notification captures the new bytes and
the writer's observed authority generation. The worker publishes the next
generation only if the server still has that observed generation. This permits
automatic recreation after invalidation and subsequent ordinary cache refreshes,
while rejecting stale writer output. Unmanaged files retain normal cache sync
behavior. External writers that do not notify PyTrain must explicitly publish
regenerated bytes through
`CacheSyncManager.current().publish_cache_file(cache, path, content)`.
Configuration recreation always uses explicit publication.

Authority assumes one current server. Its persisted epoch survives restarts;
a different server's epoch replaces the prior authority on reconnect. The
protocol uses the existing trusted sidecar network model and does not implement
multiple-server consensus.
