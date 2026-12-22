# RELEASE-0.3.0-C — Adapter isolation, configuration integrity and privacy audit

Baseline: `task/hermes-009-skills-tools-mcp` at `4bd392e`. This audit used isolated fixtures, disposable temporary profiles/preferences and fake CLI/socket endpoints only. No owner configuration, real sessions, scheduled jobs, external services or inference requests were touched; the owner `~/.hermes/config.yaml` hash was verified unchanged before and after. No merge, tag or phase D work was started.

## 1. Confirmed defects and corrections

| Area | Confirmed defect | Disposition |
| --- | --- | --- |
| Favorites isolation | Favorite choices were stored per adapter only. Saved models appeared in scheduled-job choices and saved jobs appeared in favorite-model choices. | **FIXED** — adapter-neutral domain scoping plus safe migration (details below). |
| Favorites migration | Overflowed migrated entries could be hidden by the 100-entry load cap and later dropped; archived entries triggered repeated rescans of every choice action on the Tk thread; malformed sibling domain data was dropped during rewrite; invalid fallback action IDs could raise `ValueError`; the reserved `_legacy` name was not rejected as a domain; favorite metadata preserved control/bidi characters. | **FIXED** — archiving, per-window migration attempt, archived-only skip, preservation of unknown sibling fields, hashed safe fallback domain, reserved-name rejection and printable-character sanitization; regression tests added. |
| Incomplete favorite migration (C1) | A `choices()` exception/timeout was treated as a valid empty domain inventory, so a legacy identifier offered by one available domain was migrated there even though another domain's inventory was unavailable; the failed migration attempt was also recorded as complete for the window. | **FIXED** — inventories are tri-state (available collection, including a valid empty collection, versus unavailable); any unavailable domain makes migration defer without rewriting legacy entries or unrelated preferences; successful domain/action inventories are cached while only unavailable actions are retried; deferred legacy remains eligible for a later safe migration attempt. Regression tests cover partial/multi-action failures, recovery to ambiguous or unique destinations, valid empty inventories and cache behavior. |
| Real adapter inventory availability (C2) | Hermes `choices()` returned `()` both when an inventory was unavailable/loading/truncated and when it was genuinely empty, so C1 could still treat unavailable Hermes domains (for example `_tool_choices()` in its unavailable branch) as valid empty and migrate to the wrong domain. | **FIXED** — added adapter-neutral `ChoiceInventory(choices, available, complete)` and optional `Adapter.choice_inventory()`; Hermes implements it for every favorite domain (models, scheduled jobs, sessions, skills, tools, MCP, profiles), treating loading/unavailable/malformed/truncated inventories conservatively while `choices()` normal dialog behavior is unchanged. Core migration queries the availability-aware contract without caching unavailable states as empty and rechecks state transitions on deferred retries. Regression tests use actual Hermes adapter states, workers and resource parsing for delayed loading, unavailable, valid-empty, truncated and recovery transitions. |
| Preferences integrity | Read-modify-write preference updates (skin/tab mode, favorites, saved forms) had no serialization, so concurrent saves could drop another update; malformed or oversized preferences were silently replaced by a partial file; `save_preference` lacked the preferences size cap. | **FIXED** — serialized in-process preference writes, strict read-for-update validation (no silent overwrite of malformed/oversized files), and size cap enforcement. |
| Model startup cleanup | If starting the model-apply worker thread failed, `_apply_running` stayed set and later model choices were permanently refused with “A model change is already in progress.” | **FIXED** — failed start resets the running/thread state, publishes a bounded failure notice and returns a failure result; regression test added. |
| Form confirmation | `Action.confirm_text` was honored for choice actions but ignored for form actions, despite the adapter contract documenting it for both. | **FIXED** — non-empty form confirmation text now shows a confirmation before execution; declining launches nothing. |
| Privacy redaction | Scheduled-job name/error redaction missed labelled parameters such as `access_token=...`/`refresh_token=...`, `Authorization: Basic ...`, GitHub `ghp_`/`github_pat_`, AWS `AKIA`, Slack `xoxb_`, Google `AIza`, Telegram bot URLs, Discord/Slack webhooks and JWTs. | **FIXED** — broader bounded redaction patterns; regression test covers all shapes and verifies the secret is absent while `[redacted]` remains. |
| Profile model reader | The profile `config.yaml` model reader matched `default`/`provider` at any indentation inside the `model:` block, so nested keys such as `model.routing.default` could overwrite the displayed configured model/provider. | **FIXED** — only direct children of the top-level `model` mapping are accepted; nested or irregular structures are ignored/`Unavailable`; regression test added. |
| Background shutdown | `PanelWindow.shutdown()` stopped command and status workers but did not join optional adapter background workers (for example Hermes model apply, resource toggles, job actions and terminal launch threads). | **FIXED** — shutdown invokes an optional adapter-neutral `wait_for_background_workers(timeout)` hook with one shared 5 s deadline; regression test verifies a blocked adapter worker is joined before shutdown returns. |
| Adapter cache races | Hermes `snapshot()` and command methods could update shared cache fields concurrently from status and command workers; Simulator state had the same unprotected pattern. | **FIXED** — Hermes synchronizes `snapshot`, `invoke`, `invoke_choice` and `invoke_form` with an adapter `RLock`; Simulator protects state/snapshot/invoke with an `RLock`. Regression test verifies Hermes snapshot and command cache updates serialize. |

