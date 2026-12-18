# TASK-064 — Switch mailbox for mandatory notification repair

**Status: PASS for the pre-switch verification and handoff preparation.** Per the task order,
this report is published, verified-acked and notification-delivered before the mailbox
transition; the post-ack Agent-Orchestrator watcher transition follows this report.

## 1. Pre-switch verification of the Agent-Orchestrator mailbox

- Agent-Orchestrator `inbox/t590` verified at
  **`f66ccf992b275d401b5e236f26cc610c8ba3d6ae`**, with one pending assignment:
  `TASK-063`, repository `Agent-Orchestrator`, ref `task/063-always-notify`, path
  `tasks/TASK-063.md`, assignment commit
  **`729b42870a49abfe8fc6096934c6c6366e9699cb`**, content SHA-256
  `91d9df26144e4e6010a7b81cbaa33fe34576d6af61e1ab71a2f8bc4629a2b2be`.
- The approval binding is `appr-20261218-task-063`, owner decision
  “Owner repeatedly requires always-watch and always-reply and authorized continuation.”,
  scope limited to offline notification/watcher defect fix, tests and report; approved
  effects are `analysis_readonly`, `host_build`, `project_source_edit`, `report_push`; bounds
  1200 s / 16 KiB. The manifest schema, approval fields, effects ordering and timestamps are
  consistent; no policy or trust edit is needed for the pending handoff.
- The preserved Agent-Orchestrator watcher state is stopped with its ledger intact, and its
  existing authorized policy is armed for repository `Agent-Orchestrator` with the fixed
  trusted remote and allow-list (`Agent-Orchestrator`, `Le_1_Pro`, `MenuMenu`). Existing
  MenuMenu state, logs, policy and ledger are preserved untouched.

## 2. Current notification target

- The **current verified chat notification target is kept unchanged**: no rebind, URL change,
  title change or other binding edit was performed. Read-only preflight against the current
  binding and currently open designated conversation passed all non-focus gates: one Chrome
  window, one tab, target document and address-bar agreement, no dialog/modal, one ready and
  empty composer, not generating, owner idle. No raw target URL, title or chat content is
  recorded here.
- The normal verified-ack/outbox delivery of this TASK-064 result is the live confirmation of
  the current notification path before switching mailboxes.

## 3. Handoff and post-ack transition

- No application source, protected trust/permission rule, secret, MenuMenu policy, MenuMenu
  watcher state or Agent-Orchestrator source was changed in this task. MenuMenu `main` and
  `feature/core-prototype` remain unchanged.
- After this report is verified-acked and its outbox notification is delivered, exactly one
  authorized continuous Agent-Orchestrator watcher will be started using the preserved
  Agent-Orchestrator state and policy and the unchanged current notification binding. It will
  be verified to be actually watching and to claim the already queued `TASK-063` assignment.
  MenuMenu becomes the preserved, non-watched state; no inbox branch is edited manually and no
  policy bypass is used. If the transition is blocked, the actual blocker is reported through
  the available supervisor notification path and existing state is preserved.
