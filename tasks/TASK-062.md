# TASK-062 — Full graphical test baseline

Actor: chatgpt (interactive supervisor)
Role: assignment

The project owner approved proceeding with graphical test setup and execution. TASK-061 reported 50 passed, 18 skipped, 0 failures/errors because Xvfb was absent. Establish a reproducible full test baseline on feature/core-prototype at f4595468d2a48572bcbe753b842718308e4fc0e4.

1. Preserve the existing development checkout and use a separate temporary checkout of the pinned source. Keep main and feature/core-prototype unchanged. The owner has opened a separate local MenuMenu-Test workspace in real VS Code for later integration; leave that workspace, desktop session, and running VS Code untouched.
2. Check for Xvfb, xvfb-run, xauth and Tk. If missing, the owner authorizes installing the minimal distribution packages needed for this test (normally xvfb, and xauth only if missing), using the standard package manager and existing authorized privileges only. Check the planned package changes first; no unrelated upgrades/removals, third-party repositories, privilege-policy changes, password prompts or attempts to bypass approvals. If installation is unavailable, try a safe isolated unprivileged alternative or report the exact blocker.
3. Run the existing headless demo, then the whole test suite with xvfb-run -a python3 -m unittest discover -s tests -v (or equivalent), using isolated temporary HOME/XDG directories and a private virtual display. Verify all 68 tests are actually exercised, including all 18 GUI cases. Record exact commands, package versions, exit status, executed/pass/fail/error/skip counts, and any GUI failure details. Do not mask failures or change tests to obtain a pass. Diagnose failures but leave source fixes to a separate task.
4. Publish one sanitized English report, reports/TASK-062_graphical_test_baseline.md, directly on this pinned assignment branch as the sole Hermes-changed file. Include a repeatable command for future GUI regression tests. Public repo: no private paths, credentials, private identifiers or raw local logs. PASS only if all existing tests pass with no skips and the headless demo succeeds; otherwise report PARTIAL/FAIL/BLOCKED accurately.
5. Commit prefix [hermes] TASK-062; trailers Actor: hermes, Task: TASK-062, Role: execution, Run: task-062-graphical-test-baseline. Normal push, verified ack/outbox and resume exactly one same-session watcher. No next task auto-start.

Bounds: 900 s / 16 KiB report. No Agent-Orchestrator source, trust/policy/skill changes, no device work or paid API calls. Do not alter live VS Code or the user's test workspace.
