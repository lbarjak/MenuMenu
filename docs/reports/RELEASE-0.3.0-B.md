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

## RELEASE-0.3.0-B3 — Desktop usability and responsiveness

Continued from `d951079` on `task/hermes-009-skills-tools-mcp`. Tested the actual MenuMenu desktop process (`python3 -m menumenu`) with isolated preferences, isolated runtime directory, unavailable isolated Hermes/VS Code endpoints and isolated schema-1 personal-panel fixtures (including a 64-control long-label panel and five long-title tab fixtures). No owner application or data was modified.

### Visual inspection (incremental)

| Check | Result | Evidence |
| --- | --- | --- |
| Midnight and Daylight skins at 730x650, 1000x800 and maximized | PASS | Switched live through **View → Visual skin** with status `Visual skin: Midnight/Daylight` and persisted preference. Captured both skins at 1000x800 and 730x650 and both at maximized 1080x1894 on the 1080x1920 portrait monitor. Layouts remained readable with no overlap; long Home panel titles clip at the tree column boundary without ellipsis while the filename column remains readable. |
| Live resizing in both directions | PASS | Resized actual window 1000→800→730 and 730→800→1000, then maximized/restored; geometry updated cleanly each time, widgets reflowed, no crash or overlap. |
| Long labels, notes, descriptions and values | PASS with observations | Long personal-panel labels extend horizontally with horizontal + vertical scrollbars; VS Code catalog description wraps; Toggle Terminal note collapsed as two-line preview, **Show notes** expanded full text, resized 1000→730 Daylight reflowed without right-edge clipping, **Hide notes** worked. Long tree/tab labels clip at column edges without ellipsis (reachable via scrolling/other controls, not blocking). |
| Scrolling, tab overflow and tab closing | PASS | 64-control panel exposes both scrollbars and scrolls. Five long-title tabs in wrap mode wrapped into separate rows with visible close × buttons; clicking close closed the active fifth tab and activated the fourth. |
| About page branding and theme button | PASS | At 730 Midnight, original blue/white MenuMenu logo and slogan rendered unclipped; red theme dot opened the centered “Choose the MenuMenu theme” chooser with filename focus and Open/Cancel; Escape closed it and no file/preference changed. |
| Dialog positioning and accessibility | PASS with observation | Theme chooser and catalog-adapter chooser centered over parent, keyboard-selectable, visible buttons, Escape/Cancel work. Designer 1120x610 opened at x=8,y=681 on the 1080-wide portrait monitor, extending 40 px right with its top-right window controls partly off that monitor; its Save layout/Cancel controls stayed visible and Cancel worked. |
| Personal panel designer and command catalog editor | PASS | Designer showed tree, live preview, Save layout/Cancel and closed via Cancel without changing the fixture. Command catalog editor opened for VS Code at 900x580, showed categories/placements/actions and Save/Cancel, and Cancel closed without writing taxonomy/preferences. Long canonical IDs/bindings are clipped at tree column edges (no tree horizontal scroll) but edit controls remain accessible. |

### Responsiveness and resource usage

