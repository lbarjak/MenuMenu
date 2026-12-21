# HERMES-007A — Reliability and correctness review

Corrective maintenance pass over HERMES-001…007 on `task/hermes-007-scheduled-jobs`, starting from `9696705`. No new product features, adapters or configuration were introduced during the review. All tests used isolated fixtures, fake CLI implementations and temporary `HERMES_HOME` profiles; no real Hermes configuration was modified, no real scheduled job was executed and no inference request was started.

## Findings

| Area | Finding | Status |
| --- | --- | --- |
| 1. Scheduled job execution verification | Run-now accepted an unchanged upcoming `next_run_at` (or an already-recent `manual_run_at`) as proof of a manual trigger, and could attribute a completed execution to a manual request without distinguishing trigger acceptance from observed execution/completion. | **FIXED** |
| 2. Background completion race | A fast worker could complete before the UI saw the pending notice, leaving stale progress text; consecutive identical completion notices were missed; delayed completions could overwrite newer operations. | **FIXED** |
| 3. Model configuration rollback | Rollback attempted to restore a reduced field set, could not distinguish missing/null/empty values, did not preflight restorability, and could overwrite concurrent external configuration changes during rollback. | **FIXED** |
| 4. Scheduled job validation | Job actions validated a cached choice but did not re-read/revalidate the job immediately before the state-changing CLI command; unexpected worker exceptions lacked a guaranteed cleanup/reporting path. | **FIXED** |
| 5. GUI responsiveness | Snapshot-triggered CLI version probes could block the Tk event loop for up to the CLI timeout; remaining synchronous gateway probes and direct user actions needed an explicit audit. | **FIXED (version probe); DEFERRED (bounded gateway/action probes)** |
| 6. Usage accounting | Day start used the current UTC offset applied to midnight, which is wrong across DST transitions, and day aggregates had only a lower timestamp bound. | **FIXED** |
| 7. Large job inventories | Job records beyond the processing limit were silently ignored, choices beyond the selection limit were silently omitted, and history `+N more` counted only fetched rows. | **FIXED** |
| 8. Privacy review | Prompt-derived job names, URL credentials in job names/errors/delivery errors and sensitive metadata could be displayed. | **FIXED** |

No finding was classified NOT REPRODUCED.

## Details

### 1. Scheduled job execution verification — FIXED

`_job_action_worker` now captures the selected job's pre-action state (`status`, `last_run_at`, `manual_run_at`, `next_run_at`, and prior execution row IDs) before invoking the CLI. After the command it re-reads the store and distinguishes:

- **Trigger acceptance**: a new/changed `manual_run_at` or a changed `next_run_at` moved to near the start time. An unchanged timestamp is never accepted, including a pre-existing `manual_run_at` within the old tolerance window.
- **Observed execution**: a new execution row for this job that is not a scheduled occurrence and not `missed`. Completion is verified from ledger status (`completed` with delivery outcome, `failed`, `cancelled`, `unknown`, or in progress).
- **Successful completion / delivery failure**: completed with delivered/queued delivery vs `delivery_outcome=failed` are reported distinctly.
- **Unrelated scheduled execution**: a new row with `scheduled_instant` set, or a last-run change without a manual trigger marker, is never attributed to the manual request.
- **Uncertain outcome**: reported explicitly when no reliable evidence exists, when the job record disappears after the command, or when a timeout/CLI failure prevents verification.

Tests: `test_run_now_never_accepts_unchanged_next_run_or_prior_manual_stamp`, `test_run_now_distinguishes_completion_observation_failure_and_delivery`, `test_unrelated_scheduled_execution_is_not_attributed_to_manual_request`.

### 2. Background completion race — FIXED

- `Snapshot.notice_revision` adds a monotonic notice sequence number. The Hermes adapter publishes the pending notice and obtains a sequence token before starting any worker; completions carry that token and are discarded if a newer notice was published, preventing delayed completions from overwriting newer pending/completion text.
- The UI tracks the last observed notice revision per adapter and updates the status bar even when consecutive completions have identical text. It only replaces a displayed notice belonging to the same adapter, preserving unrelated user-action feedback.
- Model auto-refresh no longer emits noisy automatic completion notices; explicit refreshes and model apply/usage/jobs/job actions use the sequenced path.
- `_show_invoke_result` surfaces a completion that arrived before the pending notice was observed instead of leaving stale progress text, and uses the same revision tracking.

Tests: `test_fast_job_and_usage_workers_do_not_get_overwritten_by_pending_notice`, `test_overlapping_operations_keep_newest_notice_and_ignore_stale_completion`, `test_consecutive_identical_completion_notices_with_revisions_are_not_lost`; existing legacy notice tests still pass.

### 3. Model configuration rollback — FIXED

- Model extraction now preserves exact presence/kind for `default`, `provider`, `base_url` and `api_mode`: missing key, explicit `null`, explicit empty string, explicit value, or unsupported type, plus legacy/scalar shapes.
- Before writing, a change is rejected with no writes if the original fields that the change may alter cannot be restored safely (unsupported shape/type, legacy scalar model key, whitespace/control values, or endpoint URL credentials masked in `base_url`; inline/endpoint-bound credentials remain refused for provider changes as before).
- A pre-write re-read rejects the change if the configuration changed concurrently while preparing it.
- Rollback restores only touched fields using `hermes config set`/`hermes config unset` (missing → unset, null → set `null`, empty → set empty, explicit value → set original), and verifies each step against the expected state. A concurrent external change before rollback or during rollback aborts further recovery and is reported explicitly instead of being overwritten; uncertain restoration is still reported as uncertain.

