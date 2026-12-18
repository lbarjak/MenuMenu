# Personal panels

Personal panels are ordinary MenuMenu panel files bound to exactly one registered adapter
(either **Simulator** or **Visual Studio Code**). The core does not contain VS Code-specific
editor logic: each adapter supplies its own catalog of actions and state fields, and the
designer binds controls only to declared catalog entries.

## Create a personal panel

1. Open the Home page and choose **☰ → File → New personal panel…**.
2. Select **Simulator** or **Visual Studio Code** in the adapter chooser.
3. A designer opens for a new panel bound to that adapter. Add groups and controls, then choose
   an action or indicator from the selected adapter's catalog in the control dialog.
4. Use **Add group**, **Add control**, **Edit selected**, **Move up/down**, **Move to group**
   (`Move to group`), **Remove selected** and the title/column fields to arrange the panel.
   The live preview is inert: preview buttons never execute actions.
5. **Save layout** writes the panel atomically to the panel file and reopens it in My panel.
   **Cancel** (or closing the designer) discards all changes without touching the saved file.
6. Later, **☰ → File → Open panel…** opens any saved personal panel without hand-editing JSON;
   **☰ → Panel → Edit layout…** reopens the designer using the panel's bound adapter catalog.

## Offline, unknown and unavailable bindings

- Panels can be created and edited offline. Connection status is evaluated by the selected
  adapter at runtime; disconnected known actions stay visible but disabled.
- If a saved panel references an action or state field that the adapter no longer declares, the
  binding remains visible, is disabled (or shows `Unavailable` for indicators), survives
  save/reopen round-trips unchanged, and cannot be invoked. Editing it in the control dialog
  shows it as an unavailable binding so the user can deliberately replace or remove it.
- Known enabled actions invoke only through the existing `Runtime` and the adapter's own
  authorization/bridge policy. No arbitrary command, argument or new permission is accepted by
  the designer; schema version 1 keeps one adapter per panel and no cross-application binding.

## Storage

`File → New personal panel…` saves to a collision-safe per-adapter file under the MenuMenu
config directory (`$XDG_CONFIG_HOME/menumenu/`, for example `vscode-personal.json`, then
`vscode-personal-2.json`), while `Save panel as…` lets the user choose another `.json` path.
New-panel saves never silently replace an existing file, including on a first-write race; an
explicit **Replace existing panel?** confirmation is required before overwriting an existing
path, and Cancel or a failed save keeps the designer open with the draft intact. Existing
saved panels still open and edit normally. Existing simulator panels, preferences, catalog
exploration and tabs are preserved.
