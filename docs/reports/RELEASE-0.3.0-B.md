# RELEASE-0.3.0-B — Desktop integration checkpoint

Partial results from the owner's local Hermes test run on 2026-12-21, commit `787533f`. The run reached its tool-call limit. These are reported observations, not an independent rerun. No product code was changed. Do not mark the release complete.

## Hermes v1.0.4 and XFCE Terminal

- PASS — The isolated XFCE window displayed the actual Hermes prompt. The working directories of the terminal and child process matched the test project.
- PASS — The child used isolated profile, gateway and state paths. New sessions appeared in the named test profile only. The owner's config hash stayed unchanged, no sticky profile file appeared and existing Hermes windows remained open.
- PASS — A duplicate named launch was refused without opening a second window.
- PASS — Creating, editing and reusing a saved project preserved its ID and directory. Launch through the real form succeeded.
- PASS — Historical resume opened a terminal with the correct profile and resume argument. The selected session had no recorded directory. MenuMenu reported the home-directory fallback.
- LIMITATION — Inspection covers only the store selected by HERMES_HOME. The named profile's sessions appeared after targeting that profile's home.

## VS Code and the packaged bridge

- PASS — Built, verified and installed the 0.2.0 VSIX in an isolated extension directory. MenuMenu discovered the bridge, started it and observed 17 enabled commands.
- PASS — Explorer and Search visibly changed the sidebar through MenuMenu. Direct bridge requests opened Source Control, Settings and Keyboard Shortcuts.
- RESOLVED IN B1 — The reported Toggle Integrated Terminal failure was an observation artifact, not a MenuMenu bridge defect. VS Code's Toggle Terminal first focuses a visible but unfocused terminal (a second invocation hides it), and VS Code 1.150's Keyboard Shortcuts floating modal covers the panel area while panel state changes occur behind it. See the B1 investigation below.
- Code review — The bridge awaits `api.executeCommand(request.id)` and returns success on resolution. B1 confirmed this acknowledges command completion without checking panel visibility.

## Remaining checks

1. ~~Compare native and bridge terminal toggles in the same isolated window, first with a file editor and then Keyboard Shortcuts. Record initial state, request, acknowledgement and settled visible state separately. Use native terminal creation for the baseline. Do not expand the command allowlist.~~ Completed in B1; see below.
2. Exercise Stop Bridge, personal panels, catalog search, multiple windows and stale targets. Distinguish direct bridge tests from end-to-end MenuMenu tests.
3. Check both skins at 730 × 650 and 1000 × 800, resize, tabs, long labels and responsiveness with slow or unavailable endpoints.
4. Save results after each group. Preserve local evidence privately. Verify ownership before closing isolated test processes. Do not reset the test workspace or publish private screenshots.
5. Run regression tests and CI after any changes. Clean installation, upgrade and final acceptance remain separate release checks.

## RELEASE-0.3.0-B1 — Toggle Terminal investigation

Continued on `task/hermes-009-skills-tools-mcp` at `9ef18d3`. Previous verified Hermes results were preserved and not repeated. The isolated VS Code 1.150.0 test environment was reused: MenuMenu-Test workspace, isolated user-data/extensions, packaged MenuMenu Bridge 0.2.0, 17 enabled commands, unchanged allowlist, existing integrated bash terminal and a normal `src/app.py` editor. No owner application was closed.

