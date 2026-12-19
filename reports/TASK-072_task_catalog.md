# TASK-072 — Multi-level, multi-placement task-oriented command catalog

**Status: PASS.** Implementation is published on `feature/task-oriented-catalog` from the
exact pin `09bae6a352fab96bec9f0ad70762d1dd89fa8d00`; the task-branch report is the sole
commit on `task/072-task-catalog` based on the pinned assignment
`1bc662739b8a1753e74b72ab6bb2b15987e2f0be`.

## Baseline and deliverable

- **Exact source pin:** `09bae6a352fab96bec9f0ad70762d1dd89fa8d00` (visual skins and stacked
  README; 80 tests).
- **Implementation branch:** `feature/task-oriented-catalog`, exact commit
  **`1cf924a04be411a5db5e8b9554f1c9def687a677`** (normal push; verified by `ls-remote`).
- **Report branch:** `task/072-task-catalog`; this file is its only commit, directly based on
  the pinned assignment commit. `main`, `feature/visual-skins`, existing branches, installed
  watcher, trust/policy and other projects were preserved.

## What was implemented

1. **Adapter-neutral taxonomy (`menumenu/taxonomy.py`)**: a strict declarative document
   (`menumenu_taxonomy_v1`) with stable category IDs and parent links of arbitrary practical
   depth, plus independent placement IDs referencing canonical `action_id` values. Canonical
   action definitions stay unique in the adapter `Catalog`; placements copy no
   label/description/note/state/invocation. Validation rejects duplicate category/placement IDs,
   duplicate placements of one action in the same category, unknown parents/categories, cyclic
   parent chains, malformed fields and invalid labels. Placement removal never removes the
   canonical action or its other placements; unknown references are preserved as data.
2. **Default taxonomy and migration**: `default_taxonomy(catalog)` uses an adapter-provided
   presentation preset or migrates legacy `Action.category` paths as a compatibility fallback
   (including the existing `actions` root and legacy group IDs for the simulator/external
   adapters). The simulator keeps its actions, indicators, bindings and behavior.
3. **Task-oriented VS Code preset (`menumenu_vscode/taxonomy.py`)**: all 18 declared commands
   are grouped into task categories (*Editor & Files*, *Navigation & Search*, *Version
   Control*, *Build & Debug*, *Terminal*, *Workspace & Appearance*, *Preferences*,
   *MenuMenu / Connection*) plus the intentionally empty future *Networking → SSH* branch,
   clearly labeled `(no cataloged commands yet)` with no fabricated SSH IDs. Useful multiple
   placements include **Toggle Panel (Ctrl+J)** under *Terminal → Integrated Terminal* and
   *Workspace & Appearance → Panels*, integrated terminal under both Terminal and Panels,
   Explorer/Search also under Panels, and Color Theme under Preferences and Appearance. The
   command-palette hierarchy is not the sole classification. Existing help notes and related
   actions remain; core has no VS Code-specific logic.
4. **Catalog UI (`menumenu/ui.py`)**: category nodes can contain child categories and
   references; selecting a category or reference (or pressing **Return** in the tree) opens a
   page whose controls bind through canonical action IDs, so all placements of one action share
   enabled/disabled state and invocation. Unknown or unavailable references remain visible,
   disabled and non-invokable. Empty categories show a clear no-cataloged-commands message.
   Tabs, related actions, panel bindings, adapter lifecycle and both visual skins are preserved.
5. **Editable user taxonomy**: **☰ → View → Edit command catalog...** opens a keyboard-accessible
   editor supporting add/rename/move/remove category (including nested parent moves with cycle
   rejection), add/move/remove action reference, multiple placements, save, cancel and
   **Reset to default** in the draft then save to restore the built-in organization. Return
   toggles category branches, Delete removes the selected item, Ctrl+S saves. The editor never
   invokes actions and remains clear at 900×600 in both skins.
6. **Independent persistence**: user taxonomy is written atomically and independently from
   panel files as `<adapter_id>-taxonomy.json` beside UI preferences. Panel JSON schema 1 is
   unchanged and panel bytes stay unchanged across taxonomy edits. Invalid/malformed user files
   fall back to the default without deleting the file.

## Verification

- **Isolated full GUI suite** (private Xvfb, `MENUMENU_REQUIRE_DISPLAY=1`, `python3 -m unittest
  discover -s tests`): **`Ran 92 tests in 2.354s, OK`**, no failures/errors/skips. New
  `tests/test_taxonomy.py` adds 12 tests covering the VS Code preset and multiple placements,
  empty SSH branch, legacy migration, cycle/duplicate/unknown-path rejection, arbitrary depth
  edit/rename/move, multi-placement removal, unknown reference preservation, independent atomic
  file round-trip, default restoration, catalog tree rendering, shared state/invocation, keyboard
  Return navigation, editor save/cancel/reset, unavailable disabled references, invalid-file
  fallback, both skins and small-window layout/editor keyboard behavior. Three existing VS Code
  UI tests were updated from the old command-palette hierarchy to the new task-oriented
  placements; the simulator/legacy tests passed unchanged.
- **Headless demo:** `python3 -m menumenu --headless-demo` exited **0** printing
  `Operation: Running`, `Operation: Completed`, `Operation: Idle`.
- **Actual sanitized GUI captures** (no personal data): `assets/screenshots/dark-catalog-900x600.png`
  and `assets/screenshots/light-taxonomy-editor-900x600.png`; README retains its separate
  stacked Midnight/Daylight skin screenshots for mobile readability.
- **Documentation:** `docs/TASK_CATALOG.md` with usage, persistence, compatibility, screenshots
  and limits; concise README usage paragraph added.

## Operational recovery and monitor finding

- **Why the handoff did not wake:** the watcher had claimed TASK-072 at `2026-12-19T08:05:10Z`
  (ledger `handoff_claimed`, job file written, status `executing` at 08:05:14Z) and then exited
  normally after the one-shot handoff. However it had been started as a background process
  without the Hermes completion-wake (`notify=true`/pty) flag, so its exit produced no session
  wake; because a continuous watcher intentionally exits after handing off one job, no watcher
  process remained. Recovery used the existing claimed job bytes and existing approval
  provenance — no second claim, no ledger mutation, no report/claim fabrication.
- **Independent monitor defect:** `health_check` in the installed reliability layer treats any
  `executing` status as non-stale regardless of age (`if age > stale_seconds and state not in
  ("executing",)`), so a frozen execution older than the task's `max_runtime_seconds` (1200 s)
  is reported `ok=true` with no problem/episode. A correct check should read the claimed job's
  runtime bound and flag an over-limit unchanged `executing` status as a stale/over-runtime
  health problem (with a new episode ID). Per TASK-072's preserve-installed-watcher/trust scope,
  this report records the exact defect for a separately authorized monitor fix; no installed
  watcher, policy or trust file was changed here.

## Limits and scope boundary

Presentation taxonomy only: no installed-extension or SSH discovery, no new bridge permissions,
no arbitrary command invocation, no panel schema/taxonomy migration beyond legacy default
fallback, and no change to adapter authentication. Unknown/unavailable references remain
disabled and preserved. No real user desktop, live editor windows, installed watcher, trust or
policy files, or other projects were touched. The report commit is verified by the task ack
and supervisor outbox flow; no next task is started automatically.
