# TASK-061 — MenuMenu development baseline

Actor: chatgpt (interactive supervisor)
Role: assignment

Establish the actual project baseline for continuing MenuMenu development, not an infrastructure smoke test. The verified GitHub prototype is feature/core-prototype at f4595468d2a48572bcbe753b842718308e4fc0e4; main is introductory documentation only. Keep both refs unchanged.

1. Inspect the existing local MenuMenu checkout (if present): branch, HEAD, clean/dirty status, divergence from origin and any unpushed work. Preserve all local changes; do not reset, stash, clean, merge, or overwrite them. Use a separate temporary checkout of the pinned prototype if required. Read its README, architecture, workspace and VS Code integration documentation.
2. Run the existing standard-library headless demo and unit tests on the pinned source with an isolated temporary XDG config/runtime directory. Run existing graphical tests under Xvfb only if already installed and practical. Report actual pass, failure and skip counts, missing prerequisites and relevant regression findings; no package installation, real VS Code instance manipulation, privileged commands or external service. If a command cannot safely run, report that rather than claiming success.
3. Identify the next small concrete implementation step for the VS Code integration and the independent core/panel editor, including the current command catalog, bridge lifecycle and capability discovery limits; prioritize actual working functionality over infrastructure changes. Distinguish observed facts from suggestions. No source modifications in this task.
4. Publish one sanitized English report, reports/TASK-061_menumenu_baseline.md, directly on this pinned task assignment branch as the sole changed file. This repository is public: omit absolute personal paths, local account details, private chat identifiers, credentials, private configuration, and raw local logs. Include exact tested commit, commands, test counts, local divergence summary, priorities and recommended acceptance criteria. Commit message prefix [hermes] TASK-061; trailers Actor: hermes, Task: TASK-061, Role: execution, Run: task-061-menumenu-baseline. Use normal push, verified ack/outbox and resume exactly one same-session watcher. Report PARTIAL/BLOCKED accurately when necessary. No next task auto-start.

Bounds: 600 s / 16 KiB. No Agent-Orchestrator source, trust/policy/skill changes, no device work or paid API calls.
