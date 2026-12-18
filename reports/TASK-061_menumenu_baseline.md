# TASK-061 — MenuMenu development baseline

**Status: PASS** for the requested baseline assessment. The pinned prototype was inspected and
tested without modifying source, local checkout state, either GitHub branch, trust/policy/skill
configuration, a real VS Code instance, devices, or external services.

## 1. Tested baseline and local checkout

- **Tested source:** `feature/core-prototype` at pinned commit
  **`f4595468d2a48572bcbe753b842718308e4fc0e4`** (detached temporary checkout, separate from the
  existing local checkout). `main` is documentation-only and was not tested or changed.
- **Existing local checkout:** clean working tree on `feature/core-prototype` at the pinned
  commit, tracking `origin/feature/core-prototype` at the same commit (0 ahead / 0 behind as
  observed in local remote-tracking refs, without fetching). Local `main` is at `3b1ff2c`
  (`Adopt the MIT License`), behind `origin/main` by one commit (`8a3b3f5`); there are no
  unpushed local commits (`git log --all --not --remotes` empty) and no uncommitted tracked or
  untracked changes. Ignored local environment artifacts (`.venv`, `__pycache__`) are present
  and were left untouched; no reset, stash, clean, merge, or overwrite was performed.
- **Documentation read:** `README.md`, `docs/ARCHITECTURE.md`, `docs/WORKSPACE.md`,
  `menumenu_vscode/README.md`, plus the adapter/extension code, catalog manifest, and test suite.

## 2. Test execution and observed results

All commands ran from the pinned temporary checkout with an isolated private temporary
`HOME`, `TMPDIR`, `XDG_CONFIG_HOME`, `XDG_RUNTIME_DIR`, `XDG_CACHE_HOME`, and `XDG_DATA_HOME`;
system Python 3.14.4 (standard library, Tk available) and Node.js v24.21.0 were available.

- `python3 -m menumenu --headless-demo` — **exit 0**, output:
  `Operation: Running`, `Operation: Completed`, `Operation: Idle`.
- `python3 -m unittest discover -s tests -v` — **exit 0**, `Ran 68 tests in 0.521s`,
  `OK (skipped=18)`:
  - **50 passed:** `test_core` 32, `test_tabs` 5, `test_theme` 2, `test_vscode` 11 (6 catalog,
    4 bridge including real Node/Unix-socket transport and allowlist, 1 request validation).
  - **18 skipped:** all `test_ui.UiTests` cases, reason
    `No graphical display: no display name and no $DISPLAY environment variable`.
  - **0 failures, 0 errors.** VS Code bridge tests exercised the real local bridge module over
    private Unix sockets; no real VS Code process was launched.
- **Missing prerequisites:** `Xvfb` and `xvfb-run` are not installed (`xauth` is present), so
  the graphical UI tests could not be run; no package installation was allowed or performed.
  A `code` launcher exists on the host, but no VS Code instance or extension host was started.

## 3. Observed architecture and current limits

### Core and independent panel editor

- Version 0.1.0 is a proof-of-concept with an immutable, versioned (schema 1) declarative panel
  document, atomic JSON storage, application-neutral adapter/runtime contracts, and a
  standard-library Tk interface. The simulator is in-process and independent of any real
  application; no shell commands, network listeners, or input emulation are included.
- Panel schema 1 binds **one `adapter_id` per panel**. The Tk application starts with the
  simulator demo panel; external applications (VS Code) are registered as separate catalog
  applications and catalog nodes generate read-only/action pages through the generic runtime.
  The visual layout editor edits a single panel document (groups/controls, title, columns,
  add/rename/delete/reorder/move, inert live preview, save/cancel). Cross-application personal
  panels and a selectable external-adapter personal panel are not implemented; documentation
  explicitly defers them.
- Workspace tabs are generic and namespaced by adapter ID; the permanent hamburger tab, wrap or
  horizontal-scroll tab preference, catalog tree explorer, adapter-provided notes, related
  actions, and read-only copyable status bar are implemented. Designer preview is inert and
  never invokes an action.

### VS Code reference integration

- **Command catalog:** shared static `extension/commands.json` contains **18 entries**: **17
  built-in, no-argument commands plus `menumenu.startBridge`**. Categories are `Command Palette
  (Ctrl+Shift+P)` → `Developer` (1), `File` (1), `View > Sidebar` (5), `View > Appearance` (5),
  `Terminal` (2), `Preferences` (3), plus `MenuMenu` (1). Guidance notes exist for Reload Window
  and Toggle Integrated Terminal; related actions link Reload → Start Bridge and Toggle
  Integrated Terminal → Toggle Panel. The Python `VSCodeAdapter` and the Node extension both
  load this manifest and independently enforce it. The adapter catalog declares **no state
  fields**; snapshots carry only connected flag, enabled command intersection, and connection
  label. Arguments are rejected—requests accept only exact `status` or `invoke` schemas.
