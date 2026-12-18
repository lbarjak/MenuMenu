# TASK-069 — Non-destructive personal panels and real VS Code smoke

**Status: PASS.** Collision-safe creation is implemented and tested (77/77 GUI tests OK), and
the controlled live integration with the prepared MenuMenu-Test VS Code workspace succeeded
with a real bridge invocation and independently observed, restored UI effect. No root, trust,
installed watcher, global VS Code settings, external plugins or other project edits were made.

## 1. Implementation

- **Branch / exact commit:** `feature/personal-panels-live` from
  `b33d94b0e9f69b2fbe35eca1f69c6ee64b0e1a6f`, implementation
  **`3505d40c4f3f4d58cc93548fc4e7ab0580d94dad`** (normal push). `feature/core-prototype` and
  `main` unchanged.
- **Non-destructive creation:** `menumenu/storage.py` adds `save_new_panel`, which writes an
  atomic temp file then hard-links it into the destination and therefore never replaces an
  existing path even under a first-write race. `menumenu/ui.py` chooses a collision-safe
  per-adapter default filename (`<adapter>-personal.json`, then `-2.json`, ...), prompts
  explicitly before replacing an existing path (existing overwrite semantics only after
  confirmation), and keeps the designer open with the draft intact if the overwrite is declined
  or a save fails. Cancel leaves every file unchanged. Existing saved panels still open and
  edit normally; schema version 1 and all TASK-068 personal-panel behavior are preserved.
- **Docs:** `docs/PERSONAL_PANELS.md` documents collision-safe defaults, explicit replacement
  confirmation, failed-save draft preservation, and existing-panel editing.

## 2. Tests and demo

- New tests in `tests/test_personal_panels.py` cover: exclusive `save_new_panel` non-replacement
  and unchanged existing target; two distinct panels of one adapter with collision-safe default
  names and reopen of each; explicit overwrite decline keeping editor alive and file unchanged;
  confirmed overwrite; simulated save failure keeping editor open and target absent; existing
  saved panel normal edit; all prior TASK-068 core/runtime/GUI tests retained.
- **Full GUI suite (actual):** private unprivileged extracted Xvfb, isolated HOME/XDG,
  `MENUMENU_REQUIRE_DISPLAY=1`: **`Ran 77 tests in 1.802s, OK`** (zero failures/errors/skips).
- **Headless demo (actual):** `python3 -m menumenu --headless-demo` exit **0**:
  `Operation: Running`, `Operation: Completed`, `Operation: Idle`.

## 3. Controlled live VS Code integration

- **Target verification:** only the prepared `MenuMenu-Test` workspace was used. The running
  normal VS Code window and its settings/extensions were left untouched. Because the bridge
  extension was not installed in that normal window, the existing authorized local extension
  development procedure was used with isolated private user-data/extensions directories to
  launch an Extension Development Host on the prepared workspace. Its window title uniquely
  named the Extension Development Host and `MenuMenu-Test`; exactly one MenuMenu VS Code
  bridge endpoint existed and the adapter reported `connected: true`, label
  `Bridge ready — start required`, with only `menumenu.startBridge` enabled initially.
- **Private panel:** using the GUI flow, a new personal panel (`vscode` adapter) was created,
  saved to a private collision-safe path, and reopened in a fresh window. It contains three
  benign declared actions: Explorer (`workbench.view.explorer`), Toggle Panel
  (`workbench.action.togglePanel`) and Toggle Sidebar (`workbench.action.toggleSidebarVisibility`).
  No JSON hand-editing, arbitrary commands, arguments, shell/build/program/debug execution or
  test-repo file changes occurred.
- **Ready / active / offline:** before Start Bridge, only the lifecycle action was enabled.
  Invoking declared `menumenu.startBridge` returned `ok: true`, message
  `MenuMenu bridge started.`; the adapter then exposed 17 enabled declared commands and all
  three personal-panel controls became enabled. A fresh adapter with an empty private runtime
  directory reported `connected: false` and all three controls disabled with reason
  `Disconnected`, preserving known bindings visibly without invocation.
- **Real invocation and independent observation:** invoking Toggle Panel through the personal
  panel Runtime returned `ok: true`, message `VS Code command executed.`. Independent
  before/after screenshots of the target window show no bottom panel before, a terminal/panel
  area open at the bottom after, and the bottom panel closed again after a second Toggle Panel
  invocation (`ok: true`, `VS Code command executed.`). No command was typed into or executed
  by the terminal; only panel visibility changed and was restored. The temporary onboarding
  overlay of the isolated host was dismissed; the normal user window was never focused,
  resized, closed or modified.

## 4. Local changes, repeat, rollback and limits

- **Local changes:** isolated private Extension Development Host window on the prepared
  workspace remains open for inspection; private user-data/extensions directories and the
  private test panel/preferences files were created under private scratch/config locations;
  no global extension installation, no existing extension/settings edits, and no test-repo
  modifications. The existing normal VS Code window remains as it was.
- **Repeat:** from the repository root on `feature/personal-panels-live`
  (`3505d40c…`), with the prepared workspace available, launch
  `code --user-data-dir=<private-dir> --extensions-dir=<private-ext-dir> --new-window --extensionDevelopmentPath="$PWD/menumenu_vscode/extension" <prepared-workspace>`.
  Then run `python3 -m menumenu --panel <saved-private-panel.json>` from the repo root (or use
  **File → Open panel…**) and click **Start Bridge** before benign actions; the direct
  authorized procedure in `menumenu_vscode/README.md` is equivalent when a dev host is wanted.
- **Rollback:** close the Extension Development Host window normally; private user-data,
  extensions and test-panel/config files are disposable and outside the repository/user
  config. No repository revert is needed; `feature/core-prototype` and `main` are unchanged.
- **Limits:** the extension is not installed into the user's normal VS Code profile (preserving
  global settings/extensions was required); live verification therefore applies to the
  isolated Extension Development Host on the prepared workspace. The host is session-scoped
  and its hidden terminal instance may remain while the panel is closed. No visible MenuMenu
  application window was left running; the saved panel can be opened with the repeat command.
  No next task was auto-started.
