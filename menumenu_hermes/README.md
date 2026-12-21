# MenuMenu for Hermes Agent — local integration

This sibling module integrates the installed
[Hermes Agent](https://hermes-agent.nousresearch.com/docs) CLI/gateway with
MenuMenu. Status and configuration inspection are read-only; the two model
selection actions perform an explicit, confirmed, verified change to the
**persistent default** in Hermes configuration. Running sessions are never
switched or restarted. It uses the existing MenuMenu adapter contract,
task-oriented command catalog, live search, personal panels and visual skins.
No Hermes installation is required for the core or the simulator.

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
| `hermes_default_model` | Default model (config) | Persistent configuration `model.default` (or legacy `model.model`) read with `hermes config get model --json`. This is the **selected/configured** model for new sessions, not proof of the live session model. |
| `hermes_provider` | Provider (config) | Persistent configuration `model.provider` from the same `model` document. |
| `hermes_reasoning` | Reasoning (config) | Persistent configuration `agent.reasoning_effort` read with `hermes config get agent.reasoning_effort --json`; supports string values and the `{enabled, effort}` form (`Disabled` when disabled). |
| `hermes_fallbacks` | Fallbacks (config) | Persistent fallback chain from `fallback_providers` and legacy `fallback_model`, merged and de-duplicated as `provider:model` entries. Empty is `None`; a long chain is shortened to fit 80 characters with `(+N more)`. |
| `hermes_agent_state` | Agent state | Verified live state from the background `active-work` poll: `Idle` when the gateway is healthy and there are no active work units, `Working` when work units exist, `Waiting for approval` when a unit reports `waiting_for_user`, `Error` when a unit reports `wedged` or the gateway state is degraded/error, and `Unavailable` when the gateway or `active-work` result is unavailable or malformed. Elapsed time is never used to infer state. |
| `hermes_work_units` | Active work units | Count and bounded kind summary of `active-work` units, e.g. `1 total (chat 1)` or `3 total (chat 2, cron 1)`; `0` when none. |
| `hermes_current_activity` | Current activity | Safe activity summary for active units: `Tool activity` (or `Tool activity (N chats)`) when a chat unit reports a current tool, `Chat turn (no tool reported)`, a bounded summary of non-chat kinds such as `cron 1`, or `No active work`. Tool names, arguments and session identifiers are not displayed. |
| `hermes_elapsed` | Elapsed time | Longest verified `elapsed_s` across active units, formatted as seconds/minutes/hours; `None` when there are no units, `Unavailable` when units exist without a valid elapsed value. |
| `hermes_pending_approvals` | Pending approvals | Number of active units reporting `waiting_for_user` as `N waiting (approval/input)`, `None` when zero, or `Unavailable` without active-work data. Hermes' read-only `active-work` verb exposes one boolean for approval or clarification prompts, so the value names both; MenuMenu never approves anything. |
| `hermes_last_activity` | Last activity | Most recent `idle_s` across active units, formatted as `<age> ago`; `Unavailable` when the runtime does not report it. It is informational only and never used to classify an agent as idle, stuck or waiting. |
| `hermes_completion_status` | Completion status | Current verified work status: `No active work`, `In progress (N)`, `Waiting for approval/input`, `Error reported`, `Gateway error`, or `Unavailable`. The read-only interface does not expose a durable last-completed run outcome, so MenuMenu does not invent or retain one. |
| `hermes_usage_session` | Session used for metrics | Identifies which stored session supplies the session-level metrics without exposing private content: `Most recent session · <source> · started <local YYYY-MM-DD HH:MM> · ref <8-hex SHA-256 of session id>`. The raw session ID, title, workspace, prompts, messages and tool content are never displayed. No session -> `Unavailable`. |
| `hermes_session_input_tokens` | Session input tokens | Cumulative input tokens of the active/most recent stored Hermes session, read from the numeric `sessions.input_tokens` column; formatted with thousands separators. `Unavailable` when no session or value exists. |
| `hermes_session_output_tokens` | Session output tokens | Cumulative output tokens of that session (`sessions.output_tokens`). |
| `hermes_session_cached_tokens` | Session cached tokens | Cumulative cached prompt tokens of that session, the sum of the stored `cache_read_tokens` and `cache_write_tokens` counters; `Unavailable` if either is missing. This is cumulative cache usage, not current context occupancy. |
| `hermes_daily_input_tokens` | Started today: input tokens | Sum of cumulative session input counters **for sessions whose `started_at` falls on the current local calendar day** (the field ID keeps the historical `daily` name, but the label states the actual scope). `0` only when the store is readable and no session started today; missing columns/values are `Unavailable`. |
| `hermes_daily_output_tokens` | Started today: output tokens | Sum of `sessions.output_tokens` for sessions started today. |
| `hermes_daily_cached_tokens` | Started today: cached tokens | Sum of `cache_read_tokens + cache_write_tokens` for sessions started today. |
| `hermes_context_used` | Context usage | Current context occupancy from the latest stored Hermes usage anchor (`model_config._usage_anchor`: provider `prompt_tokens` + `completion_tokens`) of the active/most recent session. This is the last persisted provider reading, not cumulative token usage and not a local estimate; it may lag until the next provider call. `Unavailable` without a valid anchor. |
| `hermes_context_limit` | Context limit | Context window size from the stored route (`model_config._context_route.context_length`) for that session; `Unavailable` when not recorded. |
| `hermes_context_percent` | Context utilization | `round(context_used / context_limit * 100)` clamped to 0–100, rendered with a reusable compact progress meter. `Unavailable` when usage or limit is missing (meter shown empty, never as `0%`). |
| `hermes_session_cost_estimated` | Session cost (estimated) | Stored estimated cost (`estimated_cost_usd`) when `cost_status` is `estimated` or `actual`; prefixed `~$` to distinguish an estimate from a reported charge. `Included` when Hermes marks the session included; otherwise `Unavailable`. |
| `hermes_session_cost_actual` | Session cost (actual) | Stored provider-reported actual cost (`actual_cost_usd`) only when `cost_status` is `actual`; `Included` for included sessions; otherwise `Unavailable` (never `$0.00` when not reported). |
| `hermes_daily_cost_estimated` | Started today: cost (estimated) | Sum of stored estimated costs for sessions started today, prefixed `~$`; `(~$x.xx (partial))` when only some of those sessions have an estimate; `Included` when all are included; `Unavailable` when no estimate exists. |
| `hermes_daily_cost_actual` | Started today: cost (actual) | Sum of stored actual reported costs for sessions started today; suffixed `(partial)` when only some carry a reported actual cost; `Included` when all are included; `Unavailable` when none is reported. |
| `hermes_compressions` | Compressions (session) | Sum of recorded `session_model_usage.api_call_count` rows for the session with `task = 'compression'`. `Unavailable` when the session has no usage-attribution rows or the schema lacks the field; `0` only when attribution rows exist and none recorded compression. |
| `hermes_usage_by_model` | Started today: by model | Token total per model for **sessions started today** from `session_model_usage` (main-loop and auxiliary calls such as compression/background review/title generation), compact format `model tokens`, top two plus `+N more`; `No sessions started today` only when none started; `Unavailable` when the breakdown is missing for existing sessions. |
| `hermes_usage_by_provider` | Started today: by provider | Token total per non-empty `billing_provider` for sessions started today from the same usage rows; compact top two plus `+N more`; `Unavailable` when provider attribution is missing. |

Configured values and live values are deliberately separate fields with distinct
labels. An idle or unavailable live probe never displays the configured default as
the active session model; the tests assert this explicitly. The model-selection
dialog and its confirmation show the selected target (model + provider), the
persistent-default scope, the currently loaded default/provider, and the live
session model, keeping selected, effective and configuration state distinct.

### Actions

| Action ID | Label | Transport | Availability |
| --- | --- | --- | --- |
| `hermes.refreshStatus` | Refresh gateway status | Control socket `identify` + `status` (activity is polled separately) | Enabled while Hermes is available (binary or gateway). It re-queries the gateway immediately, bypasses the snapshot cache and reports the live state. It is also available when the CLI exists but the gateway is offline, where it reports that the gateway is not running. |
| `hermes.checkVersion` | Check Hermes version | Fixed argv `hermes --version` | Enabled only when a usable Hermes executable exists. It runs the CLI once, refreshes the version cache and the indicator, and works while the gateway is offline. |
| `hermes.refreshModels` | Refresh model configuration | Fixed read-only `hermes config get ... --json` probes | Enabled only when a usable Hermes executable exists. It starts a background, read-only refresh of the persistent model settings, returns `Refreshing model configuration...`, and publishes a completion notice (`Model configuration refreshed.` or `Model configuration refresh incomplete.`) through the application-neutral `Snapshot.notice` field; the UI replaces the pending message when that notice changes. |
| `hermes.chooseDefaultModel` | Choose default model... | Generic choice action (`kind="choice"`) | Enabled only when the Hermes CLI exists. Opens a searchable provider/model selector populated from Hermes' local picker caches plus the current configured model, supports MenuMenu-managed favorites, confirms the selected model/provider and persistent-default scope, then applies and verifies `model.default`/`model.provider` in the background. Running sessions are not switched. |
| `hermes.chooseFavoriteModel` | Use favorite model... | Generic choice action (`kind="choice"`, `favorites_only=true`) | Same as above, but offers only models starred in MenuMenu preferences. If no favorites are saved it reports that and makes no change. |
| `hermes.refreshActivity` | Refresh agent activity | Read-only control socket `active-work` | Enabled only while the gateway is reachable. Queries `active-work` immediately, updates the cached activity fields and reports the verified agent state (for example `Agent activity refreshed — Waiting for approval.`). It never approves prompts, interrupts work or mutates gateway state. |
| `hermes.refreshUsage` | Refresh usage and context | Read-only local session store (`$HERMES_HOME/state.db`) | Enabled while Hermes is connected and a private session store exists. Starts a background read of aggregate usage/context metrics, returns `Refreshing usage and context...`, and publishes `Usage and context refreshed.` or `Usage and context unavailable.` through `Snapshot.notice`. Never invokes inference or changes Hermes configuration. |

The catalog is always visible, including when Hermes is not installed. A
disconnected or unknown binding stays in the panel and is disabled, following the
MenuMenu contract. When the Hermes binary exists but its gateway is offline the
adapter is still considered connected, so CLI-only actions remain enabled while
the gateway indicator shows `Stopped` and profile/active-agent/live-session values
show `Unavailable` (or `No active turn` when the gateway answered).

The default task-oriented taxonomy has six top-level categories: **Status**,
**Agent / Activity**, **Models**, **Usage & Context**, **Gateway** and
**Diagnostics**. **Agent / Activity** contains **Refresh agent activity** together
with the live agent, work-unit, model/activity, elapsed, pending-approval,
last-activity, completion and gateway status fields. **Usage & Context** contains
**Refresh usage and context** together with the seventeen fields: safe session
identity, session tokens, sessions-started-today tokens/cost/breakdowns,
context metrics, and compressions. **Models** contains **Refresh model
configuration**, **Choose default model...** and **Use favorite model...** together
with the five model state fields; **Status**, **Gateway** and **Diagnostics** keep
their related actions and state fields.

## Live agent monitoring

The **Agent / Activity** category presents verified Hermes runtime data from the
read-only control-socket `active-work` verb. It never uses elapsed time to infer
that an agent is idle, stuck or waiting, never distinguishes approval from
clarification when Hermes only reports one `waiting_for_user` boolean, and never
simulates completion. Gateway connection and health are shown by the existing
**Gateway status** (with semantic color tones) and **Profile** fields alongside
the activity values.

Activity is polled in a bounded daemon worker triggered by snapshots when the
cache is stale (`activity_ttl = 1.0` s): the snapshot returns immediately with
`Loading...` on first load or the previous verified values while refreshing, and
the worker's single `active-work` request uses `activity_timeout = 1.0` s. There
is no continuous watcher process or loop, no automatic approval, no session
interruption and no gateway mutation. Failures or malformed responses set the
activity fields to `Unavailable` (never `Idle`). `auto_refresh_activity=False`
disables automatic background polling in tests; **Refresh agent activity** still
performs one explicit read-only query. Only bounded whitelisted fields are used:
kind, model, current-tool presence, `elapsed_s`, `idle_s`, `waiting_for_user` and
`wedged`; session keys, routes, tool names, arguments, transcripts and PIDs are
discarded.

## Usage and context monitoring

The **Usage & Context** category reads aggregate, numeric usage metrics from
Hermes' local session store `$HERMES_HOME/state.db` in SQLite read-only mode
(`file:...?mode=ro`). The store must be a private regular file owned by the
current user (and any `-wal`/`-shm` sidecars must be private too); no session
content, titles, prompts, messages, credentials or raw `model_config` values are
read into display values. Only whitelisted numeric columns, aggregate sums and
two small JSON sub-objects (`_usage_anchor` and `_context_route`) are inspected,
and `model_config` is discarded after extracting `prompt_tokens`,
`completion_tokens` and `context_length`. Missing tables/columns, incompatible
schemas, inaccessible files and missing values become `Unavailable`, never `0`.

- **Cumulative token usage vs context occupancy.** Session and
  sessions-started-today input, output and cached tokens are cumulative counters from the `sessions` table; cached is
  `cache_read_tokens + cache_write_tokens`. Context usage is the last persisted
  provider reading from `_usage_anchor` (`prompt_tokens + completion_tokens`),
  and context limit comes from `_context_route.context_length`; utilization is
  their clamped percentage. Context fields are not cumulative counters and are
  not estimated from local bytes/messages; if an anchor or limit is absent the
  field is `Unavailable`. A new message appended after the last provider call
  can make the stored reading slightly stale until the next call updates it.
- **True calendar-day usage investigation.** The local store exposes no
  timestamped per-call usage ledger: `session_model_usage` rows hold cumulative
  token/cost counters per session+model+provider+task and only `first_seen`/
  `last_seen` span timestamps; `sessions` holds cumulative counters plus
  `started_at`/`last_activity_at`; `messages.token_count` is not populated as
  usage accounting. Therefore true calendar-day usage (usage that happened
  between local midnight and now, including work from earlier-started sessions and
  excluding later work of a session started today) cannot be calculated reliably
  from these records. MenuMenu does **not** relabel these aggregates as daily
  usage: every time-bounded aggregate label explicitly says **Started today**, meaning
  the cumulative counters of sessions whose `started_at` is on the current local
  calendar day. The historical state-field IDs keep the `hermes_daily_*` suffix
  for compatibility.
- **Scopes and session identity.** Session fields describe the most recently
  active non-archived, non-hidden stored session (selected by
  `last_activity_at`, fallback `started_at`). `hermes_usage_session` identifies it
  safely as `Most recent session · <source> · started <local time> · ref <8-hex
  SHA-256 of the session id>`; no raw session ID, title, workspace,
  prompt, message or tool content is displayed. A verified day with no started
  sessions shows `0` tokens and `~$0.00` estimated cost; missing schema/data shows
  `Unavailable`.
- **Estimated vs actual cost.** Estimated values use the `~$` prefix from
  `estimated_cost_usd`. Actual values show `actual_cost_usd` only when Hermes
  recorded `cost_status = 'actual'`; otherwise they are `Unavailable` (never
  `$0.00`). Hermes `included` sessions display `Included`. Sessions-started-today sums are marked
  `(partial)` when only some of today's sessions carry an estimated/actual cost.
- **Compressions and breakdowns.** Compressions count recorded compression
  auxiliary calls for the selected session in `session_model_usage`; usage by
  model/provider aggregates today's `session_model_usage` rows (main and
  auxiliary calls), showing the top two compact token totals plus `+N more`.
  Provider attribution is shown only when non-empty `billing_provider` values
  exist; model breakdown can be present when provider attribution is unavailable.