| Check | Result | Evidence |
| --- | --- | --- |
| GUI event-loop delays during normal use | PASS | 20 ms Tk heartbeat in actual PanelWindow under isolated env. Idle unavailable endpoints (8 s, 396 samples): p50 13.63 ms, p95 37.23 ms, max 40.02 ms, 0 >100 ms. Scheduled normal actions (open two panels including 64-control fixture, resize 1000→730→1000, change skin, close tabs, open/close VS Code catalog; 8 s, 389 samples): p50 17.86 ms, p95 39.48 ms, max 81.93 ms, 0 >100 ms. Long 474-character status value remained complete in the status Entry. |
| Unavailable isolated Hermes and VS Code endpoints | PASS | Actual app with empty Hermes home, nonexistent isolated HERMES_BIN and empty isolated runtime directory remained responsive (baseline above), showed unavailable/disconnected states, and kept one thread, 6–7 fds and 0 child processes. |
| Deliberately slow isolated endpoints | FAIL (finding documented, not a confirmed regression) | Slow Hermes gateway with valid protocol responses delayed 0.25 s per identify/status request: 7 s/249 samples, p50 1.63 ms, p95 17.07 ms, max 510.23 ms, 4 samples >250 ms (about one ~500 ms stall per 1 s poll). Slow VS Code socket delayed 0.5 s with adapter 0.12 s probe timeout: 7 s/313 samples, p50 1.51 ms, p95 6.57 ms, max 122.59 ms, 6 samples >100 ms, 0 >250 ms. These are visible periodic freezes; bounded by existing socket timeouts and sync status probes. No stale state remained after probes returned, but refresh/feedback was delayed during each stall. No product change was made under the confirmed-regressions-only constraint. |
| Background refreshes and repeated actions | PASS with limitation | Normal use and repeated tab/catalog actions produced no visible freeze; refreshes updated status/controls. Slow endpoints can delay refresh feedback for the stall durations above. No stale values persisted. |
| Idle CPU and memory | PASS | Actual isolated app PID 438689 over 10 s: CPU 0.3–0.5% of one core (0.50, 0.50, 0.33, 0.37, 0.30%), RSS 46,536 kB constant, VmHWM 46,536 kB, 1 thread, 6–7 fds, 0 children. After interactions/cleanup: RSS 46,540 kB, 1 thread, 6 fds, 0 children. |
| Repeated opening and closing of tabs; sustained resource growth investigation | PASS with observation | Stress opened/closed 6 personal panels + VS Code catalog per cycle: after 30 cycles (210 tabs) RSS 41,924→51,008 kB (+9,084 kB), fds 7→7, threads 1→1, open tabs 0. Over 150 cycles RSS grew linearly (42,012 → 51,704 → 60,776 → 69,712 → 78,684 → 87,660 kB; +35,956 kB over last 120 cycles). Controlled 60 single-panel cycles: RSS 41,928→44,312 kB (~40 kB/cycle) while Tk command count (240), tkinter object count (36), top-level widgets (2) and tabs (0) stayed constant. Follow-up B4 refined the cause using tracemalloc/mallinfo, component comparison and standalone Tcl/Tk probes: per-widget Tcl/Tk C-heap allocation growth plus an application-level About image/widget-retention bug fixed in B4. |
| Background worker and subprocess cleanup | PASS | No child processes, thread growth or fd growth after interactions, tab stress and harness exit; slow fake endpoint servers and harnesses were stopped and sockets removed; only the isolated MenuMenu process remained (PID 438689, 1 thread, 6 fds, 0 children). Owner PID 276043 remained untouched. |

No confirmed product regression was introduced or found in the visual pass; B3 made no product code changes. The slow-Hermes periodic UI stalls and Tk RSS retention are recorded as findings/limitations rather than speculative fixes under the confirmed-regressions-only constraint.