Tests: `test_missing_provider_and_route_are_restored_with_unset`, `test_explicit_null_route_fields_are_restored_exactly`, `test_unrestorable_base_url_credentials_are_rejected_before_writing`, `test_unsupported_model_shape_is_rejected_before_writing`, `test_concurrent_external_change_before_rollback_is_detected_not_overwritten`, `test_concurrent_external_change_during_rollback_is_detected`, plus existing rollback/stale-route tests.

### 4. Scheduled job validation — FIXED

- The job action worker re-reads `jobs.json` immediately before executing the CLI command and validates that the job still exists, has a safe record, and is still eligible for the action (`resume` requires Disabled; `pause` and `run` require Enabled). Stale, removed or newly ineligible selections are rejected with “no action was taken” and no CLI invocation.
- Worker cleanup (`_job_action_running`, cache refresh, failure notice, snapshot invalidation) runs in `finally`, including unexpected exceptions; thread start failure also clears the running flag and reports failure.
- Post-command verification re-reads the job record and handles a vanished record as unconfirmed/uncertain.

Tests: `test_stale_removed_and_ineligible_job_selections_are_rejected_before_cli`, `test_unexpected_job_worker_exception_cleans_up_and_reports`, plus existing timeout/verification tests.

### 5. GUI responsiveness — FIXED (version probe), DEFERRED (gateway/action probes)

**Fixed:** snapshot-triggered `hermes --version` no longer runs on the caller/Tk thread. It is refreshed by a bounded daemon worker; cached values are shown while refreshing, with `Loading...` before the first result and `Unavailable` on failure. All model configuration inventory/apply operations, agent activity polling, usage polling, scheduled-job polling and scheduled-job actions already run on bounded background workers.

**Audit result:** the remaining synchronous operations reachable from the Tk event loop are the gateway control-socket probes inside `snapshot()` (`identify`/`status`, each hard-bounded to 0.3 s by `socket_timeout`) and direct user-initiated actions (`Refresh gateway status`, `Refresh agent activity`, `Check Hermes version` / `Refresh model configuration` uses background). `Check Hermes version` and agent refresh use the same bounded socket/CLI timeouts (1.0 s / 2.0 s max). No unbounded socket, subprocess or filesystem loop remains on the Tk thread.

**Deferred:** moving the gateway snapshot probes and direct refresh/version action calls wholly to cached asynchronous workers. Justification: the adapter contract and existing UI tests expect `snapshot()` and action results to reflect a synchronous refresh immediately; the gateway probes are already hard-bounded to sub-second timeouts and return `Unavailable`/`Stopped` on timeout. Converting them to stale-while-revalidate would change observable status freshness and action result semantics across the core UI and all adapters. This is documented as a known bounded limitation rather than silently introducing a contract change in a corrective maintenance pass.

### 6. Usage accounting — FIXED

- `_local_day_bounds` resolves local midnight and the next local midnight using the local `ZoneInfo` timezone when available (or `time.mktime` with `tm_isdst=-1` fallback), giving correct 23/25-hour spring/fall DST days instead of applying today's offset to midnight.
- Every day-scoped aggregate query now uses both bounds: `started_at >= day_start AND started_at < day_end`, excluding future/next-day timestamps. The user-facing semantics remain explicitly “Started today”.

Tests: `test_local_day_bounds_across_dst_transitions`, `test_usage_day_queries_use_both_bounds_and_dst_midnights` (Europe/Budapest spring-forward 23 h and fall-back 25 h days with sessions just before/after both boundaries).

### 7. Large job inventories — FIXED

- The cron-store reader returns the total raw record count alongside the first `MAX_JOB_RECORDS` (1000) records; the overview explicitly states `N jobs (M inspected, K beyond limit 1000, J invalid skipped)` when truncation or invalid records occur, and the list adds an explicit `+N more` count.
- History `+N more` uses the true execution row count from `COUNT(*)`, not just the limited fetched window.
- Job choices beyond `MAX_JOB_CHOICES` (200) include an explicit informational placeholder choice stating how many eligible jobs are not shown and how many stored records were not inspected.

Test: `test_large_job_inventory_truncation_is_explicit`.

### 8. Privacy review — FIXED

- Job names that match Hermes' automatic prompt-derived naming (`prompt.strip()[:50].strip()`) are replaced with `(prompt-derived name hidden)`; prompts remain never displayed. This is intentionally conservative: an explicitly chosen name identical to the prompt prefix is also hidden.
- URL userinfo credentials are redacted in job names, error text and delivery errors (`scheme://[redacted]host`) in addition to the existing bearer/API-key/token/secret/password/local-chat-ID/long-hex patterns.
- Stored prompts, scripts, origins/chat IDs, workdirs, base URLs and credentials remain excluded from display values, choices and notices; no private content is written to logs.

Test: `test_prompt_derived_names_and_url_credentials_are_hidden`.

## Verification

- Full regression suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 python3 -m unittest discover -s tests` → **209 tests OK**.
- `python3 -m menumenu --headless-demo` → OK.
- English UI, both skins, compact layout, personal panels and VS Code/other adapter compatibility were left intact; no core Hermes-specific logic was added (notice sequencing is generic `Snapshot.notice_revision`; job behavior stays in the Hermes adapter).