- **Non-blocking polling and progress UI.** A bounded daemon worker reads the
  database when the usage cache is stale (`usage_ttl = 2.0` s) or when **Refresh
  usage and context** is invoked; snapshots return immediately with `Loading...`
  or the previous verified values. There is no continuous process or watcher.
  `hermes_context_percent` declares `progress=True`, a reusable adapter-neutral
  `StateField` flag; the core renders a compact skin-colored progress meter
  immediately beside the percentage value (6 px spacing) in compact catalog rows
  and personal-panel cards, updates it from percentage text and colors both value
  and meter through the existing `tone_map` semantic tones.
  The primary desktop layout reference is 1000×800; smaller windows remain usable
  through normal scrolling.
- **Read-only guarantee.** No INSERT/UPDATE/DDL is executed; tests verify the
  database bytes are unchanged after a poll. No inference request, configuration
  change, credential read or session content exposure occurs.

Semantic status presentation is adapter-neutral: a `StateField` may declare
`tone_map` patterns mapped to `success`, `info`, `warning`, `danger` or `muted`;
the core colors compact catalog values and personal-panel bindings from the
active skin palette, including wildcard patterns such as `Waiting*`. Unknown
values keep the normal foreground color. A field may also set `progress=True` to
render the reusable compact progress meter beside its value (empty when the
value is not a percentage such as `Unavailable`).