## 2. Favorite-choice isolation and migration

### Root cause and fix

Favorite metadata was previously stored as `favorite_choices[adapter_id]`, so unrelated choice domains of one adapter shared one list. `Action` now carries adapter-neutral `favorite_domain: str = ""`; storage is keyed by `favorite_choices[adapter_id][domain]`. When `favorite_domain` is empty, the UI uses the action ID as the domain, so unrelated choice actions stay isolated unless an adapter explicitly declares sharing. Invalid fallback action IDs are mapped to a deterministic safe `action-<16 hex>` domain; `_legacy` is never accepted as a domain.

Hermes domains in `menumenu_hermes/commands.json`:

| Domain | Hermes choice actions |
| --- | --- |
| `models` | `hermes.chooseDefaultModel`, `hermes.chooseFavoriteModel` (shared) |
| `scheduled-jobs` | `hermes.enableScheduledJob`, `hermes.disableScheduledJob`, `hermes.runScheduledJobNow` |
| `sessions` | `hermes.selectSession`, `hermes.resumeSession` |
| `profiles` | `hermes.selectProfile` |
| `skills` | `hermes.selectSkill`, `hermes.enableSkill`, `hermes.disableSkill` |
| `tools` | `hermes.selectTool`, `hermes.enableTool`, `hermes.disableTool` |
| `mcp-servers` | `hermes.selectMcpServer`, `hermes.enableMcpServer`, `hermes.disableMcpServer` |

The manifest loader validates `favorite_domain` type/length/characters and rejects it on non-choice actions. The UI migrates legacy adapter-level lists before loading domain favorites and saves only the current domain, preserving other domains and unrelated preferences. Shared domain actions (Choose Model and Use Favorite Model) display the same favorites.

### Safe migration rules

- A legacy adapter-level list is migrated only when destination is unambiguous: all current domain inventories must be available, and then either the adapter has exactly one favorite domain or the entry ID is offered by exactly one domain. A valid empty collection is available evidence of absence; `None`, an exception, a malformed result or any failed action in a multi-action domain makes the inventory unavailable. While any inventory is unavailable, migration performs no rewrite and preserves the exact legacy entries and unrelated preferences for a later safe attempt.
- An ambiguous entry (offered by multiple domains or none once inventories are complete) is preserved unchanged in the adapter's private `_legacy` archive and is never guessed into a domain.
- Existing domain favorites are never removed; duplicate IDs are not duplicated; overflow beyond the 100-entry bound is archived in `_legacy` rather than silently truncated.
- Unknown/malformed sibling fields in a migrated preferences map are preserved; migration rewrites atomically and is idempotent.
- Deferred legacy entries remain eligible for a later safe migration attempt (including after saving an explicit domain favorite, which moves unresolved entries to `_legacy`). Successful domain/action inventories are cached for the window and only unavailable actions are retried on a later dialog; once migration completes, the adapter is marked done for the window and archived entries are not rescanned on every dialog opening. A first migration scan is a one-time local preference upgrade; adapters with slow `choices()` could delay that first dialog (documented limitation).
- Favorite text (ID/label/detail/group) strips non-printable/control/bidi characters on both save and load.

