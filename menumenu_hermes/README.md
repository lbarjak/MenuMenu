# MenuMenu for Hermes Agent — read-only integration

This sibling module is a read-only local integration for the installed
[Hermes Agent](https://hermes-agent.nousresearch.com/docs) CLI/gateway. It uses
the existing MenuMenu adapter contract, task-oriented command catalog, live search,
personal panels and visual skins without changing `menumenu/`. No Hermes
installation is required for the core or the simulator.

## What the adapter exposes

Adapter ID: `hermes`. Application label: **Hermes Agent**.

### Indicators (state fields)

| State field ID | Label | Source |
| --- | --- | --- |
| `hermes_version` | Hermes version | Gateway `identify.code_version` / `status.code_version`; otherwise the cached allowlisted `hermes --version` probe. |
| `hermes_profile` | Profile | Gateway `identify.profile`. Shows `Unavailable` while the gateway is offline. |
| `hermes_gateway` | Gateway status | Gateway `status.gateway_state` (fallback `identify.state`), e.g. `Running`, `Draining`, `Starting`; `Stopped` when the gateway is offline. |
| `hermes_active_agents` | Active agents | Gateway `status.active_agents` (a bounded non-negative integer). |

### Actions

| Action ID | Label | Transport | Availability |
| --- | --- | --- | --- |
| `hermes.refreshStatus` | Refresh gateway status | Control socket `identify` + `status` | Enabled while Hermes is available (binary or gateway). It re-queries the gateway immediately, bypasses the snapshot cache and reports the live state. It is also available when the CLI exists but the gateway is offline, where it reports that the gateway is not running. |
| `hermes.checkVersion` | Check Hermes version | Fixed argv `hermes --version` | Enabled only when a usable Hermes executable exists. It runs the CLI once, refreshes the version cache and the indicator, and works while the gateway is offline. |

The catalog is always visible, including when Hermes is not installed. A
disconnected or unknown binding stays in the panel and is disabled, following the
MenuMenu contract. When the Hermes binary exists but its gateway is offline the
adapter is still considered connected, so CLI-only actions remain enabled while
the gateway indicator shows `Stopped` and profile/active-agent values show
`Unavailable`.

## Local interface used

### Read-only control socket

- Path: `$HERMES_HOME/gateway.sock` (default `~/.hermes/gateway.sock`), or a private
  `$HERMES_HOME/gateway.sock.path` pointer naming an absolute socket in a private
  directory (the Hermes short-path fallback).
- The home directory, socket and pointer must be owned by the current user, have no
  group or other permission bits, and the socket must be a real Unix socket
  (`lstat`, not a symlink or regular file). Untrusted or ambiguous paths are ignored.
- Requests are one JSON line: `{"protocol":1,"id":1,"verb":"identify"}` then the same
  for `"status"`; one response line is read with a bounded deadline
  (`SOCKET_TIMEOUT = 0.3` s per request) and a 64 KiB response cap.
- Responses must be JSON objects with integer `protocol == 1`, boolean `ok == true`,
  matching `id == 1`, an object `result`, and result `protocol == 1`. `identify`
  must report `kind == "hermes-gateway"` and, when present, `runtime_protocol == 1`.
  Version, profile, state and active-agent fields are validated by type and
  length; unknown or malformed fields become `Unavailable` rather than being shown.
- Only `identify` and `status` are ever sent. No private verb, `session-ticket`,
  WebSocket RPC, gateway mutation, auto-start or reconnect loop is used.

### Fixed CLI allowlist

The only CLI action is declared in `commands.json`:

```json
{"id": "hermes.checkVersion", "transport": "cli", "argv": ["--version"]}
```

The adapter resolves the executable from the optional `binary` constructor
argument, otherwise `HERMES_BIN`, otherwise `shutil.which("hermes")`. It does not
use a shell (`subprocess.Popen(..., shell=False)`), runs the fixed argv tuple
unchanged, passes no user input, discards stderr except for counting it toward the
limit, and bounds both time (`COMMAND_TIMEOUT = 2.0` s) and captured output
(`MAX_COMMAND_OUTPUT = 64 KiB`, process killed on overflow). ANSI escapes and
control characters are stripped; only a parsed `Hermes Agent v<version>` token is
displayed. A failed, slow, oversized or unexpected probe becomes a short failure
result and an `Unavailable` indicator rather than raw output.

### Caching

- `snapshot()` caches the discovered state for `SNAPSHOT_TTL = 1.0` s. The MenuMenu
  UI polls every second and calls `snapshot()` several times per refresh, so this
  avoids duplicate socket queries.
- The CLI version probe is cached for `VERSION_CACHE_SECONDS = 300` s per resolved
  binary path, including negative results, so a slow or broken executable cannot
  stall the UI on every poll. **Check Hermes version** always forces a fresh probe;
  a gateway-reported version is preferred while the gateway is online.

## Evaluated but excluded: Prompt budget and Doctor

Both were measured against the locally installed Hermes v1.0.4 on 2026-12-21
before being excluded:

| Command | Wall time | Output | Decision |
| --- | --- | --- | --- |
| `hermes --version` | ≈0.69 s | 209 bytes, one version banner | Included as the CLI action and fallback version source. |
| `hermes prompt-size --json` | ≈6.83 s | 15,836 bytes JSON | Excluded: far longer than the synchronous Tk invocation budget; the window would freeze for several seconds. Revisit only with a non-blocking invocation design. |
| `hermes doctor` | ≈14.96 s (exit 1 in this environment) | 5,968 bytes formatted report | Excluded: long runtime, long multi-line output that does not fit the status-bar `Result.message` contract, and human-formatted output that cannot be safely summarized without parsing. |

The control-socket status path is the fast alternative for the useful subset of
doctor-style gateway state.

## Try it

With Hermes installed and optionally its gateway running:

```bash
python3 -m menumenu
```

On Home, select **Hermes Agent**. The **Indicators** tree shows the four live
fields; the default task-oriented taxonomy places **Check Hermes version** and
**Refresh gateway status** under **Status**, **Gateway** and **Diagnostics**. The
catalog's **Edit command catalog...**, live **Search commands** field, personal
panels and skins work as for any registered adapter. Personal panels can bind
controls to the four indicator IDs and the two action IDs above.

Without Hermes installed the catalog remains visible and every action is disabled.

## Scope and limitations

- Read-only by design: no prompt submission, session transcript access, session
  tickets, WebSocket RPC, gateway start/stop/restart, configuration writes or
  arbitrary command execution.
- No session content, `.env`, `config.yaml` or credential values are read or
  displayed.
- One local profile is inspected at a time: `HERMES_HOME` (default `~/.hermes`).
  Named profiles can be targeted by launching MenuMenu with a different
  `HERMES_HOME`.
- The gateway probe runs synchronously inside `snapshot()`/`invoke()` as required
  by the current MenuMenu adapter contract. The version probe is cached to keep
  that bounded; long-running Hermes commands remain excluded.
- The control-socket protocol is implemented defensively for protocol version 1.
  A future Hermes protocol change is rejected (gateway shows `Stopped`) rather than
  guessed at, while the CLI version action continues to work.
- This module is an experimental prototype integration, consistent with MenuMenu
  0.2.0; no production plugin discovery or transport layer is introduced.

## Tests

`tests/test_hermes.py` uses a temporary `HERMES_HOME`, a fake Unix-socket gateway
server and a fake `hermes` executable. It covers catalog/taxonomy availability,
runtime binding, offline CLI-only actions, fixed argv (including no shell), version
parsing, caching, timeout and output caps, socket permission/ownership checks,
pointer fallback, malformed protocol responses, status states, hanging sockets and
a graphical catalog/personal-panel smoke test. No real Hermes process is started
by the tests.