## Model selection and favorites

### Supported interfaces verified in Hermes v1.0.4

- Persistent default: `hermes config set model.default <model>` and
  `hermes config set model.provider <provider>` are supported non-interactive CLI
  commands. `hermes config get model --json` reads the result back and masks
  credential-shaped values. The interactive `hermes model` command is TTY-only and
  in v1.0.4 accepts only `--refresh`/OAuth options, no model/provider arguments, so
  it cannot be driven by a fixed non-interactive action.
- Provider/model inventory: the canonical gateway `model.options` RPC and HTTP
  `/api/model/options` require a ticketed WebSocket/API-key session, and there is
  no non-interactive CLI list command in v1.0.4. The adapter therefore reads two
  local, read-only Hermes picker caches defensively:
  `$HERMES_HOME/cache/model_catalog.json` (curated provider/model IDs) and
  `$HERMES_HOME/provider_models_cache.json` (cached provider model lists), plus
  the currently configured model/provider. Only provider slugs and model IDs are
  retained; malformed, oversized, non-regular or non-owned files are ignored.
  No network requests or credential reads are performed, and `--refresh` is never
  invoked. If the caches are absent, the current configured model remains a
  choice; favorites saved in MenuMenu remain available independently.
- Session-scoped switching: Hermes exposes `config.set model` / session mutation
  RPCs and `/model` over the ticketed gateway WebSocket, and slash commands inside
  a TUI session. A reliable target requires a session ticket, session identity and
  risk handling around active work. MenuMenu does not implement this interface
  yet; the two model actions change only the persistent default for new sessions.
  No simulated success or silent session switch is performed.