### Profile isolation and stale favorites review

Favorites remain MenuMenu presentation preferences, not adapter configuration, permissions or profile state. They cannot change the active profile or persist adapter configuration. Profile-scoped Hermes actions revalidate the selected ID against fresh current-profile data before changing jobs/resources/sessions; profile selection is inspection-only. Model choices intentionally allow saved provider/model metadata when an adapter inventory is temporarily empty (quick-access favorites); the pair is syntax-validated, the confirmation shows the target and persistent-default scope, and the model change targets the explicit owning profile. A stale favorite is therefore a selectable user preference, not an authorization bypass; adapters reject stale/removed job, resource, profile and session choices without acting.

## 3. Adapter isolation

| Check | Result | Evidence |
| --- | --- | --- |
| Per-adapter state, commands and results | PASS | Simulator, Hermes and VS Code have distinct `Application`/`Runtime` instances, snapshot caches, notice maps, status workers and command workers (`menumenu/ui.py`, `menumenu/status.py`, `menumenu/commands.py`); command outcomes carry `adapter_id` and drain per adapter. Duplicate adapter IDs are rejected at composition. |
| Cross-adapter action ID collisions | PASS | `Runtime.display_from_snapshot()` rejects panel/adapter mismatch and disables invocation; new audit test uses identical control/action `start` IDs on two adapters and verifies only the matching adapter is called. |
| Preferences isolation | PASS | Favorites are now keyed by adapter + domain; saved forms by adapter + action; skins/tab mode remain user-level MenuMenu preferences. Invalid/unknown domains are isolated or rejected. |
| Target isolation | PASS | VS Code uses owner-only runtime sockets, bounded discovery, target identity in snapshots and `invoke_bound()` fresh-target revalidation; ambiguity/stale targets reject without sending an invoke. Hermes uses explicit owning `-p` profile, guarded local files/sockets and fixed argv; Simulator is in-process only. |
| Callback isolation | PASS | Personal/catalog widgets bind closures scoped to their panel/tab key and adapter; tab closure drops only its views; catalog detail tabs are namespaced by adapter. |
| Unavailable adapter operation | PASS | Initial snapshots are disconnected with no enabled actions; adapters returning disconnected/errors keep controls visible but disabled and do not affect other adapters; audit test verifies unavailable adapter rejection without touching the other adapter. |
| Cross-adapter sharing defects | NONE FOUND | No confirmed cross-adapter state, command, preference, target, callback or result sharing remains after the favorite-domain fix. |

## 4. Configuration integrity

