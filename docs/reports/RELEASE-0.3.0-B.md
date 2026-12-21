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
- FAIL / OPEN — With Keyboard Shortcuts active, Toggle Integrated Terminal returned success but the terminal panel was not visible in the screenshots. Toggle Panel followed by Toggle Integrated Terminal also produced acknowledgements without a visible panel change. The existing workaround was inconclusive in this run.
- Code review — The bridge awaits `api.executeCommand(request.id)` and returns success on resolution. This acknowledges command completion without checking panel visibility. Focus, timing and window identity remain unproven hypotheses.

## Remaining checks

1. Compare native and bridge terminal toggles in the same isolated window, first with a file editor and then Keyboard Shortcuts. Record initial state, request, acknowledgement and settled visible state separately. Use native terminal creation for the baseline. Do not expand the command allowlist.
2. Exercise Stop Bridge, personal panels, catalog search, multiple windows and stale targets. Distinguish direct bridge tests from end-to-end MenuMenu tests.
3. Check both skins at 730 × 650 and 1000 × 800, resize, tabs, long labels and responsiveness with slow or unavailable endpoints.
4. Save results after each group. Preserve local evidence privately. Verify ownership before closing isolated test processes. Do not reset the test workspace or publish private screenshots.
5. Run regression tests and CI after any changes. Clean installation, upgrade and final acceptance remain separate release checks.