### Selection, confirmation and verification

`hermes.chooseDefaultModel` returns `Choice` objects whose ID encodes a
validated provider/model pair, whose label is the model ID, whose group is the
provider, and whose detail states the scope and current effective/config state.
MenuMenu renders a generic searchable selection dialog (search matches model,
provider/group and choice ID), keeps favorites first, and stores favorites in
MenuMenu preferences only as `favorite_choices` keyed by adapter ID (at most 100
entries, each bounded and sanitized). Toggling a favorite never changes Hermes
configuration. Personal panels and future adapters can reuse the same generic
choice capability (`Action.kind = "choice"`, optional `favorites_only`,
`Adapter.choices(action_id)` and `Adapter.invoke_choice(action_id, choice_id)`).

After selection, a generic confirmation dialog shows the action, selected model,
provider/group and adapter-supplied detail including the persistent-default scope.
Only after confirmation does the adapter start the background change. It validates
the choice token syntax, reads the current model block with
`hermes config get model --json`, refuses provider changes when endpoint-bound
credentials (`api_key`, `key_env`, `api_key_env`) are present, sets
`model.provider` first when needed, checks that Hermes cleared an old provider
route (`base_url`/`api_mode`) and rolls back if a previous endpoint would remain,
then sets `model.default`. It verifies the resulting configuration by reading it
back before publishing `Default model set to ... and verified. Running sessions
were not changed.`; failures publish a bounded failure notice and best-effort
rollback. Every `config set` runs without a shell on a daemon background thread
with bounded time and output; the GUI thread is never blocked. No inference
request is started by selection or verification. After a failure the rollback is
verified by reading the model block back: the notice reports either
`previous configuration restored and verified.` or explicitly
`recovery could not be verified; check Hermes configuration manually.`

