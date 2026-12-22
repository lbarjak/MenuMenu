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
- **Networking → SSH** includes 13 curated references: Connections, Configuration,
  Diagnostics and Help & Support. Remote - SSH Settings also appears under Preferences.
  Commands are enabled only when the local bridge is active and VS Code reports their IDs
  registered. Start Bridge explicitly prepares the two known optional SSH providers if needed;
  opening the catalog itself neither scans extensions nor initiates SSH connections.
  See [VS Code integration](../menumenu_vscode/README.md#remote-ssh) for the source and exclusions.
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

## Search commands

Type in **Search commands** on an application's catalog to filter immediately by label,
canonical command ID, or full category path. Matching ignores case and allows words in any
order. Each placement is a separate result, with its complete path shown alongside the
command. Known actions that are not placed in the user's taxonomy appear as **Unplaced**;
they are not reinserted into the tree or written to the taxonomy file. Unknown references
remain searchable and disabled when opened.

Select a result or press Return to open its action page, not to invoke the action. Down
from the search field focuses the results; Escape or **Clear** restores the original tree
and its expansion state. Ctrl+F focuses search from the catalog tree or results. The query
is not persisted and the results refresh after an explicit taxonomy edit.

## Persistence and compatibility

The user taxonomy is saved atomically and independently from panel files as
`<adapter_id>-taxonomy.json` beside the UI preferences file (for example
`~/.config/menumenu/vscode-taxonomy.json`). Panel JSON schema 1 and personal-panel bindings are
unchanged. The built-in default taxonomy lives in adapter data (`menumenu_vscode/taxonomy.py`)
and remains separately restorable; core code contains no VS Code-specific logic. The same category (200) and placement (500) limits apply when editing, saving and loading.
Invalid, cyclic, duplicate or malformed taxonomy files are rejected with a clear fallback to the default
without deleting the user's file; legacy `Action.category` paths migrate as the default for
adapters without a richer preset. State fields keep the existing **Indicators** root.

Current 0.3.0 catalog capture: `menumenu-catalog-search-1000x800.png` (VS Code catalog with a
live **Search commands** query and category paths, embedded in the
[VS Code integration guide](../menumenu_vscode/README.md)). Legacy sanitized catalog/editor
captures remain in `assets/screenshots/`: `dark-catalog-900x600.png` (VS Code task catalog) and
`light-taxonomy-editor-900x600.png` (editable taxonomy at 900×600). The README uses the current
stacked 1000×800 Midnight/Daylight skin screenshots for mobile readability (see
[Visual skins](VISUAL_SKINS.md)).

## Limits

Installed-extension discovery remains out of scope. The static SSH allowlist only includes
curated commands, never arbitrary invocation or arguments. Unknown IDs stay disabled and are
preserved. Existing customized taxonomy files are never silently merged or overwritten when
new defaults are introduced; add the new SSH references in the editor, or explicitly reset
and save the default only if you intend to replace your custom organization.