Verification: full regression suite `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 245 tests OK. Commit and GitHub CI results follow the existing branch workflow.

## RELEASE-0.3.0-B4 — Memory growth investigation

Continued from `cefda7c` on `task/hermes-009-skills-tools-mcp`. Used Tcl/Tk 9.0 / Tk 9.0.4, Python 3.14.9, isolated XDG configuration/runtime and isolated fixture tabs; no owner data or applications were touched.

### Measurements

| Check | Result | Evidence |
| --- | --- | --- |
| RSS vs Python tracemalloc separately; before/after explicit GC | PASS | Across all app runs RSS grew linearly while tracemalloc current remained flat (~6.66–6.70 MB after GC; e.g. empty 300 cycles 6,661.9→6,664.7 kB; small 200 cycles 6,663.0→6,670.8 kB; large 100 cycles 6,662.1→6,669.8 kB). Explicit `gc.collect()` never reduced RSS; it changed tracemalloc current by only ~15–21 kB. In a 500-label phase test tracemalloc fell 194.3→18.5→6.4 kB while RSS rose 32,480→34,436→34,564 kB. |
| Empty tabs, personal panels, catalog pages, About independently | PASS | Fresh-root RSS growth per cycle: empty workspace tabs 16.24 kB (300 cycles, 48,800→53,672 kB); About 20.64 kB pre-fix (200 cycles, 48,940→53,068 kB); simulator catalog 30.48 kB (150 cycles); VS Code catalog 43.08 kB (100 cycles); small 4-control personal panel 35.76–35.80 kB (two runs); large 64-control panel 75.36 kB (100 cycles); standalone skinned minimal widget tree 4.55–4.78 kB (500/2000 cycles); minimal empty skinned frame 0.42 kB and skinned TabSurface 0.65 kB (500 cycles). |
| Widget destruction, callback references, bindings, traces, images, fonts, caches | PASS | After cycles: app `tk_commands` 240 stable, `tk_misc` 36 stable (About post-fix), `images` 15 stable (About 17 cached constant), `fonts` 9 stable, GC objects ~20,940–21,150 stable, lambdas 44 stable, tabs/views/catalog maps 0 after close. Disabling `Workspace.update_menu` and/or `PanelWindow.refresh` changed app growth only slightly (empty 17.54→16.92/12.70/12.06; small 36.66→36.04/35.42/34.80/28.62 kB/cycle), ruling out menu/refresh callback leaks; reflow accounts for ~3–6 kB/cycle. Standalone fixed-vs-auto widget names produced identical growth (plain Label 1.462 kB uordblks/cycle), ruling out name/command-table naming as the cause. |
| Minimal standalone Tk comparison | PASS | Plain Python/Tkinter `tk.Label` create/pack/update/destroy 500 cycles: RSS +2.312 kB/cycle, malloc `uordblks` +1.462 kB/cycle; `ttk.Label`: +1.632/+0.788; `tk.Frame`: +1.624/+0.781. Pure Tcl-only `root.tk.eval` loops (no Python widget objects) reproduced the growth over 2000 cycles: Tk label +1.364 RSS/+1.182 uordblks kB/cycle, ttk label +1.058/+0.881, ttk frame +1.048/+0.872, canvas+ttk label +2.682/+2.442; update-idletasks-only +0.224/0.0; persistent canvas item create/delete +0.314/+0.038. |
| C-heap accounting and allocator retention hypothesis | PASS with remaining uncertainty | `mallinfo2` showed growing allocated blocks (`uordblks`), not just free arena retention: empty 500 cycles uordblks 17,950,912 B / fordblks 689,984 B; small 500 cycles 27,023,456 / 624,544; empty 2000 cycles 41,792,352 / 691,360; small 1000 cycles 43,910,736 / 633,264. `malloc_trim(0)` returned 1 but did not reduce RSS or uordblks (e.g. empty 2000: 74,648→74,996 kB). The growth is in Tcl/Tk runtime C-heap allocations triggered per transient widget/widget tree; the exact internal Tcl/Tk 9.0.4 allocation site/cache is not visible from Python instrumentation. |
| Extended cycles and stabilization | PASS | RSS remained linear with no plateau: empty tabs 2000 cycles 43,260→74,648 kB (15.694 kB/cycle); small personal panel 1000 cycles 43,084→76,880 kB (33.796 kB/cycle); standalone minimal skinned tree 2000 cycles 35,656→45,220 kB (4.782 kB/cycle). |
| Application-level leaks and regression coverage | PASS | Confirmed application bug: About tab decoded two new `PhotoImage`s on every open and retained destroyed label/button references after close (pre-fix `tk_misc` 36→39, `tk_image` 0→2, `tk_commands` 240→242; 20.64 kB/cycle). Fixed in `menumenu/ui.py`: decoded logo/dot images are cached and reused; `about_logo_label`/`theme_button` references are cleared on tab close; `_apply_skin_visuals` guards cleared references. Post-fix About 200 cycles: 51,060→53,676 kB = 13.08 kB/cycle, `tk_misc` stays 36, images constant 17 (cached), no per-open image decode. Added regression test `test_about_reuses_images_and_releases_closed_widget_references`; existing About tests pass. No periodic GC workaround was added. |

### Responsible component

The dominant sustained linear RSS growth comes from the Tcl/Tk 9.0 / Tk 9.0.4 runtime itself: each transient widget/widget-tree create-and-destroy cycle leaves C-heap allocations (`mallinfo2.uordblks`) that are not returned or reused, and a minimal standalone Tk/Tcl example, including a pure Tcl eval loop with no Python widget objects, reproduces the same behavior. MenuMenu amplifies it by creating/destroying its richer transient tab widget trees (especially canvas-hosted personal panels and catalogs). Python references, Tk callback commands, lambdas, traces, images, fonts and workspace cleanup maps remain bounded; the confirmed MenuMenu-side cleanup defect in About was fixed and regression-tested.

### Remaining uncertainty

- The exact internal Tk/Tcl 9.0.4 structure or code path holding the per-widget C allocations cannot be inspected with the available Python instrumentation; it may be an upstream toolkit retention/caching behavior or an upstream leak.
- Tk/Tcl per-widget growth remains after the About fix; long-running repeated tab churn will still raise RSS linearly at a lower rate.
- The app-level About fix removes repeated image decode churn and retained destroyed-widget references; it does not (and should not) mask toolkit growth with periodic garbage collection.

Verification: full regression suite `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 246 tests OK. Commit and GitHub CI results follow the existing branch workflow.