## Local interface used

### Read-only control socket

- Path: `$HERMES_HOME/gateway.sock` (default `~/.hermes/gateway.sock`), or a private
  `$HERMES_HOME/gateway.sock.path` pointer naming an absolute socket in a private
  directory (the Hermes short-path fallback).
- The home directory, socket and pointer must be owned by the current user, have no
  group or other permission bits, and the socket must be a real Unix socket
  (`lstat`, not a symlink or regular file). Untrusted or ambiguous paths are ignored.
- Requests are one JSON line: `{"protocol":1,"id":1,"verb":"identify"}`, then the
  same for `"status"` during a snapshot and `"active-work"` in the bounded
  background activity worker (or explicitly from **Refresh agent activity**); one
  response line is read with a bounded deadline (`SOCKET_TIMEOUT = 0.3` s for
  identify/status, `ACTIVITY_SOCKET_TIMEOUT = 1.0` s for active-work) and a 64 KiB
  response cap.
- Responses must be JSON objects with integer `protocol == 1`, boolean `ok == true`,
  matching `id == 1` and an object `result`. `identify` and `status` results must
  carry result `protocol == 1`; the `active-work` result in the installed Hermes
  v1.0.4 does not carry that field, so it is accepted when absent but rejected
  when present and not `1`.
- `identify` must report `kind == "hermes-gateway"` and, when present,
  `runtime_protocol == 1`. Version, profile, state and active-agent fields are
  validated by type and length; unknown or malformed fields become `Unavailable`
  rather than being shown.
