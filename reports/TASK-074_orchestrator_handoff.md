# TASK-074 — Return supervision to Agent-Orchestrator

**Status: PASS (pre-cutover verification and cutover authorization complete).** This report is
published on the pinned assignment branch `task/074-orchestrator-handoff`; the subsequent local
cutover starts the preserved Agent-Orchestrator watcher and re-targets the independent monitor.

## Assignment and scope

- **Pinned assignment commit:** `4775f0e044867883eb289c7af845630deb6862f2` on
  `task/074-orchestrator-handoff` (task file `tasks/TASK-074.md`, content SHA-256
  `3ac311a2374793a9b3c184bf9dbb9927f484b8bfd2e8b0049a4b03b435cf2224`).
- **Approval:** `appr-20261219-task-074`, approved effects `analysis_readonly`, `host_build`,
  `report_push`; scope: existing authorized mailbox handoff to Agent-Orchestrator, verified
  report/ack, no trust/permission or app source edits. Bounds: 600 s / 16384 bytes.
- **No source changes** were made in either project; protected permissions, trust, allowlists,
  secrets, bindings and notification outbox records were preserved.

## Pre-cutover verification (read-only, actual measurements)

1. **Current mailbox (MenuMenu):** job TASK-074 was claimed once (`handoff_claimed` ledger
   record, digest `7cc145c9876a…`, run `handoff-TASK-074-7cc145c9876a`); the watcher exited
   normally after handing off the job. The MenuMenu ledger/observed state, private policy and
   notification records were preserved untouched; no second claim was created.
2. **Target mailbox (Agent-Orchestrator):**
   - Preserved state directory and private delegation policy are present and owner-only;
     policy SHA-256 `a028afca3a8c709a399ffdd6a5e18f8f8fb21c31869d882d2033c1cae7dc62f1`,
     `armed: true`, repository `Agent-Orchestrator`, trusted remote
     `git@github.com:lbarjak/Agent-Orchestrator.git`, unchanged classes/effects/caps. No
     policy, ledger, observed-tip or notification record was reset, rewritten or migrated.
   - Remote `inbox/t590` tip `1973d3a969eed7d60b72b84a81c18085927c8d4f` carries exactly one
     pending item, **TASK-073** on `task/073-watcher-health` at commit
     `74a98c8615edd1c159ca71c850580a77b0fc0f86`, content SHA-256
     `efc7e30ee87a0b5cd943be5a8a9d26967c6b28c1d7452fdd86e14b80c78cc9f4`, approval
     `appr-20261219-task-073`, bounds 1200 s / 16384 bytes, expires `2026-12-19T12:09:04Z`.
     `manifest-preflight` returned `{"ok": true, "problems": []}`. Its scope is offline monitor
     health/lifecycle source, tests and docs with read-only runtime observations; no installed
     skill/policy/trust/runtime edits or deployment.
   - The preserved AO observed tip (`9fa3acdd…`) predates the newly queued inbox commit,
     while AO has remained idle since TASK-067. No AO watcher was running and no competing
     watcher existed; starting the preserved AO watcher will fetch the exact pending TASK-073
     once, without touching MenuMenu state.
3. **Notification target:** the existing private binding is a regular owner-owned 0600 file
   with the documented schema and a valid `https://chatgpt.com/` target. Its opaque
   fingerprint matches 11 existing outbox records, including the 3 preserved `pending_gate`
   records (TASK-070, TASK-071, TASK-072). No new conversation URL was guessed, no binding
   was changed, and no outstanding outbox record was redirected or requeued.
4. **Independent monitor:** the user-level `hermes-watch-monitor.timer` is active. Its service
   currently targets the MenuMenu mailbox state directory, so cutover will change only that
   service's `--state-dir` to the preserved Agent-Orchestrator mailbox state directory, reload
   the user unit, and verify the timer/service remain active and report the AO mailbox state.
   No installed-skill code, policy, trust or binding is modified.

## Post-report cutover sequence (authorized)

- Keep exactly zero competing watchers: the MenuMenu watcher exited after its one-shot handoff.
- Start **exactly one** Agent-Orchestrator continuous watcher using preserved state
  `~/.inbox-handoff-001`, preserved `watch-delegation-policy.json`, the AO repository/remote and
  the supported Hermes completion-wake launch options (`pty=true`, `notify=true`, clean
  environment), so a claim exits normally with a gateway wake notification rather than a silent
  unattended exit.
- Have the independent monitor service target `~/.inbox-handoff-001`; reload and verify
  `hermes-watch-monitor.timer`/service `active`, service health visibility and no binding/outbox
  mutation.
- Verify the AO watcher performs the expected one-shot claim of TASK-073 (ledger claim and
  0600 job file, no duplicate claim, no MenuMenu state change) and delivers the completion-wake
  handoff; preserve all mailboxes' ledgers, policies, alerts and pending notification records.

## Limits

This task performs the authorized mailbox cutover only; it does not execute TASK-073, modify
application source, change trust/permission/allowlist or secret material, install/upgrade
skills, or restart old tasks. Pending notification records remain subject to their existing
focus-safe gates and are never bypassed. The report commit is verified by the normal task ack
and durable supervisor outbox flow; no next task is started automatically beyond the queued
TASK-073 handoff delivered by the authorized watcher.