## RELEASE-0.3.0-B4a — Dialog memory leak correction

Continued on `task/hermes-009-skills-tools-mcp` after the B4 report. Reproduced using actual graphical Tk dialogs under isolated XDG configuration/runtime; upstream Tcl/Tk per-widget allocation growth remains a separate documented issue and no periodic GC was introduced.

### Reproduction (before fix)

- 30 actual `Designer` dialogs created/destroyed in one root: Tcl command count 235→295 (+60, two retained trace callbacks per dialog); all 30 weak references stayed alive after `destroy()` and `gc.collect()`.
- 30 actual `ChoiceActionDialog` dialogs opened/cancelled in one root: Tcl command count 295→355 (+60, two retained trace callbacks per dialog); all 30 weak references stayed alive.
- Closing a `PanelWindow.edit()` Designer left `window.designer` pointing to the destroyed dialog object (`parent_designer_alive=True`, `parent_designer_attr_set=True`).

### Fix

- `Designer`: stores both trace registration IDs as `(variable, trace_id)` pairs (`panel_title`, `columns`); overrides `destroy()` to remove owned write traces before `super().destroy()`, uses an idempotent closing guard, and routes `WM_DELETE_WINDOW` through `cancel()` so Cancel, Save, direct destroy and window-manager close all clean up.
- `ChoiceActionDialog`: stores both trace registration IDs (`query`, `group_filter`); overrides `destroy()` to remove traces before destruction; routes `WM_DELETE_WINDOW` through `cancel()`; Confirm/Cancel/Escape all pass through `destroy()`.
- `PanelWindow`: initializes `designer`/`taxonomy_editor` to `None` and passes destroy callbacks so closed dialogs are not retained by the parent window. `TaxonomyEditor` also gained the same idempotent destroy callback and `WM_DELETE_WINDOW` -> `cancel` routing; its Cancel button now calls `cancel`.

### Verification

- After fix, the same 30+30 dialog reproduction reported: Designer command delta 0, alive refs 0; ChoiceActionDialog command delta 0, alive refs 0; parent Designer alive=False, attr_set=False.
- New tests: `test_designer_traces_and_dialog_references_release_on_all_close_paths` (20 cycles across Cancel/Save/WM close/direct destroy, preview trace behavior, parent Designer and TaxonomyEditor references, Tcl command count unchanged, weakrefs collected) and `test_choice_action_dialog_traces_and_references_release_on_all_close_paths` (20 cycles across Cancel/Confirm/WM close/direct destroy, query/group filter trace behavior, Tcl command count unchanged, weakrefs collected).
- Existing Designer preview/save tests, ChoiceActionDialog search/favorites tests and taxonomy editor save/reset tests pass unchanged, confirming dialog functionality remains intact.
- No other per-dialog trace registrations were found; `PanelWindow.designer`/`taxonomy_editor` were the remaining persistent parent references to closed dialogs.
- Full regression suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 248 tests OK.