- For `active-work`, only bounded whitelisted fields from each work unit are
  used: `kind`, a short `model` string, current-tool presence, `elapsed_s`,
  `idle_s`, `waiting_for_user` and `wedged`. Session keys, routes, PIDs, tool
  names, tool arguments and any other fields are discarded and never stored or
  displayed. The work-unit list is bounded at 512 entries.
- Only `identify`, `status` and `active-work` are ever sent. No private verb,
  `session-ticket`, approval or interrupt verb, WebSocket RPC, gateway mutation,
  auto-start or reconnect loop is used.

### Read-only local session store (usage and context)

- Path: `$HERMES_HOME/state.db`; the home directory and database must be private
  regular paths owned by the current user (`0700`/no group/other bits), and any
  existing `state.db-wal`/`state.db-shm` sidecars must also be private.
- Opened with SQLite URI `file:<quoted path>?mode=ro`, `uri=True`, a short busy
  timeout and `PRAGMA busy_timeout = 500`; only `SELECT`/`PRAGMA table_info`/
  `sqlite_master` reads are executed. The database is never created, migrated or
  modified; tests assert the file bytes are unchanged after polling.
- Only aggregate numeric columns and schema checks are used from `sessions`,
  `session_model_usage` and `sqlite_master`: token counters, cost columns, status
  labels, timestamps and IDs used for joins/session selection. `id` is used only
  to select the latest session and join usage rows; it is never displayed.
  Message rows, message content, session titles, prompts, tool calls and
  credentials are never queried. `model_config` JSON is parsed only for the
  numeric `_usage_anchor.prompt_tokens`, `_usage_anchor.completion_tokens` and
  `_context_route.context_length` values; all other keys are discarded.
- A missing/incompatible schema, invalid JSON, unreadable file or absent column
  yields `Unavailable` for affected fields rather than zero or an exception.
- Reading runs in a bounded daemon worker with `USAGE_CACHE_SECONDS = 2.0` s;
  snapshots never block on SQLite I/O. The dedicated action `hermes.refreshUsage`
  triggers one explicit background reread and publishes a completion notice.

### Fixed CLI allowlist

CLI actions are declared in `commands.json`. `hermes.checkVersion` carries the
fixed argv `["--version"]`. Model configuration uses four fixed, read-only probes
defined in `menumenu_hermes/adapter.py`:

```
hermes config get model --json
hermes config get agent.reasoning_effort --json
hermes config get fallback_providers --json
hermes config get fallback_model --json
```

The two confirmed selection actions additionally run fixed-shape `hermes config
set model.default <value>`, `hermes config set model.provider <value>` and, only
for rollback of an unchanged pre-existing value, `model.base_url`/`model.api_mode`.
Values come from validated provider/model tokens or previously read non-secret
route values, never arbitrary text or panel bindings. No shell is used
(`subprocess.Popen(..., shell=False)`); every command has bounded time and output.
If an explicit `hermes_home` is supplied, child processes receive matching
`HERMES_HOME` so isolated profiles and tests never touch the real profile. The
version probe keeps `COMMAND_TIMEOUT = 2.0` s; model probes and config writes use
`MODEL_COMMAND_TIMEOUT = 6.0` s each with the shared `MAX_COMMAND_OUTPUT = 64 KiB`
cap (process killed on overflow). ANSI escapes and control characters are stripped.

