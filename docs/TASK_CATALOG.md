# Task-oriented command catalog

MenuMenu's command catalog is an **adapter-neutral presentation taxonomy** layered over the
canonical action definitions declared by each adapter. Canonical actions stay unique per
`adapter_id`/`action_id`; the taxonomy stores categories and placements that reference those
IDs, so one action can appear in several branches without copying its label, note, enabled
state or invocation.

## Using the catalog

- The **Visual Studio Code** catalog now starts from task-oriented categories such as
  *Editor & Files*, *Navigation & Search*, *Version Control*, *Build & Debug*, *Terminal*,
  *Workspace & Appearance*, *Preferences* and *MenuMenu / Connection*. Useful actions appear in
  more than one branch (for example **Toggle Panel (Ctrl+J)** under *Terminal → Integrated
  Terminal* and *Workspace & Appearance → Panels*). Original command-palette paths are not the
  sole classification.
- **Networking → SSH** is included as an intentionally empty future-discovery branch. It
  clearly says `(no cataloged commands yet)` and contains no fabricated command IDs; removing
  or hiding the category is allowed.
- Expand a category with its arrow; select a label or press **Return** in the tree to open its
  panel. Larger category panels show up to 50 references per page, with Previous and Next
  controls; no commands are discarded. Actions remain enabled/disabled consistently across every placement of the same
  canonical action. Unavailable references remain visible and disabled; unknown references are
  preserved in the saved taxonomy and can never be invoked.
- **☰ → View → Edit command catalog...** opens the keyboard-accessible editor: add, rename,
  move or remove categories (including nested categories), add/move/remove action references,
  save, cancel, or **Reset to default** in the draft and save it to restore the built-in
  organization. Return toggles a category branch, Delete removes the selected item, Ctrl+S
  saves. The editor never invokes an action and opens cleanly at small window sizes in both
  Midnight and Daylight skins. Saving a taxonomy closes that application's open
  catalog detail tabs so stale references cannot still be used; reopen them from the updated
  tree. Other applications and personal panels remain open.

## Persistence and compatibility

The user taxonomy is saved atomically and independently from panel files as
`<adapter_id>-taxonomy.json` beside the UI preferences file (for example
`~/.config/menumenu/vscode-taxonomy.json`). Panel JSON schema 1 and personal-panel bindings are
unchanged. The built-in default taxonomy lives in adapter data (`menumenu_vscode/taxonomy.py`)
and remains separately restorable; core code contains no VS Code-specific logic. The same category (200) and placement (500) limits apply when editing, saving and loading.
Invalid, cyclic, duplicate or malformed taxonomy files are rejected with a clear fallback to the default
without deleting the user's file; legacy `Action.category` paths migrate as the default for
adapters without a richer preset. State fields keep the existing **Indicators** root.

Actual sanitized UI captures are in `assets/screenshots/`:
`dark-catalog-900x600.png` (VS Code task catalog) and
`light-taxonomy-editor-900x600.png` (editable taxonomy at 900×600). The README keeps its
separate stacked Midnight/Daylight skin screenshots for mobile readability.

## Limits

Discovery of installed extensions (including real SSH commands) is a later slice. This task
adds presentation taxonomy editing only: it does not add bridge permissions, change adapter
busy/idle state, or enable arbitrary invocation. Unknown IDs stay disabled and are preserved.