## RELEASE-0.3.0-B5 — Non-blocking adapter status refresh

Continued on `task/hermes-009-skills-tools-mcp` after `e863bdd`. Status acquisition is now adapter-neutral and runs in bounded background workers; Tk widget work remains exclusively on the main thread. Owner configuration, preferences and running sessions were preserved. No polling-interval or socket-timeout workaround was used: the existing 1,000 ms status cadence remains, and the existing socket timeouts are unchanged.

### Implementation

- New `menumenu/status.py`: one daemon status worker per registered adapter with a single in-flight probe, coalescing pending requests to the latest state version, and a single result slot (no unbounded queues). Duplicate requests for the same active version do not enqueue extra probes.
- `Runtime`: added `display_from_snapshot()` and optional cached snapshot to `invoke()`; existing `display()`/`invoke()` behavior remains for direct callers.
- `PanelWindow`: caches one `Snapshot` per adapter; `refresh()` only applies cached snapshots and never calls `adapter.snapshot()` on the Tk thread. `_poll_catalogs()` schedules background probes every 1,000 ms; a 50 ms main-thread drain applies completed results. `_show_invoke_result()` no longer probes synchronously; it records the action result, invalidates the adapter's status version and requests a fresh background probe so completion notices reconcile asynchronously.
- Per-adapter monotonic state versions and probe sequences reject stale results so an older probe cannot overwrite newer state or action feedback. Changed snapshots trigger one widget refresh; unchanged snapshots do not cause redundant UI work. Adapter errors/timeouts are contained in the worker, keep the last cached snapshot, and the worker continues retrying. Closed tabs remove only their views; late results update the adapter cache without touching closed widgets. Shutdown cancels timers and joins workers with a bounded wait.
- `VSCodeAdapter`: added an internal `RLock` around `snapshot()`/`invoke()` to serialize the worker probe and UI invocation against the adapter cache.

### Measurements — before and after

Responsiveness harness used the same 20 ms Tk heartbeat, isolated XDG config/runtime/Hermes home and the equivalent `fake_endpoints.py` slow endpoints (Hermes 0.25 s per identify/status request, VS Code 0.5 s per socket request).

| Scenario | Before (B3 report) | After B5 |
| --- | --- | --- |
| Slow Hermes only (7 s, idle-equivalent `measure_ui.py`) | 249 samples, p50 1.63 ms, p95 17.07 ms, max 510.23 ms, 4 samples >250 ms | 348 samples, p50 9.21 ms, p95 22.39 ms, max 25.40 ms, 0 >100 ms, 0 >250 ms |
| Slow VS Code only (7 s, idle-equivalent) | 313 samples, p50 1.51 ms, p95 6.57 ms, max 122.59 ms, 6 samples >100 ms | 348 samples, p50 19.09 ms, p95 28.23 ms, max 30.63 ms, 0 >100 ms, 0 >250 ms |
| Both slow simultaneously (7 s, idle-equivalent) | not previously measured combined | 348 samples, p50 22.60 ms, p95 33.50 ms, max 36.85 ms, 0 >100 ms, 0 >250 ms; long status 474 chars preserved |
| No slow endpoint (7 s, idle-equivalent) | — | 348 samples, p50 15.28 ms, p95 28.48 ms, max 31.39 ms, 0 >100 ms |
| Normal use: panels incl. 64-control, resize, skin, close, catalog (7 s) | normal p95 39.48 ms, max 81.93 ms | none: 338 samples p50 22.31 ms p95 37.83 ms max 80.98 ms; Hermes: 336 p50 5.19 p95 20.46 max 86.95; VS Code: 342 p50 3.85 p95 31.11 max 50.09; both: 336 p50 5.09 p95 31.74 max 77.48 — all 0 >100 ms, 0 >250 ms |
| Repeated panels/resize/skin + simulator command execution with both slow endpoints (8 s) | — | 380 samples, p50 4.49 ms, p95 39.44 ms, max 90.95 ms, 0 >100 ms, 0 >250 ms; Start result `Operation: Running` and Complete result `Operation: Completed` preserved; status workers 3 (Simulator, VS Code, Hermes), RSS 42,332→43,260 kB, fds 8→7, workers alive after destroy 0 |

