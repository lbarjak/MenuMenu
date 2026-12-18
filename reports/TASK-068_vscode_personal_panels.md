# TASK-068 — Personal panels for VS Code and Simulator

**Status: PASS.** Implemented on `feature/vscode-personal-panels` from exact verified
prototype pin `f4595468d2a48572bcbe753b842718308e4fc0e4`; `feature/core-prototype`, `main`
and the user's separate real VS Code workspace/desktop were preserved.

## Implementation

- **Branch / exact commit:** `feature/vscode-personal-panels`,
  **`b33d94b0e9f69b2fbe35eca1f69c6ee64b0e1a6f`** (normal push).
- **Core/UI:** `menumenu/ui.py` adds **File → New personal panel…**, an adapter chooser for the
  registered applications (Simulator or Visual Studio Code), creation of a schema-version-1
  personal panel bound to the selected adapter, and the existing designer driven by that
  adapter's declared `Catalog`. Controls bind only to declared catalog actions/state fields;
  add/rename/reorder/remove/move/group and inert preview use the existing designer. Save writes
  atomically and reopens in My panel; Cancel/close leaves the saved file untouched.
- **Runtime:** personal panels use the Runtime of their bound adapter rather than a hardcoded
  simulator runtime. Known enabled actions invoke through the existing Runtime and adapter
  bridge policy only; unknown or unavailable existing bindings remain visible, survive
  save/reload round-trips unchanged, and are disabled/not invokable. No arbitrary commands,
  arguments or new bridge permissions were added. Single-adapter schema 1 is preserved; no
  cross-app panel or transport rewrite. Simulator panels, settings, tabs and catalog
  exploration remain unchanged.
- **Docs:** added `docs/PERSONAL_PANELS.md` with concise create/edit/save/reopen usage steps and
  offline/unknown-binding behavior; README updated with the new File menu entry and doc link.

## Tests and evidence

- **New tests:** `tests/test_personal_panels.py` (6 tests: 3 core/storage/runtime, 3 GUI):
  schema-1 round-trip with unknown action/indicator preserved; atomic save/reload; generic fake
  adapter Runtime behavior; VS Code offline known+unknown actions disabled and not invokable;
  GUI create via adapter selection → designer add control → rename → save → reopen; Cancel
  creates no file; simulator regression still works; legacy unknown/offline bindings visible
  disabled, round-trip unchanged, editor uses selected adapter catalog.
- **Full suite (actual):** under unprivileged extracted Xvfb with private isolated HOME/XDG and
  `MENUMENU_REQUIRE_DISPLAY=1`: **`Ran 74 tests in 1.545s, OK`** (68 existing + 6 new, zero
  failures/errors/skips).
- **Headless demo (actual):** `python3 -m menumenu --headless-demo` exited **0** and printed
  `Operation: Running`, `Operation: Completed`, `Operation: Idle`.
- **Branch/preservation verification:** `feature/core-prototype` local and remote remain
  `f4595468d2a48572bcbe753b842718308e4fc0e4`; implementation branch remote tip matches exact
  `b33d94b0e9f69b2fbe35eca1f69c6ee64b0e1a6f`; no real VS Code workspace, extension
  installation, other project, installed watcher, trust or policy changes were made.

## Limits and follow-ups

Live integration with the user's actual VS Code window remains a subsequent step; this task
uses offline/mocked adapter contracts and isolated GUI tests only. The panel adapter is chosen
at creation and kept as the panel's single schema-1 binding; changing adapters means creating
a new personal panel. No next task was auto-started.