| Check | Result | Evidence |
| --- | --- | --- |
| Native VS Code keyboard shortcut `Ctrl+\`` | BLOCKED | Keybindings UI shows `View: Toggle Terminal` = `Ctrl+\``. On the test host's Hungarian X11 layout, synthetic `xdotool` injection produced Control_L + ISO_Level3_Shift + grave (confirmed with `xev`), not a plain `Ctrl+\`` chord, and VS Code did not match it. Native `Ctrl+J` Toggle Panel worked in a normal editor. |
| Native Command Palette, normal file editor | PASS | `View: Toggle Terminal` from hidden panel opened and focused the terminal; the next invocation with terminal focused hid the panel. |
| Native Command Palette, Keyboard Shortcuts active | PASS with focus caveat | With the Keyboard Shortcuts modal's input focused, `Ctrl+Shift+P`/typing was captured by the modal search. After an allowlisted bridge focus change moved focus behind the modal, the palette opened above it; `View: Toggle Terminal` opened the hidden panel behind the modal, and closing the modal showed the terminal visible. |
| MenuMenu bridge invocation, normal file editor | PASS | Hidden -> visible (49.4 ms acknowledgement); next invocation hid it (60.4 ms). Panel visible but editor-focused -> first invocation moved focus to the terminal while keeping the panel visible (7.4 ms), second invocation hid it (31.7 ms). |
| MenuMenu bridge invocation, Keyboard Shortcuts active | PASS behind modal | Hidden -> visible behind modal (64.5 ms), revealed after closing the modal; visible + unfocused required two invocations to hide (second at 72.4 ms), revealed hidden after closing. While the floating modal was open, panel changes were covered and screenshots of the modal looked unchanged. |
| Toggle Panel, native `Ctrl+J` | PASS / BLOCKED | Normal editor: `Ctrl+J` hid and showed the panel. Keyboard Shortcuts active: the modal captured the shortcut; after closing the modal, a visible panel was unchanged when hide was expected. |
| Toggle Panel, allowlisted bridge command | PASS | Normal editor visible -> hidden -> visible (55.3 / 74.9 ms acknowledgements). With Keyboard Shortcuts active, bridge Toggle Panel changed panel state behind the modal; closing the modal revealed the visible panel. |
| Native New Terminal | PASS / NOT TESTED | Normal editor: `Terminal: Create New Terminal` created a second bash terminal (PID 385953 alongside 362766), showed the panel and listed both terminals. With Keyboard Shortcuts active: NOT TESTED (the modal captured native input; the bridge allowlist excludes terminal creation and was not expanded). |
| Active window and internal focus | PASS | With MenuMenu active and VS Code in the background, a bridge Toggle Terminal still opened the hidden terminal panel (36.4 ms); VS Code was activated only for capture. OS window focus is not required; VS Code's internal terminal-view focus determines single-invocation open/focus vs hide behavior. |
| Acknowledgement vs visible result and timing | PASS | Bridge acknowledgements were 4.3-74.9 ms for terminal/panel commands and 111-234 ms when opening Keyboard Shortcuts; visual state settled within the 0.7-1.0 s observation windows and the second terminal appeared by 1.2 s. The bridge awaits `executeCommand` resolution and does not, and cannot via the current allowlist, confirm visible panel state. |

### Root cause

1. VS Code's `workbench.action.terminal.toggleTerminal` is focus-sensitive: when the panel is hidden, one invocation opens and focuses the terminal; when the panel is visible but unfocused, the next invocation only focuses the terminal and leaves the panel visible; a further invocation hides it.
2. In VS Code 1.150.0, Keyboard Shortcuts is a floating modal editor over the workbench panel area. Commands executed through the native palette or the bridge can change panel state behind it, but the change is not visible in screenshots of the modal until the modal is closed. Native keyboard input focused in the modal is consumed by the modal rather than reaching workbench shortcuts.
3. The earlier FAIL was therefore an observation artifact from focus-sensitive Toggle Terminal semantics plus the Keyboard Shortcuts overlay covering the panel, not a MenuMenu bridge or allowlist defect. The remaining uncertainty is limited to whether future VS Code versions change the focus/modal behavior; exact native `Ctrl+\`` injection was blocked by this host's keyboard layout.

### Minimal fix and verification

- Corrected the misleading catalog note for `workbench.action.terminal.toggleTerminal` in `menumenu_vscode/extension/commands.json` to describe focus-first behavior, the second invocation / Toggle Panel alternative, and Keyboard Shortcuts covering the panel. No allowlist, command IDs, versions or runtime behavior were changed.
- Added regression coverage in `tests/test_vscode.py` asserting the corrected note content.
- Targeted tests: `python3 -m unittest tests.test_vscode tests.test_ui.UiTests.test_action_note_appears_at_bottom_of_terminal_page -v` — 18 tests OK.
- Full regression suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 245 tests OK.