### Regression coverage and verification

- Added `tests/test_status.py` (10 tests): coalesced duplicate requests/single in-flight probe, slow adapter not delaying a fast adapter, worker survival after adapter exceptions and clean stop, cached refresh never calling `adapter.snapshot()` on the main thread, slow-probe Tk heartbeat non-blocking and recovery, stale result rejection after invalidation, action result preservation while a stale probe finishes, unavailable/error/recovery state, repeated tab open/close + resize + skin switching with slow probes and bounded workers/fds, and clean shutdown with an in-flight slow probe.
- Existing GUI tests were adapted to await asynchronous status updates via `wait_for_status()` / status refresh helpers; full suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 258 tests OK.
- Remaining limitation: external `adapter.invoke()` remains a synchronous adapter API call (command execution itself is outside the status-acquisition path); slow status probes no longer block UI refresh, and command execution tested here uses the simulator personal panel while both slow endpoints remain active.

## RELEASE-0.3.0-B5a — Preserve VS Code target identity

Continued from `968b203` on `task/hermes-009-skills-tools-mcp`. This correction binds VS Code command execution to the concrete target identity authorized by the UI snapshot and keeps the asynchronous status-refresh architecture from B5.

### Fix

- `Snapshot` (adapter-neutral) gained optional `target_identity: str | None = None`. It participates in frozen-dataclass equality, so snapshots from targets with identical enabled commands, connection labels and values compare unequal when their target identities differ.
- `VSCodeAdapter._target_identity(endpoint)` identifies a concrete bridge target using the endpoint path plus `st_dev`, `st_ino` and `st_ctime_ns` (same-path replacement is detected too). Connected snapshots carry this identity; disconnected and ambiguous snapshots leave it unset.
- `VSCodeAdapter.invoke_bound(action_id, snapshot)` requires a connected snapshot with a target identity, freshly discovers the current target, and rejects with `VS Code bridge unavailable or changed. Refresh and try again.` unless the freshly discovered identity exactly matches the snapshot identity and the action is enabled in both the authorized snapshot and the fresh state. It never falls back to another endpoint, so an ambiguous, unavailable or changed target cannot receive the command.
- Direct `VSCodeAdapter.invoke(action_id)` now binds execution to the adapter's last cached snapshot (`invoke_bound(action_id, self._cached)`), preserving changed- and ambiguous-window rejection.
- `Runtime.invoke(..., snapshot=...)` uses the optional adapter capability `invoke_bound(action_id, snapshot)` when present, keeping the capability adapter-neutral for other adapters. `PanelWindow` passes its UI-authorized cached snapshot, so a background probe that updates the adapter to target B before UI reconciliation can no longer redirect an invocation authorized for A.

### Regression coverage

Added `tests/test_vscode_identity.py` with 7 deterministic tests:
- Identical visible snapshots from targets A and B compare unequal via `target_identity`.
- Stale A snapshot rejected after adapter cache reached B; B receives zero invoke requests.
- Ambiguous (A+B) and unavailable targets reject stale snapshot; B receives zero invokes.
- Same-path endpoint replacement changes identity via ctime/inode and rejects old snapshot.
- Direct `invoke()` binds to cached target, rejects changed window, succeeds only after a fresh snapshot.
- UI race before reconciliation: background probe updates `adapter._endpoint` to B, UI cache still A, invocation rejects; later target-change reconciliation triggers UI refresh even with identical visible snapshot values; B receives zero invokes.
- In-flight background probe race: invocation starts while the worker probe is still blocked, waits/rejects with changed-target message, B receives zero invokes; UI later reconciles to B.