Model probe output is parsed as JSON and only whitelisted fields are retained:
`model.default`/`model.model`, `model.provider`, the reasoning value, and each
fallback entry's `provider` and `model`. `base_url`, API keys and all other fields
are discarded from display; `base_url`/`api_mode` are inspected only in memory to
guard provider changes and rollback. A non-zero exit is treated as
`Config key not set` only when that exact message is on stderr; other failures
become `Unavailable`. Nothing from probe output is exposed as raw text.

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
- A pending model default change runs on its own daemon worker, publishes an
  `Applying default model ... and verifying...` notice, rejects concurrent
  model changes, prevents an older background refresh from overwriting its result,
  and publishes a final verified success or failure notice. Notices are surfaced
  generically by the UI only while the previous notice is still shown.
- Measured on the installed Hermes v1.0.4 (2026-12-21): each `config get --json`
  probe starts a fresh CLI process (roughly 2–2.5 s cold, about 2.6 s when four
  probes run in parallel); the full background load from an initial snapshot took
  about 3.3 s while the socket/version snapshot returned immediately.

## Evaluated but excluded: Prompt budget and Doctor

Both were measured against the locally installed Hermes v1.0.4 on 2026-12-21
before being excluded:

| Command | Wall time | Output | Decision |
| --- | --- | --- | --- |
| `hermes --version` | ≈0.69 s | 209 bytes, one version banner | Included as the CLI action and fallback version source. |
| `hermes prompt-size --json` | ≈6.83 s | 15,836 bytes JSON | Excluded: far longer than the synchronous Tk invocation budget; the window would freeze for several seconds. Revisit only with a non-blocking invocation design. |
| `hermes doctor` | ≈14.96 s (exit 1 in this environment) | 5,968 bytes formatted report | Excluded: long runtime, long multi-line output that does not fit the status-bar `Result.message` contract, and human-formatted output that cannot be safely summarized without parsing. |

Model configuration probes were also excluded from the synchronous path because
each CLI startup is roughly 2–2.5 s; they run in the background loader described
above instead.

## Try it

With Hermes installed and optionally its gateway running:

```bash
python3 -m menumenu
```

On Home, select **Hermes Agent**. The **Status overview** tree page shows all thirty-three
fields and remains compact and scrollable as the field count grows; the default
task-oriented taxonomy places **Check Hermes version**, **Refresh gateway
status**, **Refresh agent activity**, **Refresh model configuration**, **Choose
default model...**, **Use favorite model...** and **Refresh usage and context**
under **Status**, **Gateway**, **Agent / Activity**, **Models**, **Usage &
Context** and **Diagnostics**. Each action declares its relevant state fields
through the adapter-neutral `Action.related_state_fields` metadata, so category
and action pages show the matching compact label/value rows together with their
actions: **Agent / Activity** shows the live agent, work-unit, current
model/activity, elapsed, pending-approval, last-activity, completion and gateway
fields; **Usage & Context** shows the safe session identity and the sixteen
session/token/context/cost/compression/started-today fields with a compact
progress meter immediately beside the context utilization percentage; **Models** shows all five model values with the model actions; and
**Gateway** shows the four gateway fields with **Refresh gateway status**. Multiple
placements of the same action repeat its state fields on each page. Status values
with `tone_map` metadata are colored semantically (success/info/warning/danger/
muted) from the active skin, and fields with `progress=True` render a compact
meter beside their value. The primary layout reference is 1000×800; smaller
windows keep their scrollable catalog canvas. The catalog's **Edit command
catalog...**, live **Search commands** field, personal panels and skins work as
for any registered adapter. Personal panels retain their card styling and can
bind controls to all thirty-three indicator IDs and all seven action IDs,
including the reusable progress meter immediately beside progress values.

Without Hermes installed the catalog remains visible and every action is disabled.

## Scope and limitations