| Change area | Result | Evidence / notes |
| --- | --- | --- |
| Model and provider selection | PASS with fixed startup defect | Reads current model block, refuses endpoint-bound credentials/unsafe shapes, re-reads before writes, verifies provider/default/route after each step, rolls back only touched fields with verification, distinguishes concurrent external changes and uncertain recovery. Fixed failed-thread-start cleanup. Stale model favorite behavior is documented above. |
| Profiles | PASS with limitation | Profile selection is inspection-only; new-session profile is revalidated against fresh profile store and launches with explicit `-p`; persistent profile/active_profile is not changed. Duplicate-launch guard depends on tracked launcher/process lifetime or active registry; a launcher that forks and exits before the session becomes active can open a small race window (unchanged interaction model, documented). |
| Scheduled jobs | PASS | Choice ID eligibility validated before queueing; worker re-reads raw store and revalidates existence/eligibility immediately before fixed `cron resume|pause|run`; pre-action state and post-action read-back classify trigger, execution, delivery failure, unrelated scheduled run and uncertain outcome; cleanup runs in `finally`. |
| Skills | PASS | Confirms profile/scope, revalidates whole `skills.disabled` list immediately before fixed config write, preserves unrelated entries, reads back exact expected set and reports conflicts/verification outcomes. |
| Tools and MCP | PASS with observation | Confirms profile/scope, revalidates freshly loaded list before fixed CLI toggle and verifies read-back; unlike skills there is no second pre-write conflict recheck/rollback between the fresh read and CLI write. Concurrent edits in that narrow window could be overwritten; not changed in this audit (documented limitation). |
| Saved projects | PASS with observation | Saved definitions are MenuMenu preferences only, bounded/sanitized, staged in FormDialog and published after successful atomic storage write; secret-looking field keys are rejected. Existing save behavior filters invalid staged entries rather than reporting each one; the dialog assumes callback success. Delete removes only the MenuMenu definition after confirmation. |
| Session launch | PASS with fixed confirmation gap | Form validates required fields, existing/accessible working directory, live profile, model override syntax and sanitized session title; launches fixed argv arrays through a supported terminal without a shell, explicit `-p`, and never changes persistent defaults. Empty `confirm_text` keeps the explicit form Submit action; non-empty confirmation text is now honored and declining launches nothing. |
| Preferences persistence | PASS after fixes | Requests are serialized in process; writes use same-directory temp file + fsync + `os.replace`; malformed/oversized existing files are not silently replaced; remaining durability observation: parent directory is not fsynced after replace and new files have 0600 mode. Cross-process concurrent MenuMenu instances are not file-locked; atomic replacement still prevents torn files. |

## 5. Privacy

| Inspected surface | Result | Evidence / observations |
| --- | --- | --- |
| Preferences | PASS after fixes | Preferences are bounded/sanitized; favorites strip control/bidi characters; saved forms reject secret-looking keys and are bounded; malformed/oversized files are not overwritten. Saved project definitions intentionally persist user-entered directory paths and optional session names (not credentials) and are not quoted in this report. |
| Status messages and notices | PASS | Adapter notices are bounded/redacted; job errors/names/URL credentials pass through the expanded redaction; UI status shows adapter messages only. Probe errors are stored in memory only and not displayed. |
| Exceptions and dialogs | PASS | Worker exceptions become fixed generic notices; UI dialogs use fixed document/taxonomy messages or local paths, not credential values. |
| Logs and subprocess output | PASS with observation | No application logging of credentials/config/session content; fixed argv with `shell=False`, bounded pipes, stderr never displayed; VS Code extension console logs only local error messages (no session/config data). |
| Temporary files | PASS | Storage/taxonomy/theme temp files use same-directory private `NamedTemporaryFile` and clean up on success/failure; no credentials or session content written. |
| Reports and documentation | PASS with observation | New audit report contains no owner paths, tokens, session IDs, titles or prompt content. Historical B/B2 reports contain isolated test process IDs and short endpoint suffixes as evidence; no credentials/prompts/session content were found, left unchanged to preserve evidence. |
| Hermes job redaction | PASS after fix | Expanded synthetic-token regression covers labelled token params, Basic/Bearer authorization, common provider token shapes, webhooks and JWTs; snapshot/choices/notices contain `[redacted]` and not the secret. |
| Hermes profile model reader | PASS after fix | Nested YAML keys cannot override top-level model/provider; ambiguous/irregular indentation reports `Unavailable`. |
| Session/conversation content | PASS | Session queries whitelist aggregate numeric fields and short hashed refs; titles/prompts/messages/chat IDs are not displayed or persisted; MCP/tools/skills skip URLs, env, arguments, command output and credentials. |

Remaining privacy observations: saved project form definitions contain user-chosen local paths by design; VS Code bridge console error logging is diagnostic-only; usage/activity session model/provider strings use `_clean_text` rather than `_safe_cli_text` (validated short tokens; no credentials observed).

## 6. Background operation