Full suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 265 tests OK.

### Lock-contention review (separate finding)

Reviewed the B5 `RLock` in `VSCodeAdapter`: yes, synchronous VS Code invocation from the Tk thread can wait on the lock held by an in-flight background `snapshot()` probe and can then block for its own discovery/invoke network calls. Measured with one fake endpoint delaying status responses by 0.12 s while a background probe was in flight: `invoke_bound()` blocked the main thread for 241.3 ms (about 120 ms waiting for the worker to release `_lock` plus about 120 ms in its own `_discover()` status probe). With the adapter's 8-endpoint discovery bound, the lock wait can approach 8 × 0.12 s = 0.96 s and own discovery another ~0.96 s, followed by up to 1.5 s for the invoke acknowledgement timeout; during that time Tk cannot process events. This is a pre-existing consequence of synchronous `adapter.invoke()` execution, not stale-target redirection: the B5a checks reject before any invoke request is sent to B. No lock behavior was changed in B5a; this remains a documented risk for future asynchronous command execution.

## RELEASE-0.3.0-B5b — Non-blocking external command execution

Continued on `task/hermes-009-skills-tools-mcp` after B5a. External command execution now runs in bounded background workers; all Tk widget work stays on the Tk main thread. Owner configuration, preferences and running sessions were preserved. No merge or version change was made.

### Implementation

- New `menumenu/commands.py`: `CommandExecutor` owns one lazily started daemon command worker per registered adapter. Each adapter worker is serial (per-adapter action ordering is preserved), has a bounded outstanding capacity of 8 (active + queued + undrained results), rejects duplicate command keys while active/queued/result-pending, and never retries a command after an exception or failed result. Results are buffered once per command in the bounded result list and drained on the main thread. `stop()` discards unstarted queued commands and joins the active worker with a bounded wait.
- `PanelWindow` creates `CommandExecutor` beside `StatusMonitor` (bounded worker counts; no new worker per action), drains command results in the existing 50 ms main-thread drain loop, and stops command workers in the idempotent `shutdown()` path before stopping status workers. `shutdown()` is also invoked on root exit.
- Simple action invocation (`PanelWindow.invoke` / catalog page invocation) captures the adapter runtime and UI-authorized cached `Snapshot` on the Tk thread, validates the cached control state, and submits a closure to the adapter command worker. The worker calls `Runtime.invoke(panel, control_id, snapshot)`, which uses `VSCodeAdapter.invoke_bound()` for VS Code; the adapter's fresh discovery and target-identity revalidation therefore happen in the worker immediately before execution, preserving B5a authorization even if the UI snapshot was captured before another window replaced the target. A changed, ambiguous or unavailable target rejects with the existing `VS Code bridge unavailable or changed. Refresh and try again.` message and sends no invoke request to target B.
- Choice and form dialogs, search/favorites and confirmation message boxes remain on the Tk main thread. After confirmation, the adapter `invoke_choice` / `invoke_form` call is submitted to the same bounded command worker; Cancel returns immediately without starting a command. `perform_invoke()` remains available as the synchronous helper used by existing direct tests/callers.
- Immediate feedback: submitting sets `Executing <label>...` in the status bar and the pending control is disabled in `refresh()` until completion; duplicate attempts show `Command already in progress.`, and a full per-adapter queue shows `Command queue is full. Wait for the current command to finish.`. Completion/failure is applied on the main thread via `_show_invoke_result()` (which still records the result, invalidates status and schedules a background reconciliation probe) followed by `refresh()`. Late results after tab closure update status/cache without touching closed views; shutdown while a command is in flight joins the worker with bounded wait; a command is never automatically retried.
- Hermes invocation review: Hermes already uses internal background mechanisms for slow resource/job/model/profile/session work (its invoke methods return promptly and spawn their existing workers, or return a Result). The synchronous potentially blocking branches reviewed were `hermes.refreshStatus` (`_discover` socket requests), `hermes.refreshActivity` (control socket request) and version-check subprocess work. These now execute inside the generic per-adapter command worker; no per-action extra thread was added and Hermes's existing internal workers remain unchanged. Status probes continue in the separate status worker, so slow commands and slow status probes do not block the Tk thread or each other's adapter.
- B5a lock-contention finding is resolved for the UI path: synchronous `invoke_bound()` lock wait and discovery/acknowledgement blocking now occur in the command worker thread, not the Tk main thread. Direct synchronous adapter/`perform_invoke()` callers remain synchronous by API design.

