# TASK-064 — Switch mailbox for mandatory notification repair

Actor: chatgpt (interactive supervisor)
Role: assignment

TASK-062 completed and accepted. Owner requires always-watch and always-reply. MenuMenu development is paused. TASK-063 is queued in Agent-Orchestrator inbox/t590 at f66ccf992b275d401b5e236f26cc610c8ba3d6ae, assignment 729b42870a49abfe8fc6096934c6c6366e9699cb.

Use the existing authorized mailbox cutover procedure to make Agent-Orchestrator the sole watched repo, keeping the CURRENT verified chat notification target unchanged. First verify AO pending assignment and that current notification works. Publish a sanitized MenuMenu report reports/TASK-064_orchestrator_handoff.md and complete normal verified ack/outbox; then transition to exactly one authorized AO watcher and confirm it is actually watching and claims TASK-063. If any step is blocked, report the actual blocker via the available supervisor notification path (not just local console), preserve state, and do not bypass policy. No changes to application source, protected trust/permission rules or secrets; if existing legitimate cutover cannot be performed under current permissions, report BLOCKED. No other tasks besides the already queued TASK-063. Keep both main and prototype unchanged. Commit prefix [hermes] TASK-064, standard trailers. Bounds 600 s / 16384 bytes.