| Check | Result | Evidence |
| --- | --- | --- |
| B5 status workers | PASS | One bounded worker per adapter, one in-flight probe, coalesced latest-version requests, single result slot, version/sequence stale rejection; cached snapshots on Tk thread; slow Hermes/VS Code p95 22–34 ms, max <37 ms in B5 equivalent runs. |
| B5a target binding | PASS | UI-authorized snapshot target identity is captured and revalidated in `invoke_bound()` before execution; changed/ambiguous/replaced targets reject with zero invoke requests to B; tests cover UI race and in-flight probe. |
| B5b command execution | PASS | One lazily started serial command worker per adapter, bounded outstanding capacity 8, duplicate-key rejection, no automatic retry, main-thread result drain, immediate `Executing ...` feedback/disabled control, choice/form dialogs remain main-thread; delayed fake endpoint measurements p95 10.88–38.84 ms, max 56.79 ms, 0 samples >100 ms, one execution per click. |
| Worker interaction and cache races | PASS after fix | Status and command workers are separate bounded resources; Hermes and Simulator state updates now serialize with adapter locks; shutdown stops command workers, status workers and joins optional adapter background workers within a bounded deadline. |
| Duplicate actions / retries | PASS | Command executor and UI pending map reject duplicates; failed/errored commands are executed once; Hermes model/resource/job/resume operations have their own in-flight guards and cleanup. |
| Stale results and tab closure | PASS | Version/sequence checks reject stale snapshot results; late command results after tab close update status/cache without touching closed widgets; archived favorite legacy entries are not rescanned on each dialog. |
| Resource cleanup | PASS | Existing B5b/Tk lifecycle tests verify bounded threads/fds and clean shutdown; new shutdown test verifies optional adapter worker join; no regression in full suite. |

Remaining background limitation: first legacy favorite migration performs one local choice-inventory scan on the Tk thread when old adapter-level favorites exist; archived entries are not rescanned. Direct synchronous adapter APIs and `perform_invoke()` remain available for non-UI callers and are still blocking by design.

## 7. HERMES-007A deferred findings — final disposition

| 007A finding | Final disposition |
| --- | --- |
| 1. Scheduled job execution verification | FIXED (unchanged; regression tests pass). |
| 2. Background completion race | FIXED (notice revision/sequencing unchanged; tests pass). |
| 3. Model configuration rollback | FIXED (exact field-kind restoration, concurrency detection, verified rollback; tests pass). |
| 4. Scheduled job validation | FIXED (re-read/revalidate before CLI and worker cleanup; tests pass). |
| 5. GUI responsiveness — deferred bounded gateway/action probes | **RESOLVED** — B5 moved gateway `snapshot()` probes to bounded status workers; B5b moved `hermes.refreshStatus`, `hermes.refreshActivity` and version-check action execution to bounded command workers. The B5a synchronous `invoke_bound()` lock wait now occurs in the command worker for the UI path. No remaining deferred Tk-thread socket/subprocess probe path is required for the UI; direct synchronous adapter calls remain documented non-UI API behavior. |
| 6. Usage accounting | FIXED (DST-safe dual-bound queries; tests pass). |
| 7. Large job inventories | FIXED (explicit truncation/invalid counts and choices notice; tests pass). |
| 8. Privacy review | FIXED and extended in C (expanded redaction patterns and nested profile model parser regression tests). |

## 8. C1 follow-up — Incomplete favorite migration

Independent reproduction confirmed that `PanelWindow._migrate_legacy_favorites()` caught `choices()` failures and passed the affected domain as an empty set to `migrate_legacy_favorite_choices()`. With a legacy favorite `work` offered by both `profiles` and `tools`, a `TimeoutError` from the tools inventory therefore made `profiles` look like the unique owner and migrated `work` incorrectly. The failure was also absorbed by the per-window attempted marker.

C1 fixes this at both layers:

