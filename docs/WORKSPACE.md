# Workspace navigation

## Design decisions

- A tab's natural width never shrinks as more tabs are opened.
- **Wrap into rows** is the default overflow behavior. **Scroll horizontally** is an explicit user preference, stored separately from panel documents.
- Rows retain source order; selecting a tab does not rotate rows.
- A permanent square hamburger tab anchors the left side of the tab strip and selects Home directly. It has no close glyph.
- Home contains a horizontal File, Panel, View, Simulator and Open tabs menu, an About navigation item, application and panel launchers, and an Exit button at the bottom. The logo and optional local MP3 playback are on the About tab. Other tabs replace Home completely but clicking the hamburger tab always returns to it without closing them. The horizontal menu switches directly between adjacent menus on a single click.
- Every application and panel tab has an adjacent close region (×), drawn on the same surface as the label. Closing is immediate, without confirmation, and does not delete saved layouts or execute actions. Closing the active tab selects its neighbor, or shows Home when no tabs remain.
- Applications, their extensions, and catalog items have stable, namespaced identities.
- A tree's disclosure arrow expands or collapses a branch. Selecting its text opens the corresponding view in a tab; it does not execute an action. Opening an already-open item selects the original tab.
- Catalogs support exploration. Personal panels support day-to-day operations. They remain separate.
- Catalog search filters action labels, IDs and paths; results navigate to action pages, never invoke actions. Multiple placements are separate results and unplaced canonical actions remain searchable without changing the saved taxonomy.
- Adapter capabilities are not specific to VS Code or any future integration.
- Individual action pages can show optional adapter-provided guidance at the bottom, and can include related catalog actions directly below the primary control. Category pages also show notes for their actions. Catalog notes are compact single-line summaries by default with a **Show notes** toggle that expands the full text; this keeps action/field pages fitting in small windows while preserving all guidance. Notes are informational, and related actions are separately invoked, never executed automatically.
- The status bar is read-only and selectable. Copy selected text with Ctrl+C, select all with Ctrl+A, or right-click and choose Copy status to copy the entire message.

## First implementation

The simulator provides a demonstrator for the catalog. Home exposes the simulator and the existing personal panel. Its catalog groups actions and state fields and opens a control panel for either a group or a leaf. State updates propagate across open panels. Closing a tab does not delete a panel or change application state.

The VS Code reference module registers a second application under Applications through the generic composition root. Its categories can have multiple levels, and its tabs are namespaced by adapter ID. It is usable without changing simulator tabs. The Hermes Agent module uses the same composition path with its own catalog, panels and optional local gateway/CLI services; neither external application is required for the Simulator or core workspace. Multiple independently saved personal panels (one adapter per panel) can now be opened in separate tabs and reopened from Home. Individual add-on catalogs, multi-application bindings within a single personal panel, tab ordering, pinning and full session restoration, and a production adapter protocol are follow-up work. The initial renderer remains Tkinter.
