# MenuMenu for Hermes Agent — read-only integration

This sibling module is a read-only local integration for the installed
[Hermes Agent](https://hermes-agent.nousresearch.com/docs) CLI/gateway. It uses
the existing MenuMenu adapter contract, task-oriented command catalog, live search,
personal panels and visual skins without changing `menumenu/`. No Hermes
installation is required for the core or the simulator.

## What the adapter exposes

Adapter ID: `hermes`. Application label: **Hermes Agent**.

### Indicators (state fields)

| State field ID | Label | Source and meaning |
| --- | --- | --- |
| `hermes_version` | Hermes version | Gateway `identify.code_version` / `status.code_version`; otherwise the cached allowlisted `hermes --version` probe. |
| `hermes_profile` | Profile | Gateway `identify.profile`. Shows `Unavailable` while the gateway is offline. |
| `hermes_gateway` | Gateway status | Gateway `status.gateway_state` (fallback `identify.state`), e.g. `Running`, `Draining`, `Starting`; `Stopped` when the gateway is offline. |
| `hermes_active_agents` | Active agents | Gateway `status.active_agents` (a bounded non-negative integer). |
| `hermes_session_model` | Live session model | Model of active **chat** work units reported by the read-only gateway `active-work` verb. `Multiple models` when concurrent chats use different models, `No active turn` when none are active, `Unavailable` when the gateway or verb is unavailable. It never falls back to the configured default. |
| `hermes_default_model` | Default model (config) | Persistent configuration `model.default` (or legacy `model.model`) read with `hermes config get model --json`. |
| `hermes_provider` | Provider (config) | Persistent configuration `model.provider` from the same `model` document. |
| `hermes_reasoning` | Reasoning (config) | Persistent configuration `agent.reasoning_effort` read with `hermes config get agent.reasoning_effort --json`; supports string values and the `{enabled, effort}` form (`Disabled` when disabled). |
| `hermes_fallbacks` | Fallbacks (config) | Persistent fallback chain from `fallback_providers` and legacy `fallback_model`, merged and de-duplicated as `provider:model` entries. Empty is `None`; a long chain is shortened to fit 80 characters with `(+N more)`. |

Configured values and live values are deliberately separate fields with distinct
labels. An idle or unavailable live probe never displays the configured default as
the active session model; the tests assert this explicitly.

### Actions

| Action ID | Label | Transport | Availability |
| --- | --- | --- | --- |
| `hermes.refreshStatus` | Refresh gateway status | Control socket `identify` + `status` + `active-work` | Enabled while Hermes is available (binary or gateway). It re-queries the gateway immediately, bypasses the snapshot cache and reports the live state. It is also available when the CLI exists but the gateway is offline, where it reports that the gateway is not running. |
| `hermes.checkVersion` | Check Hermes version | Fixed argv `hermes --version` | Enabled only when a usable Hermes executable exists. It runs the CLI once, refreshes the version cache and the indicator, and works while the gateway is offline. |
| `hermes.refreshModels` | Refresh model configuration | Fixed read-only `hermes config get ... --json` probes | Enabled only when a usable Hermes executable exists. It starts a background, read-only refresh of the persistent model settings, returns `Refreshing model configuration...`, and publishes a completion notice (`Model configuration refreshed.` or `Model configuration refresh incomplete.`) through the application-neutral `Snapshot.notice` field; the UI replaces the pending message when that notice changes. It never selects or changes a model, provider or session. |

The catalog is always visible, including when Hermes is not installed. A
disconnected or unknown binding stays in the panel and is disabled, following the
MenuMenu contract. When the Hermes binary exists but its gateway is offline the
adapter is still considered connected, so CLI-only actions remain enabled while
the gateway indicator shows `Stopped` and profile/active-agent/live-session values
show `Unavailable` (or `No active turn` when the gateway answered).

The default task-oriented taxonomy has four top-level categories: **Status**,
**Models**, **Gateway** and **Diagnostics**. All three actions are placed twice;
**Refresh model configuration** appears under **Models** and **Status**.

## Local interface used

### Read-only control socket

- Path: `$HERMES_HOME/gateway.sock` (default `~/.hermes/gateway.sock`), or a private
  `$HERMES_HOME/gateway.sock.path` pointer naming an absolute socket in a private
  directory (the Hermes short-path fallback).
- The home directory, socket and pointer must be owned by the current user, have no
  group or other permission bits, and the socket must be a real Unix socket
  (`lstat`, not a symlink or regular file). Untrusted or ambiguous paths are ignored.
- Requests are one JSON line: `{"protocol":1,"id":1,"verb":"identify"}`, then the
  same for `"status"` and `"active-work"`; one response line is read with a bounded
  deadline (`SOCKET_TIMEOUT = 0.3` s per request) and a 64 KiB response cap.
- Responses must be JSON objects with integer `protocol == 1`, boolean `ok == true`,
  matching `id == 1` and an object `result`. `identify` and `status` results must
  carry result `protocol == 1`; the `active-work` result in the installed Hermes
  v1.0.4 does not carry that field, so it is accepted when absent but rejected
  when present and not `1`.
- `identify` must report `kind == "hermes-gateway"` and, when present,
  `runtime_protocol == 1`. Version, profile, state and active-agent fields are
  validated by type and length; unknown or malformed fields become `Unavailable`
  rather than being shown.
- For `active-work`, only `kind == "chat"` entries and their short `model` strings
  are inspected. Session keys, PIDs, tool names and any other fields are discarded
  and never stored or displayed. The work-unit list is bounded at 512 entries.
- Only `identify`, `status` and `active-work` are ever sent. No private verb,
  `session-ticket`, WebSocket RPC, gateway mutation, auto-start or reconnect loop
  is used.

### Fixed CLI allowlist

CLI actions are declared in `commands.json`; only `hermes.checkVersion` carries an
argv: `["--version"]`. Model configuration uses four fixed, read-only probes
defined in `menumenu_hermes/adapter.py`:

```
hermes config get model --json
hermes config get agent.reasoning_effort --json
hermes config get fallback_providers --json
hermes config get fallback_model --json
```

The adapter resolves the executable from the optional `binary` constructor
argument, otherwise `HERMES_BIN`, otherwise `shutil.which("hermes")`. It does not
use a shell (`subprocess.Popen(..., shell=False)`), runs fixed argv tuples
unchanged, passes no user input, and bounds time and captured output. The version
probe keeps `COMMAND_TIMEOUT = 2.0` s; the model probes run only on a background
thread with `MODEL_COMMAND_TIMEOUT = 6.0` s each and the shared
`MAX_COMMAND_OUTPUT = 64 KiB` cap (process killed on overflow). ANSI escapes and
control characters are stripped.

Model probe output is parsed as JSON and only whitelisted fields are retained:
`model.default`/`model.model`, `model.provider`, the reasoning value, and each
fallback entry's `provider` and `model`. `base_url`, API keys and all other fields
are ignored even if present in the payload. A non-zero exit is treated as
`Config key not set` only when that exact message is on stderr; other failures
become `Unavailable`. Nothing from model probe output is exposed as raw text.

### Caching and background loading

- `snapshot()` caches discovered state for `SNAPSHOT_TTL = 1.0` s. The MenuMenu UI
  polls every second and calls `snapshot()` several times per refresh, so this
  avoids duplicate socket queries.
- The CLI version probe is cached for `VERSION_CACHE_SECONDS = 300` s per resolved
  binary path, including negative results. **Check Hermes version** always forces a
  fresh probe; a gateway-reported version is preferred while the gateway is online.
- Model configuration is cached for `MODEL_CACHE_SECONDS = 300` s and refreshed on
  a daemon background thread so the synchronous Tk UI never blocks on the four
  CLI startup costs. While the first load runs the indicators show `Loading...`;
  after it completes the next snapshot shows the values. An explicit **Refresh
  model configuration** forces a fresh background load while keeping the previous
  values visible until the new result arrives. `auto_refresh_models=False` disables
  automatic loading; the explicit action still works.
- Measured on the installed Hermes v1.0.4 (2026-12-21): each `config get --json`
  probe starts a fresh CLI process (roughly 2–2.5 s cold, about 2.6 s when four
  probes run in parallel); the full background load from an initial snapshot took
  about 3.3 s while the socket/version snapshot returned immediately.

## Model management: implemented state and limits

Implemented as reliable read-only queries:

- **Live session model** — from `active-work` chat units only, with explicit
  `No active turn` / `Multiple models` / `Unavailable` states.
- **Default configured model** and **configured provider** — from `config get model`.
- **Reasoning level** — from `config get agent.reasoning_effort` (configured global
  value; shown as `Disabled` for the object disable form).
- **Fallback models** — from `fallback_providers` plus legacy `fallback_model`,
  merged, de-duplicated and summarized.

Evaluated and intentionally not implemented in this read-only phase:

- **Available models** — there is no supported, non-interactive, local read-only
  query for the available model catalog. `hermes model` is an interactive picker;
  the gateway `model.options` RPC and HTTP `/api/model/options` need a ticketed
  WebSocket/API-key session; `/v1/models` belongs to the optional API server and
  needs `API_SERVER_KEY`; provider catalogs may require network access. The adapter
  starts no network requests and uses no credentials, so these are not exposed.
- **Model switching (persistent)** — `hermes model`, `hermes fallback add/remove`
  and `hermes config set` write configuration; `hermes model` may fetch provider
  catalogs and requires a terminal picker. Silently invoking them from an
  action would violate the read-only, no-unconfirmed-change requirement.
- **Live-session model switching / live reasoning** — the gateway exposes
  session-scoped mutation RPCs and the session slash commands `/model` and
  `/reasoning`; reaching them requires session tickets and WebSocket RPC (or
  writing into a running session), both excluded here. The live provider and live
  reasoning overrides are therefore not verifiable through the read-only control
  socket; only configured values are shown and labelled as configuration.

The configured provider/reasoning may differ from the effective live session:
provider resolution can depend on environment/auth state, reasoning can be
overridden per model by `agent.reasoning_overrides` and per session by `/reasoning`.
The labels and documentation state this distinction rather than claiming the
configured values are live state.

## Proposal: application-neutral selection actions (not implemented)

Supporting model selection later should not add Hermes-specific behavior to the
core. A generic adapter capability would keep MenuMenu application-neutral:

```python
@dataclass(frozen=True)
class Choice:
    id: str
    label: str
    detail: str = ""
    enabled: bool = True

class ChoiceAction(Protocol):
    # Existing Action metadata gains optional kind="choice" and parameters.
    def choices(self, action_id: str) -> tuple[Choice, ...]: ...
    def invoke_choice(self, action_id: str, choice_id: str) -> Result: ...
```

The core would render a generic selection dialog (and optional confirmation for
state-changing choices) whenever an action declares itself as a choice action;
the adapter supplies the current choices from whatever source it supports. The
catalog stays a fixed list of canonical action IDs, personal panels keep binding
to action IDs, availability rules remain unchanged, and confirmations can state
the concrete target selected by the user. A Hermes adapter could then use this
for a future native `hermes model` launcher or a confirmed RPC-backed session
model switch without any Hermes logic in `menumenu/`. This is a proposal only; no
core contract change is included in this task.

## Evaluated but excluded: Prompt budget and Doctor

Both were measured against the locally installed Hermes v1.0.4 on 2026-12-21
before being excluded:

| Command | Wall time | Output | Decision |
| --- | --- | --- | --- |
| `hermes --version` | ≈0.69 s | 209 bytes, one version banner | Included as the CLI action and fallback version source. |
| `hermes prompt-size --json` | ≈6.83 s | 15,836 bytes JSON | Excluded: far longer than the synchronous Tk invocation budget; the window would freeze for several seconds. Revisit only with a non-blocking invocation design. |
| `hermes doctor` | ≈14.96 s (exit 1 in this environment) | 5,968 bytes formatted report | Excluded: long runtime, long multi-line output that does not fit the status-bar `Result.message` contract, and human-formatted output that cannot be safely summarized without parsing. |

The control-socket status path is the fast alternative for the useful subset of
doctor-style gateway state. Model configuration probes were also excluded from the
synchronous path because each CLI startup is roughly 2–2.5 s; they run in the
background loader described above instead.

## Try it

With Hermes installed and optionally its gateway running:

```bash
python3 -m menumenu
```

On Home, select **Hermes Agent**. The **Status overview** tree page shows all nine
fields; the default task-oriented taxonomy places **Check Hermes version**,
**Refresh gateway status** and **Refresh model configuration** under **Status**,
**Models**, **Gateway** and **Diagnostics**. Each action declares its relevant
state fields through the adapter-neutral `Action.related_state_fields` metadata,
so category and action pages show the matching compact label/value rows together
with their actions: **Models** shows all five model values with **Refresh model
configuration**, and **Gateway** shows the four gateway fields with **Refresh
gateway status**. Multiple placements of the same action repeat its state fields
on each page. The catalog's **Edit command catalog...**, live **Search commands**
field, personal panels and skins work as for any registered adapter. Personal
panels retain their card styling and can bind controls to all nine indicator IDs
and the three action IDs above.

Without Hermes installed the catalog remains visible and every action is disabled.

## Scope and limitations

- Read-only by design: no prompt submission, session transcript access, session
  tickets, WebSocket RPC, gateway start/stop/restart, model selection, configuration
  writes or arbitrary command execution. No paid model requests are started.
- No session content, `.env`, `config.yaml` raw text or credential values are read
  or displayed; only whitelisted configuration fields are parsed from
  `hermes config get --json` (which masks secrets on the Hermes side as well).
- One local profile is inspected at a time: `HERMES_HOME` (default `~/.hermes`).
  Named profiles can be targeted by launching MenuMenu with a different
  `HERMES_HOME`.
- Gateway and version probes run synchronously inside `snapshot()`/`invoke()` as
  required by the current MenuMenu adapter contract; model configuration avoids
  this by using a bounded background worker inside the adapter. Long-running
  commands remain excluded.
- The control-socket protocol is implemented defensively for protocol version 1.
  A future Hermes protocol change is rejected (gateway shows `Stopped`) rather than
  guessed at, while the CLI version and model actions continue to work.
- Available models and model switching remain future work, as described above.
- This module is an experimental prototype integration, consistent with MenuMenu
  0.2.0; no production plugin discovery or transport layer is introduced.

## Tests

`tests/test_hermes.py` uses a temporary `HERMES_HOME`, a fake Unix-socket gateway
server and a fake `hermes` executable. It covers catalog/taxonomy availability,
runtime binding, offline CLI-only actions, fixed argv (including no shell), version
parsing, caching, timeout and output caps, socket permission/ownership checks,
pointer fallback, malformed protocol responses, status states, hanging sockets,
background model configuration loading, credential-free parsing, refresh actions,
reasoning forms, fallback merge/truncation, live-session model states from
`active-work`, and a graphical catalog/personal-panel smoke test. No real Hermes
process is started by the tests.