- **Bridge lifecycle:** extension activation creates a private per-instance Unix-socket
  lifecycle listener under a private `XDG_RUNTIME_DIR/menumenu-vscode-*` directory
  (`bridge.sock` mode `0600`) and advertises `bridge_state`. `ready` exposes only
  `menumenu.startBridge` (label “Bridge ready — start required”); starting switches to `active`,
  exposing currently available manifest commands through `vscode.commands.getCommands(true)`.
  `menumenu.stopBridge` disables regular commands while keeping the lifecycle endpoint.
  Reload Window is acknowledged before execution, moves state to `reloading`, and expects a new
  host in `ready`; a legacy v1 bridge without `bridge_state` is labelled “Connected — older
  bridge; reload the VS Code window manually”. Exactly one live endpoint is required; more than
  one is treated as ambiguous and disables actions, more than eight candidate sockets fail
  closed, and a changed endpoint between snapshot and invocation is rejected. Request/response
  is bounded JSON-lines v1 (8 KiB request limit, 64 KiB response limit, 0.12 s discovery probe,
  1.5 s invocation timeout, 2 s socket timeout). Acknowledgements mean the VS Code command API
  returned success (not verified focus/editor state), except reload acceptance; timeouts are
  uncertain and never retried automatically. There is no network listener or authentication
  beyond the private same-user runtime directory and socket permissions.
- **Capability discovery limits:** catalog coverage is a curated fixed manifest, not the full
  built-in command set and not add-on/extension-contributed commands; no installed-extension
  descriptors, versions, activation state, or contributed-command discovery are exposed.
  `getCommands(true)` filtering is the only runtime availability check; there is no per-command
  capability metadata, no live state field/indicator, no request IDs/progress/cancellation, no
  version negotiation beyond rejecting non-v1, and no `Show me` reveal capability. The
  extension holds a single active/ready session model; packaging and production transport are
  deferred.

## 4. Suggested next concrete steps (suggestions, distinct from observations)

Priority order favors user-visible working functionality using the existing v1 bridge rather
than protocol/infrastructure work:

1. **Core/panel editor (highest priority): make personal-panel editing work for an external
   adapter, starting with VS Code.** Add an adapter choice/template when creating or editing a
   personal panel (Simulator or Visual Studio Code), let the existing designer bind controls to
   declared VS Code catalog actions, and save/reopen/invoke through the existing Runtime and
   atomic storage. Keep schema 1 single-adapter panels and unknown/unavailable bindings visible
   but disabled; do not add cross-application panels yet. This turns the core promise (“the user
   defines how”) into working functionality for the first integration without touching the
   transport or creating new infrastructure.
2. **VS Code integration (next small slice): add read-only installed-extension/capability
   discovery to the existing catalog, then expand curated command coverage.** Keep version 1
   JSON-lines and the existing lifecycle; add a bounded additive status payload listing
   installed extension descriptors and which catalog/discovered commands are currently
   available, render them as read-only catalog exploration first, and keep invocation strictly
   limited to explicitly declared manifest commands (never auto-activate extensions or invoke
   arbitrary discovered IDs). After that, add a small next batch of high-value no-argument
   built-in commands with categories/notes. This directly addresses the main discovery limit
   while preserving the allowlist and avoiding a protocol rewrite.
3. **Deferred until real desktop use confirms need:** production/versioned adapter protocol,
   extension packaging, add-on command invocation opt-in, richer state fields, `Show me`, skins.

## 5. Recommended acceptance criteria

- **Baseline (met here):** pinned commit tested in a temporary checkout; clean local checkout
  and both remote refs unchanged; headless demo and unit tests run with isolated XDG paths;
  actual pass/failure/skip counts and missing Xvfb prerequisite reported; no source or local
  trust changes.
- **Next core/panel editor slice:** a user can create/edit a personal panel bound to VS Code
  without hand-editing JSON, add/rename/reorder/delete controls bound to declared VS Code
  actions, save/reopen it, invoke enabled actions, and see unavailable/unknown controls stay in
  place disabled; existing simulator behavior and all existing headless tests remain green,
  with new core/storage tests and UI tests (under a display when available).
- **Next VS Code discovery slice:** bridge status exposes a bounded, sanitized list of installed
  extensions and available commands without activating extensions; the MenuMenu catalog shows
  it read-only; invocation still accepts only manifest-listed IDs and rejects arguments; a
  legacy bridge remains readable with its older label; ambiguous endpoints and target changes
  remain rejected; existing bridge allowlist/lifecycle tests remain green with new tests covering
  discovery bounds and unknown/unsupported responses.

## 6. Publication

This report is the sole changed file added to the pinned assignment branch
`task/061-menumenu-baseline` at base commit `041bdd6151540e7899f6d20bd67cd3a7125d6feb`, with
commit prefix `[hermes] TASK-061`. Tested prototype `feature/core-prototype` and `main` were
not modified; no next task is auto-started.