- Read-only status/config inspection; the only writes are the explicitly
  confirmed persistent-default model changes (`model.default`, and `model.provider`
  when safe), followed by verification. No prompt submission, session transcript
  access, session tickets, WebSocket RPC, gateway start/stop/restart, running-session
  model switching, automatic approvals, session interruption, fallback mutation,
  reasoning writes or arbitrary command execution. No paid model requests are
  started.
- Live agent state, pending prompts, elapsed time, last activity and completion
  status come only from the read-only `active-work` verb. Hermes does not expose a
  durable last-completed outcome or separate approval/clarify kinds through this
  interface; MenuMenu reports the current verified work state and names the
  pending value `approval/input` instead of guessing. A slow, failed or malformed
  `active-work` query yields `Unavailable`, never an inferred idle or error state.
- Usage and context values come from Hermes' local SQLite session store in
  read-only mode. The exact schema is Hermes-internal; MenuMenu verifies required
  columns/tables and degrades affected values to `Unavailable` rather than
  guessing. Context usage is the last persisted provider reading, not a live
  in-flight estimate; compression count reflects recorded compression auxiliary
  calls; model/provider breakdowns cover today's stored usage rows. No guaranteed
  cross-version schema contract is claimed beyond the guarded queries.
- No session content, `.env`, `config.yaml` raw text or credential values are read
  or displayed; only whitelisted configuration fields are parsed from
  `hermes config get --json` (which masks secrets on the Hermes side as well).
  Provider changes are refused when inline/endpoint-bound credentials are present.
- Session model switching is intentionally not implemented in HERMES-004; see the
  verified interface notes above. The live provider/reasoning may differ from
  configured values and are not inferred.
- One local profile is inspected at a time: `HERMES_HOME` (default `~/.hermes`).
  Named profiles can be targeted by launching MenuMenu with a different
  `HERMES_HOME`; explicit `hermes_home` constructor values are forwarded to CLI
  subprocesses.
- Gateway and version probes run synchronously inside `snapshot()`/`invoke()` as
  required by the current MenuMenu adapter contract; model configuration loading
  and model default changes use bounded background workers inside the adapter.
- The control-socket protocol is implemented defensively for protocol version 1.
  A future Hermes protocol change is rejected (gateway shows `Stopped`) rather than
  guessed at, while CLI version and model actions continue to work.
- Available model inventory comes from local Hermes picker caches plus current
  configuration and MenuMenu favorites, not a live network catalog refresh.
- This module is an experimental prototype integration, consistent with MenuMenu
  0.2.0; no production plugin discovery or transport layer is introduced.

## Tests

`tests/test_hermes.py` uses a temporary `HERMES_HOME`, fake Unix-socket gateway,
fake `hermes` executable and read-only fixture caches. It covers catalog/taxonomy
availability, runtime binding, offline CLI-only actions, fixed argv (including no
shell), version parsing, caching, timeout and output caps, socket
permission/ownership checks, pointer fallback, malformed protocol responses,
status states, hanging sockets, background model configuration loading,
credential-free parsing, refresh actions, reasoning forms, fallback
merge/truncation, non-blocking background activity polling, verified agent states
(idle/working/waiting/error/unavailable), work-unit summaries, elapsed/last-activity
formatting, pending approval/input counts, gateway health error override, no
state inference from elapsed time, private-field suppression, refresh-activity
action behavior, semantic tone metadata across catalog and personal panels and
skin changes, read-only session-store usage/context parsing with scope/estimate/
actual/partial distinctions, missing-value `Unavailable` guarantees, schema
mismatch and permission guards, unchanged database bytes, non-blocking background
usage polling and completion notice, compact reusable progress meters immediately beside percentage values, explicit sessions-started-today labels, safe session identification and no-raw-ID checks, 1000×800 fit and smaller-window scrolling, searchable choice inventory, same-provider and
provider changes, stale-route detection and verified/uncertain rollback, refusal
with endpoint-bound credentials, invalid choices, MenuMenu favorites, generic
choice dialog/confirmation behavior, personal-panel choice invocation, and a
graphical catalog/personal-panel smoke test. Model
changes were also exercised manually against a disposable `HERMES_HOME` profile
with the real Hermes CLI; no paid inference request was made.
