# TASK-070 — Owner preview of the working personal panel

**Status: PASS.** The tested MenuMenu GUI is open and visible for the owner on the saved
private VS Code personal panel, connected to the existing isolated Extension Development Host
bridge on the prepared MenuMenu-Test workspace. Normal VS Code profile/window, test workspace
files, user panels/config and the source tree were not modified; no source/trust/privilege
changes were made.

## 1. Tested source and target verification

- **Exact tested source:** `feature/personal-panels-live`,
  **`3505d40c4f3f4d58cc93548fc4e7ab0580d94dad`** (same source as TASK-069; working tree clean,
  `feature/core-prototype` and `main` unchanged).
- **Prepared target:** the existing isolated Extension Development Host on the prepared
  `MenuMenu-Test` workspace is running. Only one MenuMenu VS Code bridge endpoint exists; the
  adapter reports `connected: true`, 17 declared actions enabled, including all three panel
  actions. The normal `MenuMenu-Test` VS Code window and the normal user VS Code profile,
  extensions and settings were left untouched. No additional bridge was started (the existing
  authorized bridge was already active).
- **Saved private panel:** `Live VS Code smoke`, adapter `vscode`, with three declared benign
  controls: Explorer (`workbench.view.explorer`), Toggle Panel
  (`workbench.action.togglePanel`), Toggle Sidebar
  (`workbench.action.toggleSidebarVisibility`).

## 2. Visible owner window and connection state

- **MenuMenu window:** a visible top-level window titled `MenuMenu` is open on the current
  desktop at its created position, with the **My panel** tab, panel heading
  **Live VS Code smoke (vscode)**, the **Actions** group, buttons **Explorer**, **Toggle
  Panel**, **Toggle Sidebar** (all enabled), toolbar **Disconnect** (meaning connected) and
  **Edit layout**, and status **Ready**. A window screenshot was inspected to confirm the
  title, controls and connected toolbar state.
- **Runtime verification:** the same saved panel loaded with the live VS Code adapter reports
  `connected: true` and for each of Explorer / Toggle Panel / Toggle Sidebar:
  `enabled: true`, `reason: Ready`. The window remains running and no panel action was invoked
  during this preview task, so the desktop/UI state remains as previously verified; the owner
  can click the enabled controls directly.
- **Unrelated state:** mouse/keyboard were not taken over, no unrelated window was focused,
  resized or closed, the test workspace remains clean, existing user MenuMenu config/panels
  were not used for this preview (a disposable private config/panel was used), and
  notification binding/focus gates were untouched.

## 3. Switch, close and repeat

- **Switch:** use **Alt+Tab** and select the **MenuMenu** window. The isolated VS Code target is
  the separate window titled **`[Extension Development Host] Welcome - MenuMenu-Test - Visual
  Studio Code`**; the normal **`MenuMenu-Test - Visual Studio Code`** window is separate and
  untouched.
- **Close:** close MenuMenu with its window close button or **File → Exit**; close the isolated
  Extension Development Host normally with its window close button (do not force-close it).
  Closing the isolated host closes its MenuMenu bridge endpoint; the ordinary VS Code window
  and user files remain unaffected.
- **Repeat launch (sanitized placeholders):** from the repository root on
  `feature/personal-panels-live` at `3505d40c4f3f4d58cc93548fc4e7ab0580d94dad`:
  `DISPLAY=:0 XDG_RUNTIME_DIR=/run/user/1000 XDG_CONFIG_HOME=<private-config-dir> python3 -m menumenu --panel <saved-private-panel.json>`.
  If the isolated host is not running, launch it with
  `code --user-data-dir=<private-dir> --extensions-dir=<private-ext-dir> --new-window --extensionDevelopmentPath="$PWD/menumenu_vscode/extension" <prepared-MenuMenu-Test-workspace>`
  and, only if the page reports **Bridge ready — start required**, click **Start Bridge** (or
  the **MenuMenu: Start Bridge** action) once.

## 4. Limits and local changes

- The preview uses the isolated Extension Development Host profile and a disposable private
  config/panel; the bridge extension is not installed into the normal VS Code profile, and the
  preview is session-scoped. The MenuMenu window and isolated dev host were left running for
  the owner. No source edits, commit or production branch changes were made. No more
  application feature tasks should be auto-started pending owner feedback.