### Measurements — actual delayed fake endpoints

Measured the actual `PanelWindow` with the real `VSCodeAdapter` and `HermesAdapter` against delayed fake external Unix-socket endpoints (20 ms Tk heartbeat; isolated config/runtime/Hermes home). Scheduled skin change and window resize while the command acknowledgement was in flight; no simulator commands were used.

| Command scenario | Result | Evidence |
| --- | --- | --- |
| VS Code bridge invoke with delayed acknowledgement (status immediate, `invoke` reply delayed 800 ms), real VS Code personal panel **Open Search sidebar** clicked | PASS | 4 runs, 107–108 samples each: p50 4.39–27.02 ms, p95 10.88–36.14 ms, max 36.70–44.68 ms, 0 samples >100 ms, 0 >250 ms. Immediate status `Executing Open Search sidebar...`; clicked control disabled while running; click-to-completion 846.91–868.44 ms matching the 800 ms ack plus drain cadence; final status `VS Code command executed.`; fake endpoint log had exactly 1 `invoke` request (`workbench.view.search`) and adapter invocation count was 1. |
| Hermes gateway command with slow endpoint (identify/status each delayed 250 ms), real Hermes personal panel **Refresh Hermes status** clicked | PASS | 4 runs, 86–87 samples each: p50 3.51–38.46 ms, p95 24.70–38.84 ms, max 44.17–56.79 ms, 0 samples >100 ms, 0 >250 ms. Immediate status `Executing Refresh Hermes status...`; control disabled while running; click-to-completion 543.95–576.42 ms matching ~500 ms identify+status plus drain; final status `Gateway running — profile isolated-command.`; adapter invocation count 1; fake endpoint saw the command discovery and a concurrent background status probe (4 requests after click) while Tk remained responsive. |

Both targets were met: p95 GUI event-loop delay below 50 ms and no endpoint-induced stall above 100 ms.

### Regression coverage and verification

- Added `tests/test_commands.py` (8 tests): bounded serial executor ordering, duplicate/full-queue rejection, single lazy command worker and clean stop, failure/exception executes once without retry; slow-ack Tk heartbeat with immediate Executing feedback/disabled control/single execution; repeated clicks + bounded queue; concurrent status refresh preserving command result; exception failure no retry; tab closure while command runs; shutdown joining in-flight command worker; choice confirmation dialog preserved with background execution.
- Extended `tests/test_vscode_identity.py` with queued-command target replacement revalidation off the Tk thread (zero invokes reach B) and in-flight probe lock wait occurring in the worker while Tk stays responsive; existing UI race and direct target-identity tests retained.
- Existing GUI tests were adapted with `wait_for_commands()` / `wait_for_status()` and explicit `PanelWindow.shutdown()` cleanup; full suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — 275 tests OK.
- Remaining limitations: one serial worker per adapter means later commands for the same adapter wait behind a slow command (bounded by the queue capacity and adapter timeouts); commands already queued behind an active command are discarded on shutdown; direct synchronous adapter APIs remain available for non-UI callers; modal choice/form dialogs intentionally remain on the Tk main thread; command execution acknowledgement can still fail after the external action occurred, and MenuMenu never automatically retries such uncertain outcomes.