## RELEASE-0.3.0-B2 — Remaining VS Code integration tests

Continued from commit `0c42d93` on `task/hermes-009-skills-tools-mcp`. Completed B1 tests were not repeated. All work used the reused isolated VS Code 1.150.0 environment, isolated user-data/extensions, the MenuMenu-Test workspace and an isolated MenuMenu config; no owner application, preferences or data were touched and the command allowlist was not expanded.

| Check | Result | Evidence |
| --- | --- | --- |
| Stop Bridge and subsequent restart | PASS | Direct bridge start reached `active` with 17 commands. Native Command Palette `MenuMenu: Stop Bridge` changed status to `ready` with only `[menumenu.startBridge]`; `workbench.view.search` was refused with `Start the bridge first.`. Native `MenuMenu: Start Bridge` returned to `active` with 17 enabled commands. |
| Personal panel command invocation | PASS (end-to-end GUI) | Restarted isolated MenuMenu discovered schema-1 `vscode-personal.json` (`VS Code B2 Panel`); panel showed `Connected` and enabled buttons. Clicking **Open Search** produced status `VS Code command executed.` and visibly switched VS Code's sidebar from Explorer to Search. |
| Catalog search and command invocation | PASS (end-to-end GUI) | VS Code catalog search for `Explorer` showed 3 placements with full paths; opening `Navigation & Search > Explorer` and clicking Explorer produced status `VS Code command executed.` and visibly switched VS Code from Search back to Explorer. |
| Multiple-window handling | PASS | A second isolated VS Code instance created a second live lifecycle socket (`BsmBPa` active, `TIwoQf` ready). The real adapter reported disconnected with no enabled commands and refused invocation with `VS Code bridge unavailable or changed. Refresh and try again.`; MenuMenu GUI showed `Disconnected` with Explorer disabled. Closing only the second isolated window returned to one endpoint; adapter reconnected with 17 commands and invocation succeeded. |
| Refusal of ambiguous or stale bridge targets | PASS | Ambiguous two-endpoint target refused as above. For a stale target, the adapter cached old endpoint `BsmBPa`; after closing and relaunching the isolated VS Code instance as endpoint `4Ta95o`, invocation before refresh returned `VS Code bridge unavailable or changed. Refresh and try again.` with no command sent. |
| Reconnection after VS Code restart | PASS | After refresh, the adapter discovered the replacement endpoint, reported connected with `[menumenu.startBridge]`, started the bridge, returned to 17 enabled commands, and successfully invoked `workbench.view.search`; MenuMenu GUI automatically returned to `Connected` with Explorer enabled. |
| Packaged VSIX runtime operation | PASS | Rebuilt `menumenu-bridge-0.2.0.vsix` from current source using `scripts/package_vscode_bridge.sh` (archive and shipped-runtime verification passed), force-installed it into the isolated extensions directory (`menumenu.menumenu-bridge@0.2.0`), and launched a fresh isolated VS Code instance. The installed extension advertised the updated B1 note, created its private lifecycle socket and served `ready`, then stopped, restarted and executed commands; a second launch after restart re-created the endpoint and worked. |
| Existing personal panel compatibility | PASS | Existing schema-1 panel fixture `simulator-personal.json` (`Legacy Simulator Panel`) was discovered alongside the new VS Code panel, opened in its own tab, and completed Start -> Running -> Complete -> Completed with Completed runs `1` and status `Operation: Completed`, without migration or edits. |

No regressions were found in B2, so no product code was changed. The bridge acknowledgement semantics and single-window allowlist remain unchanged.

Verification: full regression suite `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 245 tests OK. Commit and GitHub CI results follow the existing branch workflow.