- `migrate_legacy_favorite_choices()` now treats a collection (including an empty set/list/tuple) as a complete inventory and `None` or any malformed value as unavailable. If any current domain inventory is unavailable, it performs no rewrite and returns `complete: False`, `pending` IDs and the unavailable domain names; raw legacy lists, `_legacy` archives, existing domain favorites and unrelated preferences remain byte-for-byte unchanged. Result dictionaries also include `pending`, `unavailable` and `complete` for safe callers/tests.
- `PanelWindow` collects complete domain inventories only when every choice action in the domain returns a valid list/tuple. A failed action marks that whole domain unavailable. Successful per-action and per-domain inventories are cached for the window; unavailable actions are retried on the next dialog without rescanning successful inventories. The adapter is marked migration-complete only after a complete migration, so deferred legacy remains eligible for a later safe attempt (including unresolved `_legacy` entries created when a domain favorite is saved while migration is deferred).
- Regression coverage in `tests/test_favorites.py`: unavailable inventory preserves exact preferences and existing domain favorites; valid empty inventories migrate uniquely; partial failure followed by ambiguous recovery archives instead of guessing; recovery to a valid empty tools inventory migrates to profiles; a single failed action inside a multi-action domain defers migration; successful inventories are cached and only failed actions retried; completed migration does not rescan on later dialogs.

## 9. C2 follow-up — Real adapter inventory availability

Hermes `choices()` preserved the normal dialog contract by returning `()` for an unavailable, loading or truncated inventory as well as for a genuinely empty one. C1 only saw exceptions/malformed results as unavailable, so an actual Hermes unavailable branch (notably `_tool_choices()` when not loaded or unavailable) was again treated as evidence of absence during migration.

C2 closes the adapter/core boundary gap:

- `menumenu.adapter.ChoiceInventory` carries `choices`, `available` and `complete`; `Adapter.choice_inventory(action_id)` is an optional adapter-neutral inventory query. Existing adapters continue with `choices()` unchanged for normal dialogs; migration falls back to `choices()` for adapters that do not implement the new method.
- Hermes implements `choice_inventory()` for every favorite domain: models (`chooseDefaultModel`/`chooseFavoriteModel`), scheduled jobs (`enable`/`disable`/`run`), sessions (`select`/`resume`), profiles, skills, tools and MCP servers. Loading, unavailable, malformed, disabled-list-unknown, in-flight resource actions and truncated/capped inventories return `available=False` or `complete=False`; a successful empty collection returns both flags true. The ignored `__truncated__` markers and internal resource/row caps are reported as incomplete.
- Core migration treats an inventory as usable evidence only when both flags are true. It does not cache unavailable or incomplete inventories as successful empty results, rechecks availability on deferred retries, and preserves `choices()` normal-dialog output (including cached choices during loading and truncation markers).
- Tests cover actual Hermes adapter state transitions: delayed initialization/unavailable state for all 17 choice actions; actual tools parser state transitions between loading, unavailable, valid empty, truncated and recovered inventories; profiles worker loading; model cache availability and malformed/missing files; skills/tools/MCP truncation and unknown-state flags; sessions/jobs loading and truncation; and a UI migration using the real Hermes adapter where an unavailable tools inventory preserves the legacy favorite until recovery makes `work` ambiguous and archives it.

## 10. Verification

- Full regression suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — **306 tests OK**.
- Headless smoke: `python3 -m menumenu --headless-demo` — OK.
- New regression coverage: `tests/test_favorites.py` (domain isolation, safe migration, unavailable/valid-empty inventory distinction, partial-failure preservation and recovery, overflow/archive, control-character sanitization, fallback domains, shared model domain, caching and archived skip, plus C2 Hermes `ChoiceInventory` availability/loading/truncation/recovery and real-adapter migration coverage) and `tests/test_release_audit.py` (privacy redaction/profile parser, preference locking/malformed/size handling, form confirmation, adapter shutdown worker join, Hermes snapshot/command serialization, isolated adapters unavailable/mismatch).
- Owner configuration hash unchanged; no real Hermes/VSCode/Simulator state or external service was modified. MenuMenu was relaunched for owner testing after the final push.
- Commit, push and GitHub CI verification are recorded in the final handoff on `task/hermes-009-skills-tools-mcp`; no merge, tag or phase D started.
