# Shared environment settings

PyTrain, PyTrainApi, and native PyTrainMcp installations can share three settings:
`LIONEL_API_KEY`, `PROD_INFO_URL`, and `OPENAI_API_KEY`. Before reading a local
`.env`, each app merges values from `shared.env` into that file. All unrelated
settings and comments remain intact. PyCab and PyControls inherit PyTrain startup;
the MCP voice feature also merges its explicit file before checking credentials.

## Location

The common file is `config/shared.env` under `PYTRAIN_CACHE_DIR`, or
`shared.env` directly under `CONFIG_CACHE_DIR` when that override is configured.
Without either setting, the default is `cache/config/shared.env` relative to the
working directory. Use the same absolute cache directory for every application
that should share settings. Different machines need their own accessible copy.

Cache location settings are resolved using process environment values first,
then the corresponding entries in the selected local `.env`. Reading these
location settings only bootstraps the cache lookup; application settings are
loaded after merging. Relative paths retain PyTrain's working-directory semantics.

For example, configure the following in each app's local `.env` or launcher:

```dotenv
PYTRAIN_CACHE_DIR=/absolute/path/to/shared-pytrain-cache
```

## Initial import and updates

After installing the updated PyTrain package, run:

```sh
pytrain-env seed --from /path/to/PyTrain/.env
pytrain-env seed --from /path/to/PyTrainMcp/.env
```

The equivalent command without reinstalling a console script is
`python -m pytrain_env seed --from /path/to/.env`, with PyTrain's `src` on
`PYTHONPATH` when using a source checkout. Both commands import only the three
registered keys. Existing shared values are preserved, so several source files
can contribute missing keys without overwriting earlier imports. To deliberately
replace shared values from a source, add `--replace`. The command prints the
common file's path, never credential values. It does not change its source file.

You can also edit the common file directly. Do not delete it as a disposable
cache: it is the authoritative configuration source for these keys. Keep a
protected backup. No command automatically imports local credentials upstream.

## Loading rules

* Shared entries replace local entries for the three registered keys.
* Missing shared entries preserve the corresponding local values.
* An explicitly empty shared value clears that key in local files.
* Explicit process environment values still take precedence at runtime.
* App-specific settings stay local, including PyTrainApi signing secrets and tokens.

Shared values are parsed literally, without shell expansion or dotenv
interpolation. App-specific settings retain their previous interpolation rules.
PyTrain and
PyTrainApi discover `.env` from the working directory upward. MCP chat/voice
retain their explicit launcher-root or working-directory file selection; the
standalone MCP server uses the working directory's `.env`.

PyTrain includes the lightweight `pytrain_env` package so preparing credentials
does not import the native runtime. MCP demo installations without PyTrain retain
local-only loading. Install the updated PyTrain package in the MCP environment
to enable shared cache support, including chat and voice.

Merges use a local advisory lock and atomic replacement, create changed files
with owner-only permissions, remove duplicate managed declarations, and avoid
rewriting identical files. Cooperating apps may prepare the same `.env`
concurrently. Syntax errors leave the existing file intact. PyTrainApi's explicit
credential regeneration preserves unrelated settings and reapplies shared keys.

Preparation reads the local cache without starting networking. Once connected,
the existing cache worker pulls the three shared keys from the selected PyTrain
server at connection time and at its normal polling interval (30 seconds by
default). Transfer uses the existing trusted-LAN sidecar connection without
encryption or authentication; no new packages, secrets, certificates, listeners,
or trust resets are introduced. App-specific values are never transferred.
Clients cannot upload shared settings over this API. Older servers simply leave
the client's cached copy intact. A replacement server's shared values become
authoritative on the next successful pull, with no identity setup.

Seed or update `shared.env` on the server. Client caches receive complete snapshots;
local `.env` files retain fallback values for keys absent from the snapshot. The
client's existing working-directory `.env` is merged after an update, and every app merges
its selected file before its next read. Existing in-memory settings are unchanged;
restart consumers after updates or after a client's first successful sync.

No network request is added to the early dotenv loading path. The worker uses the
existing bounded connection/read timeout and shutdown flag. Ordinary transfer
failures retain local settings and do not interfere with cache sync or lifecycle
operations. Cache clearing affects derived engine data and images, not shared
configuration. Keep the configuration cache across software updates and reboots.
