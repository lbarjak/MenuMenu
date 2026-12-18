# TASK-070 — Owner preview of the working personal panel

Actor: chatgpt (interactive supervisor)
Role: assignment

TASK-069 verified 77/77 tests and controlled real VS Code integration from MenuMenu source 3505d40c4f3f4d58cc93548fc4e7ab0580d94dad. The isolated Extension Development Host and saved private VS Code test panel exist; the MenuMenu window was closed. Let owner try the working UI before adding features.

Using the exact tested source and existing disposable test environment, verify only the prepared MenuMenu-Test Extension Development Host has a MenuMenu bridge. Open MenuMenu GUI on the saved test panel with Explorer, Toggle Panel and Toggle Sidebar actions; confirm it is visible and those declared controls can be used with active bridge (start only that existing authorized bridge if needed). Leave the MenuMenu window and isolated dev host running, don't take over user's mouse/keyboard or change unrelated window state. Owner can use Alt+Tab after notification. Preserve normal VS Code profile/window, test workspace files, existing user panels/config and notification focus checks. If the isolated host is unavailable, safely use the already approved isolated launch procedure or report blocker; no arbitrary commands, root, source edits, global settings or working tree changes. Report exact tested SHA, what is visible, how to switch to/close windows and repeat launch (public sanitized relative/placeholder paths), real connection state, and any limits. No more application feature tasks until owner feedback.

Publish reports/TASK-070_owner_panel_preview.md on pinned assignment branch, standard trailers, normal ack/outbox and watcher resume. Any failure or blocker must notify supervisor. Bounds 600 s / 16384 bytes.
