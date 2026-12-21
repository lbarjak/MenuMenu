# Hermes integration roadmap

Owner-approved development order, following the HERMES-003 usability milestone (2026-12-21).

MenuMenu is a configurable companion control panel, not a replacement for the Hermes CLI, TUI or desktop app. Keep application-specific transport and execution in the adapter, while making generic UI capabilities reusable by other adapters. Each task should be tested locally and reviewed before merging.

## Completed milestones

- HERMES-001: [interface assessment and inventory](assessments/HERMES-001.md).
- HERMES-002: first read-only Hermes adapter, status and version.
- HERMES-003: read-only model configuration, live active-work model, compact status rows, related state fields displayed alongside actions, and background completion feedback.
- HERMES-004: searchable provider/model selection, MenuMenu-managed favorites, confirmed and verified persistent default model changes; session-scoped switching remains a documented limitation.
- HERMES-005: Agent / Activity live monitoring with verified agent state, work units, current model/activity, elapsed/last activity, pending approval/input counts, gateway health, non-blocking background polling and adapter-neutral semantic color tones.
- HERMES-007: Scheduled Jobs & History monitoring with a same-page overview/list/next/last/errors/history view over the guarded local cron store, scheduler liveness, non-blocking refresh, confirmed enable/disable/run-now choice actions using fixed allowlisted `hermes cron` subcommands with background execution and read-back verification, privacy-safe job/error metadata, and documented exclusion of job creation/editing under the no-argument/fixed-argv contract.
- HERMES-008: Sessions & Profiles inspection with a same-page newest-first recent-session list (searchable/filterable generic choice selection, safe active/inactive/completed classification from persisted end markers and liveness-checked active leases, selected-session token/cost/context/compression metrics, strict raw-ID/title/content privacy) and guarded local profile discovery/current-profile identification/model-provider display with inspection-only selection; profile switching investigated and documented as unsupported.
- HERMES-008A: Project-based session management with reusable adapter-neutral form and directory-browser capability, MenuMenu-local saved project definitions (edit/delete without touching files), new Hermes session terminal launch (XFCE Terminal primary, explicit profile via `-p`, verified `-m/--provider` and `-c --create-if-missing` options, validated executable/argv arrays, no shell, asynchronous, no persistent config/default-profile change), safe historical session resume via fixed `chat --resume` with fresh active-lease/in-flight duplicate-attachment prevention, profile-filtered session choices, reliable Hermes `projects.db`/folder association and selected-session profile/project display, with terminal launch explicitly distinguished from unverified session startup.
- HERMES-009: Skills, Tools & MCP Servers management with three independent catalog categories; guarded local skill discovery (metadata/provenance only, no skill execution) and profile-scoped confirmed `skills.disabled` enable/disable with revalidation/read-back verification; fixed non-interactive toolset listing and confirmed CLI-platform enable/disable with read-back verification and explicit unevaluated dependency state; non-probing MCP server listing with configured state/tool filters, explicit unknown connection/runtime state, privacy-safe parsing (no URLs/credentials/arguments/environment) and configuration-only confirmed enable/disable; bounded background refresh/action workers and isolated fake-CLI regression tests covering privacy, empty/unavailable/stale/failed states and both skins/resizing.
- HERMES-007A: [reliability and correctness review](reports/HERMES-007A.md) covering scheduled-job execution verification, background completion races, exact/guarded model rollback, immediate job revalidation and worker cleanup, version-probe backgrounding, DST-safe dual-bound usage-day accounting, explicit large-inventory truncation and privacy hardening; all findings FIXED except documented bounded synchronous gateway/action probes.
- HERMES-006: Usage & Context monitoring with safe session identification, cumulative session token counters, sessions-started-today token/cost/breakdown aggregates (explicitly labelled after investigating the absence of per-call usage timestamps), last provider context occupancy/limit/utilization with a compact progress meter immediately beside the percentage, estimated vs actual cost, compressions, missing values shown as Unavailable, read-only guarded local store access and non-blocking background polling.

## Approved development sequence

| Task | Scope | Priority |
| --- | --- | --- |
| HERMES-004 | Model selection, explicit session/default scope, and favorites | High |
| HERMES-005 | Live agent state and attention/approval indicators | High |
| HERMES-006 | Token, cost and context visibility | High |
| HERMES-007 | Scheduled jobs, run history and management | Medium |
| HERMES-008 | Sessions and profiles | Medium |
| HERMES-008A | Project-based session management and terminal launch | Medium |
| HERMES-009 | Skills, tools and MCP management | Medium |

This is a product development order, not a measured ranking of user demand. Verify the supported interfaces and current Hermes version before implementing each capability. Existing upstream improvements may already address some historical requests; MenuMenu should expose supported functionality rather than duplicate or patch Hermes internals.

## Public user needs and references

| User need | Public issue |
| --- | --- |
| Quick access to a small set of preferred models | [#13796](https://github.com/NousResearch/hermes-agent/issues/13796), [#23117](https://github.com/NousResearch/hermes-agent/issues/23117), [#99459](https://github.com/NousResearch/hermes-agent/issues/99459) |
| Clearly separate session model changes from persistent defaults | [#134354](https://github.com/NousResearch/hermes-agent/issues/134354) |
| Verify that a model switch actually takes effect | [#6213](https://github.com/NousResearch/hermes-agent/issues/6213), [#49732](https://github.com/NousResearch/hermes-agent/issues/49732) |
| Discover settings and commands without remembering their location | [#69025](https://github.com/NousResearch/hermes-agent/issues/69025), [#160374](https://github.com/NousResearch/hermes-agent/issues/160374) |
| Distinguish active work, waiting and failure; notice pending approvals | [#39556](https://github.com/NousResearch/hermes-agent/issues/39556), [#9116](https://github.com/NousResearch/hermes-agent/issues/9116), [#17934](https://github.com/NousResearch/hermes-agent/issues/17934) |
| Continuous token, cost and context visibility | [#11701](https://github.com/NousResearch/hermes-agent/issues/11701), [#4253](https://github.com/NousResearch/hermes-agent/issues/4253), [#57748](https://github.com/NousResearch/hermes-agent/issues/57748) |
| Scheduled-job overview and execution history | [#42246](https://github.com/NousResearch/hermes-agent/issues/42246), [#106615](https://github.com/NousResearch/hermes-agent/issues/106615) |
| Organize sessions and discover profiles | [#69514](https://github.com/NousResearch/hermes-agent/issues/69514), [#10674](https://github.com/NousResearch/hermes-agent/issues/10674) |
| Manage skills individually | [#642](https://github.com/NousResearch/hermes-agent/issues/642), [#38632](https://github.com/NousResearch/hermes-agent/issues/38632) |
| Make actual errors easy to locate | [#40854](https://github.com/NousResearch/hermes-agent/issues/40854) |

## Interaction principles

- Show relevant values and actions together on the same page. Use compact rows rather than oversized indicator cards.
- Make the default task-oriented catalog useful while allowing users to arrange their own menus and panels.
- Separate a configured default, selected session, active work and effective provider/model; never infer one from another.
- A model selection is not a request to run inference. Confirm the scope, apply only the requested change, and verify the resulting state before reporting success.
- Favorites are user presentation preferences, not extra adapter permissions. Keep stable action IDs and route all execution through adapter validation.
- Never store credentials or temporary session tickets in layouts, preferences, logs or reports. Do not silently enable services, change security settings or restart active sessions.
- Prefer existing Hermes interfaces. If selection, async results, or richer controls are needed, extend MenuMenu with a generic optional capability, preserve existing adapters and test compatibility.
