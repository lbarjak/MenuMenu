# Workspace navigation

## Design decisions

- A tab's natural width never shrinks as more tabs are opened.
- **Wrap into rows** is the default overflow behavior. **Scroll horizontally** is an explicit user preference, stored separately from panel documents.
- Rows retain source order; selecting a tab does not rotate rows.
- One hamburger menu anchors the left side of the tab strip; the existing File, Panel, View and Simulator menus and the all-tabs list are available inside it.
- Home is the initial and fallback page, not a tab. An active tab completely replaces Home, including its branding header. Home can be reached from the hamburger menu without closing open tabs.
- Every tab has an adjacent close button (×). Closing is immediate, without confirmation, and does not delete saved layouts or execute actions. Closing the active tab selects its neighbor, or shows Home when no tabs remain.
- Applications, their extensions, and catalog items have stable, namespaced identities.
- A tree's disclosure arrow expands or collapses a branch. Selecting its text opens the corresponding view in a tab; it does not execute an action. Opening an already-open item selects the original tab.
- Catalogs support exploration. Personal panels support day-to-day operations. They remain separate.
- Adapter capabilities are not specific to VS Code or any future integration.

## First implementation

The simulator provides a demonstrator for the catalog. Home exposes the simulator and the existing personal panel. Its catalog groups actions and state fields and opens a control panel for either a group or a leaf. State updates propagate across open panels. Closing a tab does not delete a panel or change application state.

Tab ordering, pinning and session restoration, richer adapter-provided hierarchies, and a production adapter protocol are follow-up work. The initial renderer remains Tkinter.
