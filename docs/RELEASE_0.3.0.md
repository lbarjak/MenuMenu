# MenuMenu v0.3.0 — Beyond VS Code

Release checklist. Mark items complete only after verification and record the commit, test result or remaining limitation. The release is not published yet.

## HERMES-008A — Project launch

- [x] Verified real XFCE launch, working directory, profile isolation, saved project reuse, duplicate protection and historical resume with home-directory fallback. See the [desktop checkpoint](reports/RELEASE-0.3.0-B.md).
- [ ] Record owner acceptance and integration into develop.

## HERMES-009 — Skills, Tools and MCP

- [x] Inspect the installed Hermes version and supported interfaces. Document which data is available offline and which changes affect future or running sessions. — Hermes Agent v1.0.4 (2026.9.24, local `3158e0779add`) inspected; offline local skill/config data vs CLI tools/MCP list and toggles documented in `menumenu_hermes/README.md`; changes affect future sessions only, running sessions/servers untouched.
- [x] Provide separate, searchable Skills, Tools and MCP Servers sections. Keep optional controls inside each section and show results alongside the relevant actions. — Three independent taxonomy categories with searchable/group-filtered inspection choices and related enable/disable/refresh controls (regression suite: 235 tests OK).
- [x] Show the target profile. Distinguish installed, configured, enabled and live states where supported. Display unknown state explicitly. Listing must not start servers, run tools, load third-party code or send prompts. — Profile/scope fields shown in every section; runtime MCP connection/live state `Not probed`/`Unknown (not probed)` (or disabled/not running); dependencies `Not evaluated`; malformed skill status `Unknown`; listing only reads local skill metadata and non-probing CLI output.
- [x] Support individual enable/disable operations where Hermes offers a reliable interface. Confirm the target and scope, revalidate before applying, read back and report the verified outcome. Do not expose secrets, arguments, environment variables or raw server URLs. — Skills via fixed `config set skills.disabled` + local read-back; tools via fixed `tools enable|disable --platform cli` + re-list; MCP via fixed `mcp enable|disable` + re-list; all confirm profile/scope, revalidate fresh state, report verified/unverified, and fake-CLI tests assert decoy URLs/arguments/env values never appear in state, choices or notices.
- [x] Test with isolated fixtures, both skins, resizing, empty and unavailable data, stale selections and failed operations. — Automated fake-CLI/fixture regression coverage includes both skins and 730×650/1000×800 resizing, empty stores, failed list refresh, stale/removed selections, essential-skill refusal, unverified/mismatched CLI outcomes; unsupported cases documented in `menumenu_hermes/README.md`.
- [ ] Record owner feedback and acceptance for HERMES-009.

## Pre-release audit corrections (RELEASE-0.3.0-A)

- [x] Corrected the four release-blocking findings from [the pre-release audit](reports/RELEASE-0.3.0-AUDIT.md): disabled-skill YAML/read-back preservation, named-session title identity and unknown-store refusal, saved-definition capacity/staged persistence, and profile-scope visibility with explicit owning-profile model/cron commands. Also fixed resume recorded working-directory handling and the resource fixture background-worker cleanup regression. See [RELEASE-0.3.0-A](reports/RELEASE-0.3.0-A.md).

## Release verification

- [x] Terminal visibility failure is dispositioned in B1; B3 completed remaining desktop visual, skin, resize, tab, dialog, responsiveness and resource checks. See [RELEASE-0.3.0-B](reports/RELEASE-0.3.0-B.md).

- [x] Review adapter isolation, configuration changes, privacy, background operations and GUI responsiveness. Review the deferred HERMES-007A findings. — B3 measured GUI responsiveness, background refreshes and resource usage; B4 investigated RSS growth (About image/widget retention fixed; per-widget Tcl/Tk 9.0.4 C-heap growth documented); B4a removed retained Designer/ChoiceActionDialog variable-trace callbacks and parent dialog references; B5 moved adapter status probes to bounded per-adapter background workers with cached snapshots/version gating (slow Hermes/VS Code p95 22–34 ms, max <37 ms equivalent runs); B5a bound VS Code commands to snapshot target identity so stale/ambiguous/replaced windows are rejected and never redirected; B5b moved external command execution to bounded per-adapter background workers with captured snapshot binding, immediate feedback, duplicate/queue limits, no retry, clean tab/shutdown handling (delayed fake endpoint p95 10.88–38.84 ms, max 56.79 ms, 0 >100 ms); C completed the adapter-isolation, configuration-integrity and privacy audit, fixed domain-scoped favorites with safe non-guessing migration, preference concurrency/malformed-file protection, profile model parser, redaction, form confirmation, startup/shutdown and adapter state locking, and resolved the deferred HERMES-007A synchronous-probe finding. C1 fixed incomplete favorite migration: unavailable inventories are now distinguished from valid empty ones, partial failures preserve legacy entries and unrelated preferences, and deferred migration retries only unavailable inventories safely. See [RELEASE-0.3.0-C](reports/RELEASE-0.3.0-C.md); 302 tests OK; owner configuration unchanged.
- [x] Run the full regression suite and exercise VS Code commands, existing personal panels, search and the packaged bridge. — Desktop checks B/B1/B2 covered Hermes launch, terminal behavior, Stop/Start Bridge, package runtime, personal panels, catalog search and multi-window/stale-target handling; full regression suite 245 tests OK.
- [ ] Test clean Linux installation and upgrade from v0.2.0 with existing preferences. Check operation without Hermes installed.
- [ ] Refresh README, screenshots, installation steps and release notes. Keep the optional-complexity principle in the public README.
- [ ] Reconcile develop and main, verify CI on the release candidate, and record final owner acceptance before tagging v0.3.0. Follow the [branch lifecycle](BRANCH_LIFECYCLE.md) after integration.
