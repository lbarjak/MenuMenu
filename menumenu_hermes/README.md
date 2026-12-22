# MenuMenu for Hermes Agent — local integration

This sibling module integrates the installed
[Hermes Agent](https://hermes-agent.nousresearch.com/docs) CLI/gateway with
MenuMenu. Status, activity, usage/context, session, profile and scheduled-job
inspection are read-only; the two model selection actions perform an explicit,
confirmed, verified change to the **persistent default** in Hermes configuration,
and three explicitly confirmed scheduled-job actions enable, disable or trigger
run-now for an existing selected job through fixed Hermes CLI subcommands.
**Inspect session...**/**Inspect profile...** remain inspection-only and change
only adapter-local view state. **New session...** opens a reusable form with
saved MenuMenu-local project definitions and launches Hermes chat in a new
terminal window; **Resume session...** opens a historical inactive/completed
session in a new terminal after fresh active-lease and duplicate-launch checks.
Both terminal actions use validated executable paths and argument arrays without
a shell, run asynchronously, preserve existing Hermes processes, never change
persistent Hermes configuration or the default profile, and explicitly report
terminal launch separately from unverified session startup. **Skills**,
**Tools** and **MCP Servers** are separate read-only/searchable catalog sections
with optional confirmed enable/disable controls where Hermes provides a reliable
fixed interface; local profile skills are scanned without executing them, tool and
MCP lists use non-probing fixed CLI commands, no server is started merely to
populate a list, and credentials, URLs, arguments and environment values are never
displayed. It uses the existing MenuMenu adapter contract, task-oriented command
catalog, reusable form/directory capability, live search, personal panels and
visual skins.
No Hermes installation is required for the core or the simulator.

MenuMenu 0.3.0 is a published release of the experimental desktop prototype, not a
production-ready product. See the
[installation, upgrade and troubleshooting guide](../docs/INSTALL.md) for Linux prerequisites,
optional Hermes setup, upgrading from 0.2.0 and legacy development-preference preservation.

![Hermes Operations dashboard with live demo indicators](../assets/screenshots/menumenu-hermes-dashboard-1000x800.png)

The Hermes Operations panel shows live scheduler, job-error, agent-activity, profile and
context indicators. The same populated panel is shown in both skins in the
[main README](../README.md) screenshots.

![New Hermes session dialog with saved demo project](../assets/screenshots/menumenu-new-session-dialog.png)

The reusable **New session…** form stores project definitions only in MenuMenu preferences and
launches Hermes through validated terminal paths and argument arrays without a shell. These are
genuine application captures using isolated, non-sensitive demonstration data.

## What the adapter exposes

Adapter ID: `hermes`. Application label: **Hermes Agent**.

### Indicators (state fields)

| State field ID | Label | Source and meaning |
| --- | --- | --- |
| `hermes_version` | Hermes version | Gateway `identify.code_version` / `status.code_version`; otherwise the cached allowlisted `hermes --version` probe. |
| `hermes_terminal_status` | Terminal integration | Validated terminal executable discovery (XFCE Terminal primary, then GNOME Terminal, Konsole and XTerm): `<name> ready` or `No supported terminal found`; the launch actions stay disabled without an executable terminal and Hermes CLI. |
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
| `hermes_jobs_scheduler` | Scheduler status | Verified from `$HERMES_HOME/cron/ticker_heartbeat` (`<epoch> <pid>`) and `ticker_last_success`: `Running` when the heartbeat is at most 200 s old, its PID is alive and the last successful tick is fresh; `Stale` when the writer is alive but ticks are stale; `Stopped` when stale/dead; `Unavailable` when heartbeat markers are missing, malformed or untrusted. |
| `hermes_jobs_overview` | Scheduled jobs overview | `N job(s) · X enabled · Y disabled` plus `Z completed`/`Z error` when present; `No scheduled jobs` for a readable empty store. `Unavailable` when jobs.json is unreadable, invalid, untrusted or schema-incompatible. |
| `hermes_jobs_list` | Scheduled jobs | Compact top-3 list from jobs.json: `<name> [Enabled/Disabled/Completed/Error] · <schedule> · next <local time or Not scheduled>` joined with `; `, followed by `+N more` when needed; capped at 120 characters. Only safe job metadata is used. |
| `hermes_jobs_next` | Next execution | Earliest stored `next_run_at` among enabled jobs as `<name> · <local YYYY-MM-DD HH:MM>`; `None scheduled` when no job is enabled; `Unavailable` when an enabled job lacks a valid next time. |
| `hermes_jobs_last` | Last execution | Most recent job `last_run_at` across jobs as `<name> · <local time> · <result>`. Results map `ok`, `finished; delivery pending`, `delivery failed: <safe detail>`, `error: <safe detail>`, `cancelled`; `No executions recorded` when none. |
| `hermes_jobs_errors` | Errors | Current job last-error/delivery-error messages plus open durable failure incidents (`cron_incidents` state `detected`/`alerted`) and recent failed/unknown execution errors, e.g. `1 job error · 1 open incident: <job>: <safe error>`. Secret-shaped fragments are redacted; `No errors` when clean; `Unavailable` when the jobs store or execution ledger is unreadable. |
| `hermes_jobs_history` | Execution history | Newest durable attempts from `$HERMES_HOME/cron/executions.db` (`executions` table) as compact `name status[/delivery] @HH:MM` entries (top entries plus `+N more`, capped 120 characters). Statuses include `completed`, `failed`, `running`/`claimed`, `cancelled`, `missed`, `unknown`; `No executions recorded` when the ledger is absent/empty; `Unavailable` on untrusted or incompatible schema. |

| `hermes_sessions_overview` | Sessions overview | `N session(s)` plus inspected state counts (`X active · Y inactive · Z completed`), or `Z completed · active status Unavailable` when the active-session registry is unreadable; `(K newest inspected)` is shown when older rows exceed the recent-session limit (200); `No sessions recorded` for a readable empty store; `Unavailable` without a trusted session store. State counts use only persisted completion markers and live active-session leases, never elapsed time. |
| `hermes_sessions_list` | Recent sessions (newest first) | Compact newest-first preview of up to two sessions as `ref <12-hex hash> · <source> · <state> · <model>` followed by `+N more older` when more rows exist; never raw IDs, titles, prompts, workspaces or conversation content. |
| `hermes_sessions_active` | Currently active session(s) | Live active chat leases from the read-only active-session registry whose owner PID (and process start time when reported) is alive: `ref <hash> (<source>)` for up to two entries plus `+N more`; `No active sessions` when the registry is readable and empty; `Unavailable` when the registry is untrusted or malformed. |
| `hermes_sessions_selected` | Selected session (inspection only) | `None selected`, or `ref <12-hex hash> · <source> · started <local YYYY-MM-DD HH:MM>`; `Selected session unavailable` if a previously selected session is no longer visible. Selection never resumes or switches a session. |
| `hermes_sessions_selected_state` | Selected session state | `Active — currently active` (live lease exists), `Inactive — not currently active` (open persisted row with no live lease), `Completed — ended` (persisted `ended_at`/`end_reason`), `Unknown — active status unavailable` (registry unreadable), `None selected`, or `Unavailable`. Never inferred from elapsed time. |
| `hermes_sessions_selected_activity` | Selected last activity | `Last activity <local YYYY-MM-DD HH:MM>` from `sessions.last_activity_at`; `Unavailable` when absent; `None selected` with no selection. |
| `hermes_sessions_selected_model` | Selected model / provider | `<model> · <billing_provider>` from the selected session row, or `Not set`/`Unavailable` components; `None selected` with no selection. |
| `hermes_sessions_selected_input_tokens` | Selected: input tokens | Cumulative stored `sessions.input_tokens` of the selected session formatted with thousands separators; `Unavailable` when null; `None selected` with no selection. |
| `hermes_sessions_selected_output_tokens` | Selected: output tokens | Cumulative stored `sessions.output_tokens` of the selected session. |
| `hermes_sessions_selected_cached_tokens` | Selected: cached tokens | Sum of stored `cache_read_tokens + cache_write_tokens` for the selected session; `Unavailable` if either is null. |
| `hermes_sessions_selected_cost_estimated` | Selected: cost (estimated) | Selected session estimated cost with the same status rules as the Usage & Context dashboard (`~$` estimate, `Included`, otherwise `Unavailable`). |
| `hermes_sessions_selected_cost_actual` | Selected: cost (actual) | Selected session actual cost only when `cost_status == actual`; never `$0.00` for unreported actual cost. |
| `hermes_sessions_selected_context_used` | Selected: context used | Last persisted provider anchor (`prompt_tokens + completion_tokens` from `model_config`) for the selected session; `Unavailable` when missing. |
| `hermes_sessions_selected_context_limit` | Selected: context limit | Persisted `_context_route.context_length` for the selected session; `Unavailable` when missing. |
| `hermes_sessions_selected_context_percent` | Selected: context utilization | Clamped 0–100% context utilization for the selected session with the reusable compact progress meter; `Unavailable` when usage/limit are missing (never `0%`). |
| `hermes_sessions_selected_compressions` | Selected: compressions | Sum of `session_model_usage.api_call_count` rows with `task = 'compression'` for the selected session; `0` only when attribution rows exist with no compression; `Unavailable` when no attribution rows exist. |
| `hermes_sessions_selected_profile` | Selected session profile | Owning profile name from the session row's validated `profile_name` metadata, or the profile owning this `HERMES_HOME` store (named profile directory or `default`); never inferred from the current environment default. |
| `hermes_sessions_selected_project` | Selected session project | Project name resolved from reliable Hermes metadata only: `sessions.project_id` mapped through the guarded per-profile `projects.db`, or exact/ancestor `sessions.cwd` folder membership when no explicit id exists. Shows `No project` when metadata is readable and matches nothing, `Unavailable` for an unresolved explicit id or untrusted store; never invents or displays paths/ids. |
| `hermes_profiles_overview` | Profiles overview | `N profile(s) · current: <name>` plus `(K more not inspected)` when the profile row cap is exceeded; `Unavailable` when the Hermes root/profile layout is untrusted or unreadable. |
| `hermes_profiles_current` | Current profile | Current profile inferred from the active `HERMES_HOME` layout (`default`, a named profile under `profiles/<name>`, or the sticky `active_profile` file when the home is the default root); never changes that environment. |
| `hermes_profiles_current_model` | Current profile model / provider | `<model> · <provider>` parsed safely from the current profile's `config.yaml` `model` block; `Not set` when absent, `Unavailable` for unreadable/unsupported values. |
| `hermes_profiles_list` | Available profiles | Compact list of up to three profiles as `<name> [ (current)] · <model> · <provider>` plus `+N more`; includes the default profile and live named profile directories, excludes ghost/tombstoned directories and never reads `.env`, `auth.json` or other credential stores. |
| `hermes_profiles_selected` | Selected profile (inspection only) | `None selected`, or `<name> · model <model> · provider <provider>` for the profile chosen in MenuMenu; `Selected profile is no longer available` if it disappeared. Selection never runs `hermes profile use` or changes the environment. |
| `hermes_profiles_selected_status` | Selected profile status | `Same as current profile` or `Different from current profile — environment unchanged`; `None selected`/`Unavailable` otherwise. |
| `hermes_skills_overview` | Skills overview | `N installed · X enabled · Y disabled [· Z unknown (status unavailable)] · Profile <name>`; `No installed skills` for an empty readable store; `Unavailable` for untrusted layout. |
| `hermes_skills_list` | Installed skills | Compact top-3 `name · category · status` preview plus `+N more`; full searchable/filterable list is in **Inspect skill...**. |
| `hermes_skills_scope` | Skills target and scope | `Profile <name> · skills.disabled (all platforms) · future sessions`; changes touch only the global `skills.disabled` list for the owning profile. |
| `hermes_skills_selected` | Selected skill (inspection only) | `None selected`, `name · category · status[(essential; cannot be disabled)]`, `Selected skill is no longer available`, or `Unavailable`. |
| `hermes_skills_selected_status` | Selected skill status | `Enabled`, `Disabled`, `Unknown`, `None selected` or `Unavailable`; essential skills remain enabled. |
| `hermes_skills_selected_category` | Selected skill category | Frontmatter `metadata.hermes.category` (or first folder for nested skills), else `Uncategorized`. |
| `hermes_skills_selected_source` | Selected skill source | `builtin` (bundled manifest), `hub:<safe source>` (hub lock provenance) or `local`; never a raw URL or path. |
| `hermes_skills_selected_description` | Selected skill description | Bounded frontmatter/body description, `No description`, or `None selected`/`Unavailable`. |
| `hermes_tools_overview` | Tools overview | `N toolsets (B built-in[, P plugin]) · X enabled · Y disabled · Profile <name>`; `No toolsets reported` for empty output; `Unavailable` on failure. |
| `hermes_tools_list` | Available toolsets | Compact top-3 `name · status` preview plus `+N more`; full searchable/filterable list is in **Inspect toolset...**. |
| `hermes_tools_scope` | Tools target and scope | `Profile <name> · CLI platform · platform_toolsets (config.yaml) · future sessions`. |
| `hermes_tools_selected` | Selected toolset (inspection only) | `None selected`, `name · status`, or `Unavailable`. |
| `hermes_tools_selected_status` | Selected toolset status | `Enabled`, `Disabled`, `None selected` or `Unavailable`. |
| `hermes_tools_selected_kind` | Selected toolset kind | `Built-in`, `Plugin`, `None selected` or `Unavailable`. |
| `hermes_tools_selected_description` | Selected toolset description | Concise description from Hermes `tools list`, `None selected` or `Unavailable`. |
| `hermes_tools_selected_dependencies` | Selected toolset dependencies | `Not evaluated (managed by Hermes; may require credentials or optional components)`, `None selected` or `Unavailable`; MenuMenu never probes dependencies or runs tools. |
| `hermes_mcp_overview` | MCP servers overview | `N configured · X enabled · Y disabled · runtime not probed · Profile <name>`; `No MCP servers configured` for empty config; `Unavailable` on failure. |
| `hermes_mcp_list` | Configured MCP servers | Compact top-3 `name · transport · status` preview plus `+N more`; full searchable/filterable list is in **Inspect MCP server...**. |
| `hermes_mcp_scope` | MCP target and scope | `Profile <name> · config.yaml mcp_servers · future sessions; no server is started`. |
| `hermes_mcp_selected` | Selected MCP server (inspection only) | `None selected`, `name · transport · Enabled/Disabled`, or `Unavailable`. |
| `hermes_mcp_selected_transport` | Selected MCP transport | `HTTP`, `stdio`, `Unknown`, `None selected` or `Unavailable`; target URL/command/arguments are never displayed. |
| `hermes_mcp_selected_status` | Selected MCP configured state | `Enabled`, `Disabled`, `None selected` or `Unavailable`; configured state, not proof of a live connection. |
| `hermes_mcp_selected_connection` | Selected MCP connection | `Not probed` (enabled), `Disabled (not running)` (disabled), `None selected` or `Unavailable`; MenuMenu never connects to populate the list. |
| `hermes_mcp_selected_runtime` | Selected MCP runtime status | `Unknown (not probed)` (enabled), `Not running (disabled)` (disabled), `None selected` or `Unavailable`; runtime state is unknown because Hermes exposes no safe non-WebSocket read-only runtime status here. |
| `hermes_mcp_selected_tools` | Selected MCP tools filter | Config-only summary: `All tools (no filter; live list not probed)`, `Included: <safe names>`, `Excluded: <safe names>`, `Unavailable`, or `None selected`; never probes/starts a server. |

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
| `hermes.refreshJobs` | Refresh scheduled jobs | Read-only local cron store (`jobs.json`, `executions.db`, ticker heartbeat files) | Enabled while Hermes is connected and `HERMES_HOME` is private. Starts a background read of job overview, scheduler status, history and errors, returns `Refreshing scheduled jobs...`, and publishes `Scheduled jobs refreshed.` or `Scheduled jobs unavailable.` through `Snapshot.notice`. Never writes the store, starts jobs or invokes inference. |
| `hermes.enableScheduledJob` | Enable scheduled job... | Generic choice action fed from loaded jobs; fixed `hermes cron resume <job_id>` | Enabled only when the CLI exists and a disabled job is available. Selecting a job shows its safe ID/status/schedule/next/last details, asks for confirmation, runs the allowlisted CLI command on a bounded background worker, verifies the stored job becomes enabled, then publishes a verified or uncertain-result notice. Never edits schedule, prompt, script or delivery targets. |
| `hermes.disableScheduledJob` | Disable scheduled job... | Generic choice action; fixed `hermes cron pause <job_id>` | Enabled only when the CLI exists and an enabled job is available. Confirms, runs `hermes cron pause <job_id>` in the background, verifies the stored job becomes disabled and publishes a verified or uncertain-result notice. The job is paused, not removed or edited. |
| `hermes.runScheduledJobNow` | Run scheduled job now... | Generic choice action; fixed `hermes cron run <job_id>` | Enabled only when the CLI exists and an enabled job is available (disabled jobs must be enabled first, because Hermes `cron run` would not actually run a paused job). Each choice warns that run-now may start the job immediately, including scripts or paid model inference; after confirmation it runs `hermes cron run <job_id>` in a bounded background worker (120 s default) and verifies a recent manual-run stamp, last-run update or execution row. If the CLI exits non-zero but the store proves a run/trigger, the notice says so and points to last execution/errors; if verification fails or times out, the notice explicitly says the result could not be verified. |

| `hermes.refreshSessions` | Refresh sessions | Read-only local Hermes session store and active-session lease registry | Enabled while Hermes is connected and a trusted private `state.db` exists. Starts a bounded background read of recent-session metadata, active/inactive/completed classification and selected-session metrics, returns `Refreshing sessions...`, and publishes `Sessions refreshed.` or `Session data unavailable.` through `Snapshot.notice`. Never reads conversation content/titles/credentials, resumes sessions or starts inference. |
| `hermes.selectSession` | Inspect session... | Generic searchable/filterable choice action over loaded recent sessions | Enabled while a trusted session store exists; opens the searchable list (filter by source/state group), confirms the selected reference and updates inspection fields only. An unchanged active session is kept distinct; MenuMenu never resumes or switches it. |
| `hermes.newSession` | New session... | Generic form action (`kind="form"`); validated terminal + Hermes CLI argv | Enabled while Hermes CLI, a supported terminal and private `HERMES_HOME` exist. Opens a compact reusable form with project name, working directory (directory browser), existing profile selection, optional per-session model override and optional session name; saved project definitions live only in MenuMenu preferences (`saved_forms`). **Start** launches asynchronously in a new terminal window (XFCE Terminal primary) with explicit `hermes -p <profile> chat`, optional `-m <model> --provider <provider>` and optional `-c <name> --create-if-missing`; existing same-title sessions are refused in the background before launch. No shell, no persistent configuration/profile default change, existing processes preserved; notice distinguishes terminal launch from unverified session startup. |
| `hermes.resumeSession` | Resume session... | Generic searchable choice action over historical sessions; validated terminal + Hermes CLI argv | Enabled while CLI, supported terminal and at least one resumable historical session exist. Excludes currently active and unknown-state sessions; fresh active-lease read, pending/process tracking and `--force-with-lease`-style refusal prevent duplicate attachment. Confirms, then launches `hermes -p <profile> chat --resume <session_id>` asynchronously in a new terminal (no model/provider overrides on resume because Hermes freezes the session route; no persistent config/default-profile change). Launch only; session startup is not verified. |
| `hermes.refreshProfiles` | Refresh profiles | Read-only local profile directories/config model block | Enabled while `HERMES_HOME` is private. Starts a bounded background read of profile names, current profile and configured model/provider, returns `Refreshing profiles...`, and publishes `Profiles refreshed.` or `Profile data unavailable.`. Never switches profiles, touches `.env`/`auth.json`, restarts services or runs `hermes profile use`. |
| `hermes.selectProfile` | Inspect profile... | Generic searchable/filterable choice action over loaded profiles | Enabled while `HERMES_HOME` is private; opens the searchable list (filter Current/Available), confirms the selected profile and updates inspection fields only. The running Hermes environment and `active_profile` are never changed. |
| `hermes.refreshSkills` | Refresh skills | Read-only guarded local profile `skills/` scan | Enabled while `HERMES_HOME` is private. Starts a bounded background scan of installed `SKILL.md` metadata, bundled manifest and hub lock; publishes `Skills refreshed.` or `Skills unavailable.`. Never loads/executes skill code, installs/removes skills or changes config. |
| `hermes.selectSkill` | Inspect skill... | Generic choice action over loaded skills | Searchable/filterable by name, description and `<category> · <status>` group; updates inspection fields only with no confirmation and no Hermes state change. |
| `hermes.enableSkill` | Enable skill... | Generic choice action; fixed `hermes -p <profile> config set skills.disabled <json>` | Enabled when CLI exists and a disabled non-essential skill exists. Confirms profile and global `skills.disabled` scope, revalidates the fresh local list, removes only that skill from the disabled set, reads config back and verifies the result in the background. Essential skills stay enabled; skill files and running sessions are not changed. |
| `hermes.disableSkill` | Disable skill... | Generic choice action; fixed `hermes -p <profile> config set skills.disabled <json>` | Enabled when CLI exists and an enabled non-essential skill exists. Confirms profile/scope, revalidates, adds only that skill to `skills.disabled`, reads config back and verifies. Never removes skill files or changes running sessions; essential skills cannot be disabled. |
| `hermes.refreshTools` | Refresh tools | Fixed read-only `hermes -p <profile> tools list --platform cli` | Enabled when CLI and private profile exist. Background read of toolsets, status, kind and description; publishes `Tools refreshed.` or `Tools unavailable.`. Never runs tools or changes configuration. |
| `hermes.selectTool` | Inspect toolset... | Generic choice action over loaded toolsets | Searchable/filterable by name, description and `<kind> · <status>` group; updates inspection fields only with no confirmation. |
| `hermes.enableTool` | Enable toolset... | Generic choice action; fixed `hermes -p <profile> tools enable <name> --platform cli` | Enabled when CLI exists and a disabled toolset is listed. Confirms profile/CLI-platform scope, revalidates fresh list, runs the fixed command, re-reads list and verifies the toolset is enabled. Never installs dependencies or changes running sessions. |
| `hermes.disableTool` | Disable toolset... | Generic choice action; fixed `hermes -p <profile> tools disable <name> --platform cli` | Enabled when CLI exists and an enabled toolset is listed. Confirms scope, revalidates, runs fixed command, re-reads list and verifies disabled state. Never uninstalls dependencies or changes running sessions. |
| `hermes.refreshMcpServers` | Refresh MCP servers | Fixed non-probing `hermes -p <profile> mcp list --json` plus `mcp get <name> --json` (tools filter only) | Enabled when CLI and private profile exist. Background read of names, transport, enabled flag and configured tools filter; publishes `MCP servers refreshed.` or `MCP servers unavailable.`. Never starts/probes servers, never passes `--probe`, never displays URLs/commands/arguments/environment values/credentials. |
| `hermes.selectMcpServer` | Inspect MCP server... | Generic choice action over loaded MCP servers | Searchable/filterable by name and `<transport> · <status>` group; updates inspection fields only with no confirmation; runtime/connection are explicitly `Unknown (not probed)`/`Not probed` (or disabled/not running). |
| `hermes.enableMcpServer` | Enable MCP server... | Generic choice action; fixed `hermes -p <profile> mcp enable <name>` | Enabled when CLI exists and a disabled server is configured. Confirms profile/scope, revalidates via non-probing list, runs fixed command, re-reads list and verifies enabled state. Configuration only; never starts/stops a server or changes running sessions. |
| `hermes.disableMcpServer` | Disable MCP server... | Generic choice action; fixed `hermes -p <profile> mcp disable <name>` | Enabled when CLI exists and an enabled server is configured. Confirms scope, revalidates, runs fixed command, re-reads list and verifies disabled state. Configuration only; never stops a server or changes running sessions. |

The catalog is always visible, including when Hermes is not installed. A
disconnected or unknown binding stays in the panel and is disabled, following the
MenuMenu contract. When the Hermes binary exists but its gateway is offline the
adapter is still considered connected, so CLI-only actions remain enabled while
the gateway indicator shows `Stopped` and profile/active-agent/live-session values
show `Unavailable` (or `No active turn` when the gateway answered).

The default task-oriented taxonomy has twelve top-level categories: **Status**,
**Agent / Activity**, **Models**, **Usage & Context**, **Scheduled Jobs**,
**Sessions**, **Profiles**, **Skills**, **Tools**, **MCP Servers**, **Gateway**
and **Diagnostics**. **Agent / Activity**
contains **Refresh agent activity** together with the live agent, work-unit,
model/activity, elapsed, pending-approval, last-activity, completion and gateway
status fields. **Usage & Context** contains **Refresh usage and context** together
with the seventeen fields: safe session identity, session tokens,
sessions-started-today tokens/cost/breakdowns, context metrics, and compressions
(the existing dashboard is preserved unchanged). **Scheduled Jobs** places
**Refresh scheduled jobs**, **Enable scheduled job...**, **Disable scheduled
job...** and **Run scheduled job now...** on the same page as the seven
schedule/overview/next/last/error/history fields. **Sessions** places **New session...**, **Resume session...**, **Refresh
sessions** and **Inspect session...** together with the overview, active-session,
newest-first list and selected-session identity/state/activity/model/token/cost/
context/compression/profile/project fields. **Profiles** places **New session...**,
**Refresh profiles** and **Inspect profile...** together with the profile
overview, current profile/model, available profile list and selected-profile
inspection/status fields. **Skills** places **Refresh skills**, **Inspect skill...**,
**Enable skill...** and **Disable skill...** together with the overview, compact
list, target/scope and selected-skill status/category/source/description fields.
**Tools** places **Refresh tools**, **Inspect toolset...**, **Enable toolset...**
and **Disable toolset...** together with the overview, compact list, target/scope
and selected-toolset status/kind/description/dependencies fields. **MCP Servers**
places **Refresh MCP servers**, **Inspect MCP server...**, **Enable MCP server...**
and **Disable MCP server...** together with the overview, compact list,
target/scope and selected-server transport/configured-state/connection/runtime/
tools-filter fields. **Models** contains **Refresh model configuration**, **Choose
default model...** and **Use favorite model...** together with the five model state
fields; **Status**, **Gateway** and **Diagnostics** keep their related actions and
state fields.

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

## Scheduled jobs monitoring

The **Scheduled Jobs** category shows the overview and its related controls on
the same compact page: **Refresh scheduled jobs**, **Enable scheduled job...**,
**Disable scheduled job...**, **Run scheduled job now...** and all seven jobs
state fields (scheduler status, overview, job list, next execution, last
execution, errors and execution history).

### Verified Hermes scheduling interfaces (v1.0.4)

- Hermes stores per-profile jobs in `$HERMES_HOME/cron/jobs.json` (`{"jobs":
  [...], "updated_at": ...}`) and durable execution attempts/failure incidents in
  `$HERMES_HOME/cron/executions.db` (SQLite tables `executions` and
  `cron_incidents`). The scheduler writes ticker liveness markers
  `cron/ticker_heartbeat` (`<epoch> <pid>`) and `cron/ticker_last_success`.
- Hermes' CLI exposes `hermes cron list --all`, `status`, `runs`/`history`,
  `incidents`, `doctor`, `create`/`add`, `edit`, `pause`, `resume`, `run`,
  `cancel`, `remove` and `tick` (verified with `--help` on Hermes Agent v1.0.4).
  Its list/status/runs outputs are human-formatted text without `--json`, so
  MenuMenu reads the guarded local store directly for structured indicators
  instead of scraping terminal output. The write actions MenuMenu exposes use the
  supported CLI subcommands, not direct writes to `jobs.json` or
  `executions.db`.
- `run` triggers the next scheduler tick semantics through `hermes cron run
  <job_id>`; depending on the job and environment the CLI may execute the job
  synchronously (including model inference or scripts), so MenuMenu warns in the
  chooser, requires explicit confirmation, runs it off the Tk thread with a hard
  timeout, and reports an unverified/uncertain result honestly if it cannot prove
  the trigger/result in the store.
- **Job creation and editing are not implemented.** Hermes supports `hermes cron
  create <schedule> [prompt] ...` and `hermes cron edit <job_id> ...` with many
  free-form options (schedule, prompt, script, monitor URL, workdir, model,
  provider, delivery targets, environment choices). MenuMenu's adapter contract
  has no generic free-text/form-input action and the allowlist forbids arbitrary
  argv, so safely accepting arbitrary prompts/scripts/paths/delivery targets is
  not possible with the existing interface; these actions are documented as
  excluded rather than exposing an unsafe partial form. Removal, cancel and
  incident acknowledgement are likewise not exposed.

### Store safety and privacy

- The `cron` directory must be a private directory owned by the current user
  (`0700`, no group/other bits). Regular files used are `jobs.json`,
  `executions.db` (and optional `-wal`/`-shm` sidecars) and the ticker markers,
  all owned by the current user and not group/world-writable; any ownership,
  symlink, permission or directory mismatch degrades the affected values to
  `Unavailable`. The real Hermes `executions.db` is created mode `0644` inside a
  private `0700` directory, so read access is allowed only when the parent
  directory is private and the file is not group/world-writable.
- Only whitelisted safe metadata is extracted from jobs: job ID (validated as
  `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`), sanitized job name, enabled/state,
  schedule display/expression, next/last timestamps, last status and sanitized
  error text. The stored `prompt`, `skills`, `script`, monitor settings,
  `workdir`, `interpreter`, `model`/`provider`/`base_url`, `origin`/chat IDs and
  paused reasons are never read into display values or choice labels. Job names
  are the stored user-facing job labels; when a job was created without `--name`,
  Hermes itself may derive that label from the prompt prefix, but MenuMenu never
  reads or displays the stored prompt.
- Execution history reads only `job_id`, `status`, timestamps, `error` and
  `delivery_outcome` (never process IDs or internal source metadata).
  `executions.db` is opened with SQLite URI `mode=ro` and `PRAGMA busy_timeout =
  500`; no table is created or modified. Missing database means an empty history;
  a present but untrusted/incompatible database makes history and errors
  `Unavailable`.
- Error text is control-stripped, whitespace-collapsed, length-bounded and passed
  through secret redaction (`Bearer ...`, `sk-...`, `api_key`/`token`/`secret`/
  `password` assignments) before display; tests assert prompt text, chat IDs,
  base URLs, script paths, paused reasons and secret-shaped values never appear.

### Background loading and verified job actions

- A bounded daemon worker reads the store when stale (`JOBS_CACHE_SECONDS = 2.0`
  s); the first snapshot shows `Loading...` (or `Not loaded` when automatic
  loading is disabled) and `hermes.refreshJobs` forces a background reread and
  publishes `Scheduled jobs refreshed.` or `Scheduled jobs unavailable.`. If
  `$HERMES_HOME/cron` does not exist at all, the adapter reports the empty state
  synchronously without a background thread because there are no jobs/runs to
  inspect.
- Enable/disable/run-now choices are built from the loaded safe job view:
  enable lists only `Disabled` jobs, disable lists only `Enabled` jobs, and
  run-now lists only `Enabled` jobs (disabled, terminal `Completed` and `Error`
  jobs are excluded; a paused job must be enabled before run-now). The selected ID must match the validated job-ID grammar
  and an existing policy-eligible job; no free text or panel binding ever becomes
  argv.
- Every job action uses the generic MenuMenu choice dialog + explicit
  confirmation (the confirm dialog shows the selected job's safe ID/status/
  schedule/next/last details and states it will be verified). The command runs on
  a dedicated daemon worker with `JOB_ACTION_TIMEOUT = 15.0` s for pause/resume
  and `JOB_RUN_TIMEOUT = 120.0` s for run-now, no shell, bounded output and
  forwarded `HERMES_HOME` when an explicit home is configured. Concurrent job
  actions are rejected while one is running; job action buttons are disabled
  until the safe job view is loaded and while an action is in progress.
- After the CLI returns, the adapter re-reads `jobs.json` (and, for run-now, the
  execution ledger) to verify the result: enable requires the job to become
  effectively enabled, disable requires it to become disabled, and run-now
  requires a fresh `manual_run_at`/`last_run_at`, a next-run stamp set at trigger
  time or a recent ledger row. Success publishes `Scheduled job <enabled|
  disabled|run triggered> and verified: <name>.`; a zero exit without the
  expected stored state publishes `... could not be verified; check Hermes
  scheduled jobs manually.`; a non-zero exit, timeout or command failure
  publishes a generic failure/timeout notice without exposing raw CLI output.
  The job cache is refreshed from the store before the notice is published.

## Sessions inspection

The **Sessions** category lists recent stored Hermes sessions newest first by
`COALESCE(last_activity_at, started_at)` from the guarded read-only
`$HERMES_HOME/state.db` session store. Hidden and archived sessions are excluded;
the recent list is capped at 200 rows and the overview/list/choice dialog report
excess rows explicitly rather than silently hiding them. Only whitelisted safe
metadata is read: source, timestamps, `ended_at`/`end_reason`, model,
billing provider, numeric token/cost/status columns, `message_count` presence
and the numeric context anchor/route values from `model_config`. Titles,
`display_name`, prompts, messages, tool calls, cwd/workspace, session keys,
chat/user IDs, raw session IDs and credentials are never selected or displayed.
A raw session ID is used only internally for joins and selection and is shown
only as the first 12 hex characters of its SHA-256 hash (`ref ...`).

State classification is grounded in persisted/runtime facts, never elapsed time:

- **Completed**: the row carries a persisted `ended_at` or `end_reason`.
- **Active**: an open persisted row matches a live entry in Hermes'
  read-only active-session lease registry (`runtime/active_sessions.json`, owner
  PID alive and matching recorded process start time when present, group-readable
  as Hermes writes it, no world-write permissions, bounded JSON).
- **Inactive**: an open persisted row without a live lease when the registry was
  readable.
- **Unknown**: the active registry is untrusted/unreadable; non-completed
  sessions are not guessed as inactive in that case.

The currently active session(s) field is always separate from the selected
session fields. Selecting **Inspect session...** opens the shared generic
searchable choice list (search matches the reference, model, source and state;
the new group filter filters by `source · state`), confirms the selected session
and updates only adapter-local inspection fields. The selected-session metrics
use the same truthfulness rules as the Usage & Context dashboard: cumulative
stored session tokens vs persisted context anchor occupancy, estimated vs actual
cost, cached-token availability requiring both cache columns, and compression
counts from `session_model_usage` with `Unavailable` for missing attribution
rather than invented zero. Selection never resumes the session, changes the
active session, writes state.db, starts inference or invokes a CLI command.

### Project-based session management and terminal launch (HERMES-008A)

Verified CLI options in Hermes v1.0.4 before implementation:

- `hermes -p <profile> chat` explicitly selects a profile for this invocation
  without writing `active_profile` or changing the persistent default profile.
- `-m/--model <model>` and `--provider <provider>` on `hermes chat` are supported
  per-invocation overrides; they do not change persistent model configuration
  and are passed only for new sessions.
- There is no dedicated `--session-title/--session-name` flag. The supported
  title interface is `hermes chat -c <name> --create-if-missing`; it resolves an
  existing session by exact session ID, exact title, or a `<name> #N` numbered
  continuation (verified against Hermes v1.0.4 `resolve_session_by_title`), and
  creates a fresh titled session only when none resolves. MenuMenu therefore
  distinguishes `found`, `absent` and `unknown` for the target profile's guarded
  store on the background launch worker: existing matches are refused, an
  unreadable/locked/malformed/incompatible store (`unknown`) refuses named launch
  without touching the terminal, and unnamed launch stays available. Pending and
  live named launches for the same profile/name are also refused concurrently.
  Session names are normalized like Hermes stored titles (control/zero-width/bidi
  removed, whitespace collapsed, max 80 characters).
- `hermes chat --resume <session_id>` resumes a historical session; Hermes
  freezes the session launch route and rejects model/provider overrides on
  resume, so MenuMenu passes none and uses the raw ID only internally from the
  guarded session catalog (never displayed).
- `hermes` accepts `-p/--profile` before the subcommand; it is consumed before
  argparse and validated by Hermes' profile resolver.

New session and resume actions:

- **New session...** is a compact adapter-neutral form (project name, working
  directory with reusable directory browser, existing profile select, optional
  model override from local picker caches plus current default, optional session
  name) with **Start**/**Cancel** and generic saved-definition controls. Saved
  **project** definitions are stored only in MenuMenu `preferences.json` under
  `saved_forms` (bounded/sanitized, no credential-named fields); MenuMenu never
  stores credentials or conversation content. Selecting a saved project fills
  the form for editing or starting; editing updates the definition; deleting a
  saved definition only removes it from MenuMenu preferences and never touches
  project files or directories. Stored definitions are capped at 100: adding a
  101st is refused explicitly without dropping existing entries, while editing at
  capacity still works. Form create/edit/delete stage their changes and publish
  them to the in-memory list and selector only after preferences persistence
  succeeds, so a failed write leaves the previous selection and definitions intact.
- **Start** validates the existing accessible working directory (Unicode and
  spaces allowed), a live profile, optional valid provider/model pair, session
  name syntax/uniqueness and validated absolute Hermes/terminal executable
  paths. It then builds an argument array without a shell and launches
  asynchronously on a daemon worker:
  `xfce4-terminal --disable-server --working-directory=<dir> --title=... --execute <hermes> -p <profile> chat [-m <model> --provider <provider>] [-c <name> --create-if-missing]`.
  XFCE Terminal is the primary target; GNOME Terminal, Konsole and XTerm are
  supported with their safe argv forms. Popen uses `shell=False`,
  `start_new_session=True`, isolated stdio and the selected working directory.
  Existing Hermes processes are never killed or interrupted; persistent Hermes
  configuration and `active_profile` are never modified. Notices say that the
  terminal was launched using the existing or a different profile (persistent
  default unchanged) and that **session startup is not verified**.
- **Resume session...** lists only safely resumable historical sessions
  (`Inactive` or `Completed`, excluding `Active` and `Unknown`), with profile
  and state in labels/details/group for generic search/group filtering. Before
  launching it re-reads the guarded active-session lease registry (refusing
  when untrusted or when the session became active), rejects unavailable
  profiles, and tracks pending launches plus live launched terminal processes to
  refuse duplicate attachment. It launches
  `hermes -p <profile> chat --resume <session_id>` in a new terminal, preferring
  the session's recorded working directory when it still exists and is accessible
  (Hermes v1.0.4 also restores a recorded session cwd when present), otherwise
  opening the home directory and saying so in the launch notice. It reports
  launch separately from unverified startup. Completed/inactive sessions are
  not resumed automatically; only the explicitly confirmed action launches.
- Session rows read optional `profile_name`, `project_id` and `cwd` metadata in
  addition to existing safe fields. `profile_name` (validated) or the profile
  owning the store supplies the profile filter value; `project_id` is resolved
  through the guarded per-profile `projects.db` and `cwd` through Hermes'
  longest-folder ownership rule. No path, project id, raw session id or title is
  displayed, and missing/untrusted metadata becomes `Unavailable`/`No project`
  rather than an invented association. Sessions from the current profile store
  are listed; other profile stores are not enumerated (documented limitation).

## Profiles inspection

The **Profiles** category lists the default profile and live named profile
directories under the Hermes root (`~/.hermes/profiles/<name>` or `HERMES_HOME`
root; an explicit named-profile `HERMES_HOME` still discovers the sibling
profiles at its root). A named directory is listed only when its name matches
Hermes' profile-id grammar, it is a real directory (not a symlink), it carries a
Hermes profile identity marker (`config.yaml`, `.env`, `SOUL.md`, `profile.yaml`,
`auth.json` or `state.db`), and it is not tombstoned under `profiles/.deleted`.
Ghost directories without identity are excluded, matching Hermes' own listing
rule.

The current profile is derived read-only from the environment layout: a
`HERMES_HOME` pointing to `profiles/<name>` identifies that named profile;
otherwise a valid sticky `active_profile` file (valid name, live named profile,
not tombstoned) selects the named profile, and otherwise the current profile is
`default`. Available model/provider information is read from each profile's
`config.yaml` only: the adapter parses the simple top-level `model:` block for
`default`/`model` and `provider` scalars with a bounded size, owner/permission
check and no YAML code execution. Flow maps, anchors or other unsupported forms
become `Unavailable`; missing keys are `Not set`. `.env`, `auth.json`, API keys,
base URLs and all other configuration content are never read into display
values.

**Inspect profile...** uses the shared searchable choice list (search matches
profile name/model/provider; the generic group filter filters `Current` vs
`Available`), confirms the selection and shows the selected profile/model/provider
with an explicit `Same as current profile` or `Different from current profile —
environment unchanged` status. Selection is MenuMenu adapter-local view state
only. It never writes `active_profile`, never runs `hermes profile use` or any
other profile CLI, never restarts services and never changes the running Hermes
environment.

### Profile switching investigation (v1.0.4)

`hermes profile use <name>` writes the sticky `active_profile` file used by
future flag-less Hermes invocations; `hermes -p <name>` selects a profile only
for that invocation; creating/deleting/cloning profiles mutates disk/profile
state. There is no non-mutating "switch only the running environment" operation
that preserves the current gateway/sessions safely, and switching during a
running session would alter which profile future commands target. Profile
switching is therefore **not implemented** and documented as excluded; selection
is inspection-only.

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

## Skills, tools and MCP management (HERMES-009)

Verified against installed Hermes Agent v1.0.4 (2026.9.24, local commit
`3158e0779add`) before implementation. Three independent catalog categories keep
optional complexity discoverable without adding anything to the default Status
page.

### Data availability and scope

- **Skills** are listed offline from the guarded local profile
  `$HERMES_HOME/skills` directory: each regular `SKILL.md` is read (bounded,
  owner-checked, symlinks skipped) only for frontmatter name, description,
  category and safe provenance from `skills/.bundled_manifest` and
  `skills/.hub/lock.json`. Enabled/disabled state comes from the profile's
  `config.yaml` `skills.disabled` list, which is also read locally. No skill
  code, scripts or Python modules are imported or executed. Essential
  `hermes-agent` cannot be disabled. The scan shows the profile owning this
  `HERMES_HOME` (`default` or a named profile directory); only that profile's
  local skills directory is scanned (project-local/external dirs are not listed).
- **Tools** come from the fixed read-only CLI command
  `hermes -p <profile> tools list --platform cli` on a bounded worker. Hermes
  exposes configurable toolsets (built-in and plugin) and MCP tool filters at
  this interface, not a JSON per-tool table. Toolset kind, enabled/disabled state
  and concise description are shown; configuration scope is the owning profile's
  CLI platform (`platform_toolsets`/disabled-toolset configuration in
  `config.yaml`). Dependency/setup status is deliberately not evaluated and is
  shown as `Not evaluated (managed by Hermes; may require credentials or optional
  components)` rather than guessing; no tool, provider probe or network call is
  run to populate the list.
- **MCP servers** come from the fixed non-probing
  `hermes -p <profile> mcp list --json` and `mcp get <name> --json` commands
  (never `--probe`, `mcp test` or login). Only name, HTTP/stdio transport,
  configured `enabled` flag and the configured `tools.include`/`tools.exclude`
  filter (safe tool names only) are retained from the JSON; target URLs, command
  lines, arguments and environment values are discarded immediately and never
  displayed, stored or included in notices. Hermes' non-WebSocket control socket
  does not expose MCP runtime connection state, and MenuMenu never starts or
  connects to a server merely to populate the list. Enabled servers therefore
  show connection `Not probed` and runtime `Unknown (not probed)`; disabled
  servers show `Disabled (not running)` / `Not running (disabled)`. Live tools per
  server are not enumerated without probing; the configured include/exclude
  filter is shown where present.
- All list changes affect only the target profile's future sessions. Running
  sessions, servers and other configuration are not changed by MenuMenu; MCP
  enable/disable updates configuration only and never starts or stops a server.

### Skills, tools and MCP actions

- **Skills** — **Refresh skills** scans locally. **Inspect skill...** is a
  read-only searchable choice list (search by name/description, filter by
  `<category> · <status>`) that updates selected-skill fields without a
  confirmation. **Enable skill...**/**Disable skill...** list only eligible
  non-essential skills, confirm the profile and global `skills.disabled` scope,
  revalidate a fresh local scan immediately before applying, update only the
  disabled list via fixed `hermes -p <profile> config set skills.disabled <json>`
  argv (no shell), read `config.yaml` back and report verified/not-verified.
  Other disabled entries are preserved. A malformed/unreadable config yields
  `Unknown` status and disables toggles instead of guessing.
- **Tools** — **Refresh tools** reads the CLI list. **Inspect toolset...** is a
  read-only choice list filtered by `<kind> · <status>`. **Enable toolset...**
  and **Disable toolset...** confirm the profile and CLI-platform scope,
  revalidate the fresh list, run fixed `hermes -p <profile> tools enable|disable
  <name> --platform cli`, re-read the list and verify the toolset's actual state.
- **MCP Servers** — **Refresh MCP servers** reads the list/filter commands.
  **Inspect MCP server...** is a read-only choice list filtered by `<transport> ·
  <status>` and shows configured state, connection/runtime unknown state and
  configured tools filter. **Enable MCP server...**/**Disable MCP server...**
  confirm profile and scope, revalidate the non-probing list, run fixed
  `hermes -p <profile> mcp enable|disable <name>`, re-read the list and verify the
  configured `enabled` state. No server is probed or started at any point.
- Skill/tool/MCP list caches refresh on bounded daemon workers (five-second
  default TTL, configurable); toggles run on a single serialized daemon worker
  with a pending notice and explicit verified/failed/stale notice. Stale
  selections (removed skill/server, changed external state, CLI that exits
  successfully without changing state) are rejected or reported as not verified,
  never as success.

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

### Skills, tools and MCP discovery

- Skills: guarded recursive scan of `$HERMES_HOME/skills` (owner-owned regular
  files/directories, no symlinks, no world-write, bounded depth/files/size) and
  guarded reads of `config.yaml` (`skills.disabled`), `skills/.bundled_manifest`
  and `skills/.hub/lock.json`. No skill body beyond frontmatter/fallback
  description is retained; no third-party code is imported.
- MCP: fixed argv `hermes -p <profile> mcp list --json` and
  `hermes -p <profile> mcp get <name> --json` (name validated against the listed
  set, never `--probe`), plus fixed `mcp enable|disable <name>` for confirmed
  toggles. Only `name`, `transport`, `enabled` and valid `tools.include`/
  `tools.exclude` names are parsed from JSON; all other fields are discarded.
- Tools: fixed argv `hermes -p <profile> tools list --platform cli` plus fixed
  `tools enable|disable <name> --platform cli`. Output is parsed for status,
  validated toolset key, kind and description; no tool execution or dependency
  probing is performed.
- Skills toggles use fixed argv `hermes -p <profile> config set skills.disabled
  <sorted JSON list>` and local `config.yaml` read-back verification; only the
  `skills.disabled` list is changed. All resource CLI calls run without a shell
  in bounded background workers (`RESOURCE_COMMAND_TIMEOUT = 15` s default) with
  `HERMES_HOME` forwarded when explicit; no MCP `--probe`, login, reset or
  network action is ever invoked.
- Skills refresh can work offline from local files; tools/MCP listing and all
  three toggle operations require the Hermes CLI (which can be used while the
  gateway is offline). Unavailable/untrusted data shows `Unavailable`; malformed
  skill disabled config shows `Unknown` status and disables toggles.

### Read-only local cron store (scheduled jobs)

- Paths: `$HERMES_HOME/cron/jobs.json`, `$HERMES_HOME/cron/executions.db`,
  `cron/ticker_heartbeat`, `cron/ticker_last_success`. The `HERMES_HOME` and
  `cron` directories must be private; regular files must be owned by the current
  user and not group/world-writable, and symlinks are rejected. Missing `cron`
  directory is an empty store; missing `jobs.json`/`executions.db` are empty
  job/history data; untrusted paths or malformed JSON/SQLite schema yield
  `Unavailable` for affected fields.
- `jobs.json` is read as bounded UTF-8 JSON (max 2 MiB) and only safe metadata
  listed above is extracted. `executions.db` is opened with SQLite URI `mode=ro`
  and schema-checked (`executions`, optional `cron_incidents`) before querying at
  most 20 newest ledger rows; no row is inserted, updated or migrated.
- Scheduler status is derived from the same liveness markers Hermes uses:
  heartbeat epoch is at most 200 s old (`TICKER_INTERVAL_SECONDS * 3 + 20`) and
  its PID is alive; last success must also be within 200 s for `Running`, else
  `Stale`; dead/stale heartbeat is `Stopped`; missing/malformed markers are
  `Unavailable`.
- A bounded daemon worker (`JOBS_CACHE_SECONDS = 2.0` s) reads the store so
  snapshots never block on JSON/SQLite I/O; the explicit refresh action forces a
  reread and publishes a notice.

### Read-only local session/profile inspection stores

- **Sessions**: the same validated private `state.db` open mode (`mode=ro`, busy
  timeout) is used for a bounded `sessions` query (newest 200, hidden/archived
  filtered when those columns exist) plus one aggregate compression query over
  `session_model_usage` for the fetched session IDs. Query columns are selected
  only when present in the schema; missing required `id`/`started_at` yields
  `Unavailable`. No `messages`/content table, title, workspace, prompt, raw ID,
  route credential or transcript is queried or displayed. The active-session
  registry at `$HERMES_HOME/runtime/active_sessions.json` is read only when the
  runtime directory and file are owned by the current user, are not symlinks,
  are not world-writable and are within the 2 MiB cap; entries require a live
  owner PID (and matching `/proc` process start time when recorded), are bounded
  at 200 entries, and only `session_id` (internal join key), `surface` and
  liveness metadata are consumed. Missing registry/file means no active sessions;
  malformed/untrusted registry means active status `Unavailable` rather than
  guessing.
- **Session project association**: the per-profile `projects.db` is read only
  after private-directory/regular-file/ownership/no-group-or-world-write and
  sidecar checks using SQLite `mode=ro`; only `projects(id,name,archived)` and
  `project_folders(project_id,path)` are read for display-name resolution and
  longest matching folder ownership. Missing `projects.db` is an empty project
  store; malformed/untrusted stores yield `Unavailable` rather than guessed
  associations. No CLI project writes or mutations are performed.
- **Profiles**: the Hermes root, `profiles` directory and live profile
  directories are read with owner/regular-file/no-symlink/no-world-write guards
  and bounded scans; profile `config.yaml` is read as bounded UTF-8 bytes and
  only the `model` scalar keys are parsed. No CLI process, `.env`, `auth.json`,
  credentials, profile paths or arbitrary profile metadata are displayed.
- Both reads run in bounded daemon workers (`SESSIONS_CACHE_SECONDS = 2.0` s,
  `PROFILES_CACHE_SECONDS = 5.0` s); snapshots show `Loading...`/`Not loaded` or
  previous values and never block the Tk thread on SQLite/filesystem I/O.
  Explicit refresh actions force a reread and publish sequenced completion
  notices. Selection actions update only in-memory inspection state.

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

The three scheduled-job choice actions run only these fixed-shape subcommands:

```
hermes cron resume <job_id>   # enable a disabled job
hermes cron pause <job_id>    # disable an enabled job
hermes cron run <job_id>      # trigger run-now
```

`<job_id>` comes only from the adapter's own loaded, validated job store and must
match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` and an eligible existing job; it is
passed as a single argv element, never from UI text or panel bindings. Output is
captured and discarded for display (only generic notices are returned); timeouts
are 15 s for pause/resume and 120 s for run-now, with the shared output cap.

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
- Scheduled jobs are cached for `JOBS_CACHE_SECONDS = 2.0` s and loaded on a
  daemon worker; first load shows `Loading...`, explicit refresh forces a reread,
  and job enable/disable/run-now run on a separate bounded daemon worker that
  re-reads the store and publishes a verified or uncertain completion notice.
  `auto_refresh_jobs=False` disables automatic loading while the explicit action
  still works.
- Sessions are cached for `SESSIONS_CACHE_SECONDS = 2.0` s and profiles for
  `PROFILES_CACHE_SECONDS = 5.0` s, both loaded on bounded daemon workers;
  first load shows `Loading...`, explicit refresh forces a reread, and selection
  actions update adapter-local inspection state immediately. `auto_refresh_sessions=False`
  and `auto_refresh_profiles=False` disable automatic loading in tests while
  explicit refresh actions still work.
- Terminal launches (new session and resume) run on bounded daemon workers
  (`_terminal_worker`) with sequenced notices; form validation and saved project
  definition reads/storage keep SQLite and CLI work off the Tk thread. Saved
  form definitions live under `saved_forms` in MenuMenu `preferences.json`
  (bounded/sanitized) and are never adapter configuration.
- A pending model default change runs on its own daemon worker, publishes an
  `Applying default model ... and verifying...` notice, rejects concurrent
  model changes, prevents an older background refresh from overwriting its result,
  and publishes a final verified success or failure notice. Notices are surfaced
  generically by the UI only while the previous notice is still shown; if a
  background worker finishes before the first refresh observes the pending
  progress text, the UI shows the completed notice directly instead of leaving
  the stale progress message.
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

Scheduled-job creation/editing (`hermes cron create`/`edit`), removal, cancel
and incident acknowledgement were also excluded: the CLI exists and supports
them, but they require arbitrary free-form prompts/schedules/scripts/paths or
destructive lifecycle changes that cannot be represented safely by the current
no-argument/fixed-argv MenuMenu action contract. Only existing-job enable,
disable and run-now are exposed, each behind a choice dialog, explicit
confirmation, a fixed subcommand allowlist, a bounded background worker and
read-back verification.

## Try it

With Hermes installed and optionally its gateway running:

```bash
python3 -m menumenu
```

On Home, select **Hermes Agent**. The **Status overview** tree page shows all forty
fields and remains compact and scrollable as the field count grows; the default
task-oriented taxonomy places **Check Hermes version**, **Refresh gateway
status**, **Refresh agent activity**, **Refresh model configuration**, **Choose
default model...**, **Use favorite model...**, **Refresh usage and context**,
**Refresh scheduled jobs**, **Enable scheduled job...**, **Disable scheduled
job...** and **Run scheduled job now...** under **Status**, **Gateway**, **Agent /
Activity**, **Models**, **Usage & Context**, **Scheduled Jobs** and
**Diagnostics**. Each action declares its relevant state fields through the
adapter-neutral `Action.related_state_fields` metadata, so category and action
pages show the matching compact label/value rows together with their actions:
**Agent / Activity** shows the live agent, work-unit, current model/activity,
elapsed, pending-approval, last-activity, completion and gateway fields; **Usage &
Context** shows the safe session identity and the sixteen
session/token/context/cost/compression/started-today fields with a compact
progress meter immediately beside the context utilization percentage;
**Scheduled Jobs** shows the scheduler, overview, job list, next execution, last
execution, errors and execution history together with refresh, enable, disable
and run-now controls; **Models** shows all five model values with the model
actions; and **Gateway** shows the four gateway fields with **Refresh gateway
status**. Multiple placements of the same action repeat its state fields on each
page. Status values with `tone_map` metadata are colored semantically
(success/info/warning/danger/muted) from the active skin, and fields with
`progress=True` render a compact meter beside their value. The primary layout
reference is 1000×800; smaller windows keep their scrollable catalog canvas. The
catalog's **Edit command catalog...**, live **Search commands** field, personal
panels and skins work as for any registered adapter. Personal panels retain their
card styling and can bind controls to all forty indicator IDs and all eleven
action IDs, including the reusable progress meter immediately beside progress
values.

Without Hermes installed the catalog remains visible and every action is disabled.

## Scope and limitations

- Read-only status/config/usage/job-store inspection; the only writes are the
  explicitly confirmed persistent-default model changes (`model.default`, and
  `model.provider` when safe) and the explicitly confirmed existing-job
  enable/disable/run-now Hermes CLI subcommands, each followed by verification.
  No job creation, editing, removal, cancellation or incident acknowledgement is
  exposed. No prompt submission by MenuMenu, session transcript access, session
  tickets, WebSocket RPC, gateway start/stop/restart, running-session model
  switching, automatic approvals, session interruption, fallback mutation,
  reasoning writes or arbitrary command execution. MenuMenu itself starts no
  paid model request, but an explicitly confirmed **Run scheduled job now...**
  can cause Hermes to execute the selected job (including inference or scripts);
  the confirmation and action note warn explicitly before anything runs.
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
- Sessions and profiles are read-only inspection surfaces. Session choices are
  limited to the newest 200 visible sessions (excess reported explicitly), hidden
  and archived rows are excluded, and titles/prompts/messages/raw IDs/workspaces
  are never queried or shown. Active/inactive/completed classification uses only
  persisted end markers and the live active-session lease registry; an untrusted
  registry yields `Unknown`/`Unavailable`, never an inferred inactive/active
  state. Historical inactive/completed sessions can be opened only through the
  explicitly confirmed **Resume session...** terminal launch (fixed `hermes chat
  --resume <id>`, fresh active-lease and duplicate-launch checks; active/unknown
  sessions excluded; startup not verified). Profile selection is inspection-only;
  profile switching (`hermes profile use`) and any CLI mutation are excluded. Profile model/provider parsing supports simple `config.yaml`
  `model` mappings; unsupported YAML forms become `Unavailable`. The generic
  choice dialog now offers a group filter in addition to search (reused by all
  adapters).
- Scheduled jobs are read from the guarded local cron store in read-only mode;
  only safe job metadata, execution ledger status/error/delivery fields and
  scheduler liveness are displayed. Stored prompts, scripts, origins/chat IDs,
  workdirs, base URLs, credentials, model/provider pins and paused reasons are
  never displayed; error text is redacted and bounded. Prompt-derived automatic
  job names are hidden, and URL credentials are redacted from names and errors.
  Hermes' cron store schema is internal and guarded with `Unavailable` fallback.
  Job creation/editing is excluded because the existing interface has no safe
  free-text form contract. Run-now may execute the job (including paid
  inference/scripts) and can time out in the bounded worker; an unverified
  outcome is reported explicitly. Execution verification distinguishes pre-action
  state, trigger acceptance, observed ledger execution, successful completion,
  delivery failure, unrelated scheduled occurrences and uncertain outcomes;
  an unchanged `next_run_at`/`manual_run_at` is never accepted as proof. Job
  actions re-read and revalidate the selected job immediately before the CLI
  command. Inventories beyond the processing/selection limits are reported
  explicitly rather than silently ignored.
- No session content, `.env`, `config.yaml` raw text or credential values are read
  or displayed; only whitelisted configuration fields are parsed from
  `hermes config get --json` (which masks secrets on the Hermes side as well).
  Provider changes are refused when inline/endpoint-bound credentials are present.
- Skills are listed only from the owning profile's local `skills/` directory;
  project-local/external dirs and plugin-provided skills are not enumerated, and
  descriptions/categories come from bounded frontmatter parsing. Skill toggles
  only update global `skills.disabled` for the owning profile (not per-platform
  `platform_disabled`) and cannot individually enable an ambiguous duplicate whose
  declared name is disabled; that case is refused rather than guessing. The
  guarded `skills.disabled` YAML reader accepts both block-sequence indentation
  forms and simple flow lists, ignores nested sibling `disabled` keys, and refuses
  duplicate direct keys, conflicting top-level `skills` keys, tabs, flow mappings
  and malformed/ambiguous structure as `Unknown` instead of guessing. Before a
  toggle writes, the list is re-read and compared with the revalidated snapshot;
  a concurrent edit is reported as a conflict without writing. After the CLI
  command the entire resulting disabled set is read back and compared, so an
  incomplete write or unrelated-entry loss is reported as unverified/conflict
  rather than success. The installed Hermes `config set skills.disabled` command
  emits a non-fatal "not a recognized config key" notice for this runtime key,
  but saves the list and the skill loader reads it; MenuMenu verifies the actual
  file contents.
- Tools are listed at Hermes' configurable toolset granularity (the official
  `tools list` interface; plugin toolsets included) with concise descriptions;
  individual built-in tool membership and dependency/setup availability are not
  probed. Toolset toggles apply to the CLI platform of the owning profile only.
- MCP server runtime connection status and live tool lists are not available
  through Hermes' safe read-only control socket without probing or WebSocket RPC;
  MenuMenu shows configured enabled/disabled state and configured tool filters,
  marks connection `Not probed` and runtime `Unknown (not probed)` (or disabled/not
  running), and never starts a server to populate the list. MCP enable/disable is
  configuration-only and does not stop a server already running in the gateway.
- Session model switching is intentionally not implemented in HERMES-004; see the
  verified interface notes above. The live provider/reasoning may differ from
  configured values and are not inferred.
- One local profile is inspected at a time: `HERMES_HOME` (default `~/.hermes`).
  Named profiles can be targeted by launching MenuMenu with a different
  `HERMES_HOME`; explicit `hermes_home` constructor values are forwarded to CLI
  subprocesses. Resource, model and scheduled-job CLI commands pass the owning
  profile explicitly with `-p <profile>` so a sticky `active_profile` in the root
  home cannot redirect writes or verification to another profile. When the
  discovered sticky/current profile differs from the owning resource target, both
  are shown explicitly in scope/overview values, resource choice details and
  notices; confirmation, execution and read-back keep using the same captured
  target profile.
- The CLI version probe runs on a bounded background worker with cached display
  (`Loading...` before first result, `Unavailable` on failure); model
  configuration loading/changes, activity polling, usage polling, scheduled-job
  polling and job actions, skills scanning, tool/MCP discovery and all
  skill/tool/MCP toggles use bounded background workers. Gateway control-socket
  probes in `snapshot()` and direct refresh/version actions remain synchronous but
  hard-bounded by short socket/command timeouts (documented as a maintenance
  limitation in `docs/reports/HERMES-007A.md`).
- The control-socket protocol is implemented defensively for protocol version 1.
  A future Hermes protocol change is rejected (gateway shows `Stopped`) rather than
  guessed at, while CLI version and model actions continue to work.
- Available model inventory comes from local Hermes picker caches plus current
  configuration and MenuMenu favorites, not a live network catalog refresh.
- This module is an experimental prototype integration, consistent with MenuMenu 0.3.0; no
  production plugin discovery or transport layer is introduced.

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
usage polling and completion notice, fast-completion notice race handling, compact reusable progress meters immediately beside percentage values, explicit sessions-started-today labels, safe session identification and no-raw-ID checks, 1000×800 fit and smaller-window scrolling, searchable choice inventory, same-provider and
provider changes, stale-route detection and verified/uncertain rollback, refusal
with endpoint-bound credentials, invalid choices, MenuMenu favorites, generic
choice dialog/confirmation behavior, personal-panel choice invocation, a
graphical catalog/personal-panel smoke test, guarded cron-store parsing with
fixture job/execution/incident/heartbeat stores, scheduler states, privacy-safe
job/error/choice values, permission/schema guards, non-blocking jobs refresh,
enable/disable/run-now fixed-argv actions with store-updated verification,
invalid targets, non-zero/timeout/uncertain-result reporting, concurrency
rejection, pre-action/manual-vs-scheduled execution verification, stale job
selection rejection, worker-cleanup, explicit large-inventory truncation,
prompt-derived-name and URL-credential redaction, fast/overlapping notice races,
revision-tracked identical completion notices, DST-safe dual-bound day accounting
and exact missing/null/empty model rollback with concurrent-change detection,
read-only session listing/order/active-inactive-completed classification with
liveness-checked active leases, selected-session metrics parity and privacy,
session/profile truncation and unavailable/insecure schema handling, guarded
profile discovery/current-profile resolution/sticky active_profile/named-home
detection, safe model/provider parsing and malformed-config degradation,
inspection-only selection preserving files/CLI/environment, generic choice group
filtering, responsive reflow of Sessions and Profiles pages at 730×650 and
1000×800 in both skins, generic form/dialog directory browsing/saved project
definition storage/edit/delete safety, fake terminal executable launch argv
(including spaces/Unicode paths, profile isolation, model/provider/session-name
overrides, resume argv and no shell), validation failures for missing
directories/unavailable profiles/duplicate titles/invalid model values,
active-lease and in-flight duplicate-attachment prevention, reliable
project/profile association and no-invention checks, and the 1000×800 Scheduled
Jobs page fit/scroll/personal-panel check. Model
changes were also exercised manually against a disposable `HERMES_HOME` profile
with the real Hermes CLI; no paid inference request was made.

HERMES-009 resource tests use an isolated fake CLI plus fixture skills,
toolsets and MCP servers with decoy secrets in raw CLI JSON. They cover skill
inventory/category/status/source/scope/selection, essential-skill protection,
enable/disable fixed argv and config read-back verification, stale and failed
toggles, malformed config `Unknown` state, toolset descriptions/scope/dependency
unknown/availability and toggle verification, MCP privacy (no URLs/arguments/
environment values in values, choices or notices), non-probed runtime/connection
states, MCP toggle verification and failure, empty and unavailable states across
all three categories, and both skins/resizing of the Skills, Tools and MCP Servers
pages with searchable/group-filtered choice dialogs. No real Hermes configuration
is modified by automated tests.
