# Architecture — prototype milestones

MenuMenu is a software HMI: the controlled application owns capabilities and state; the user owns the visual layout. The 0.3.0 release candidate includes an editable multi-placement [task catalog](TASK_CATALOG.md), [personal panels](PERSONAL_PANELS.md), [visual skins](VISUAL_SKINS.md), and optional Visual Studio Code and Hermes Agent sibling integrations.

## Separation of concerns

| Component | Responsibility |
| --- | --- |
| `menumenu.model` | Immutable, versioned panel document and layout editing |
| `menumenu.adapter` | Application-neutral catalog, status snapshot, action invocation and application registration |
| `menumenu_vscode` | Optional sibling package with an external VS Code reference adapter and extension |
| `menumenu_hermes` | Optional sibling package with the Hermes Agent read-only/confirmed-operation adapter |
| `menumenu.runtime` | Bind controls to the adapter; determine availability and display values |
| `menumenu.storage` | Validate and atomically save declarative JSON |
| `menumenu.ui` | Native desktop panel and visual tree editor |
| `menumenu.simulator` | Reference fake application, not a special case in the model or runtime |

The simulator is currently in-process. The GUI composition root instantiates it; the data model and runtime do not import it. The first external integration is registered in the entry point via the application-neutral adapter contract. Its experimental Unix-socket transport is confined to the sibling package; production adapter transport and plugin discovery remain deferred. No network listeners, arbitrary shell commands, or global input emulation are included.

## Panel document

Schema version 1 includes one adapter identifier, a title, an explicit fixed column count, and an ordered array of groups. A group has a stable unique ID, a label, and an ordered array of controls. Each control has its own stable ID, display label, kind, and binding ID. The binding is not executable code. Multiple controls may bind to the same capability.

The current layout is intentionally simple: groups have fixed relative grid positions and controls have fixed positions within a group. Resizing does not change order or automatically add/remove groups. The user explicitly changes position by editing the document. Nested groups and freeform placement are deferred.

An unavailable, disconnected, or unknown adapter binding remains in the document and in the layout. The visual runtime changes enabled state or a status value, not widget identity or order. The designer works on an immutable draft; closing or cancelling it discards changes. Its live preview shares the panel control renderer, but receives no invocation callback or live adapter reference. Indicators display sample values. Invalid draft fields retain the last valid preview and display a validation hint.

## Adapter contract

An adapter supplies:

- A catalog containing stable action IDs with human-readable labels, descriptions, and optional hierarchical categories, and stable state-field IDs.
- A snapshot containing a connection flag, currently enabled action IDs, and field values.
- An invocation result indicating success/failure and a human-readable message. A snapshot may also carry a transient `notice` and an optional monotonic `notice_revision`; the UI publishes notice changes only when the revision changed (or, for older adapters without revision tracking, when the text changed), and replaces the status bar only if it still shows that adapter's previous notice. This keeps background completions race-free (including consecutive identical completion messages) without application-specific UI logic.

The runtime checks both the catalog and snapshot before invoking. The adapter must independently validate availability at execution time because state can change between the checks.

State fields may additionally declare `tone_map`: an ordered tuple of `(pattern, tone)` where `pattern` is matched against the displayed value with shell-style wildcards and `tone` is one of `success`, `info`, `warning`, `danger`, `muted` (unknown tones fall back to the normal foreground). The UI colors matching indicator values in both compact catalog pages and personal panels using the active skin palette; this semantic status presentation is entirely adapter-neutral and is reapplied when the skin changes. State fields without `tone_map` keep their existing styling.

Choice actions may select adapter-owned targets beyond model inventories (for example scheduled jobs): the adapter supplies choices from validated local state, the core shows the generic searchable selector and explicit confirmation, and the adapter performs the state change on a bounded background worker, verifies it, and reports verified or uncertain outcomes through notices. No scheduler- or application-specific logic is added to the core.

A state field may also set `progress=True` for percentage-style values such as `"42%"` or `"Unavailable"`. The core then renders a reusable compact horizontal progress meter immediately beside the value (6 px spacing) in compact catalog rows and inside personal-panel cards; the meter value is parsed from the percentage text (clamped 0–100), is empty for non-percent/unavailable text, and uses skin-defined semantic meter styles matching any `tone_map` tone. No adapter-specific meter logic lives in the core, and the displayed text remains the authoritative value (so `Unavailable` is never shown as `0%`).

Actions may carry optional `related_state_fields` metadata naming declared state field IDs. Catalog category and action pages render those fields together with the associated actions using the compact label/value rows; the rule is adapter-neutral and the same action may appear in several taxonomy placements. Unknown field IDs are ignored, duplicate fields are shown once, and an adapter that declares no related state fields keeps the existing action-only pages. Personal panels keep their own card layout.

### Choice actions and favorites

An `Action` may declare `kind="choice"`. The UI then opens a generic searchable selection dialog instead of calling `Adapter.invoke(action_id)` directly. The adapter optionally supplies `choices(action_id) -> tuple[Choice, ...]` and performs the confirmed selection through `invoke_choice(action_id, choice_id) -> Result`. An adapter that can distinguish an unavailable/incomplete inventory from a valid empty one may also implement `choice_inventory(action_id) -> ChoiceInventory(choices, available, complete)`; normal dialogs keep using `choices()`, while legacy-favorite migration consults `choice_inventory()` and accepts an inventory as evidence of absence only when it is both available and complete. `Choice` carries an opaque stable ID, label, detail and optional group; the core validates and displays them, deduplicates IDs and shows the selected label/group/detail in a confirmation dialog before invoking. `favorites_only=True` restricts a choice action to user favorites.

Favorites are MenuMenu user preferences stored under `favorite_choices` by adapter ID and adapter-neutral favorite domain (`Action.favorite_domain`, falling back to the action ID when absent; related choice actions such as Choose Model and Use Favorite Model declare the same domain). Storage is bounded and sanitized (including control-character removal), never adapter configuration or extra permissions; domain isolation prevents unrelated choices from sharing favorites. Legacy adapter-level favorites are migrated only when the destination is unambiguous (a single current domain or membership in exactly one domain's choices); every current domain inventory must be complete, where an empty collection is valid evidence of absence but an exception/malformed result is unavailable and defers migration without rewriting legacy entries. Ambiguous or unknown entries are preserved in a private `_legacy` archive rather than guessed, migration overflow is archived instead of truncated, and deferred entries remain eligible for a later safe attempt. The dialog lets users search choices (label/group/id), filter by choice group through a generic group selector, mark or unmark favorites, sorts favorites first and preserves saved favorite metadata so quick-access favorites remain available if an adapter's current inventory is temporarily empty. Choice actions work in catalog pages and personal panels; adapters that do not declare choice actions or methods remain unchanged. Inspection-only choice actions (for example sessions/profiles) may update adapter-local selection state without mutating the controlled application, while still using this shared dialog and confirmation path.

### Guarded resource inventories and optional controls

Application adapters may expose independent catalog categories for optional
resource management (for example Hermes Skills, Tools and MCP Servers). The core
UI stays application-neutral: categories, action on-demand choice lists and
selected-item state fields use the existing taxonomy, searchable/group-filtered
generic choice dialog, compact rows, scrollable responsive pages and semantic
tones. Read-only inspection choices carry no confirmation; state-changing
choices use `Action.confirm_text` to confirm the target and scope.

Discovery and mutations stay in the adapter behind fixed interfaces and bounded
background workers so the Tk thread never performs filesystem scans, CLI calls or
SQLite work. Adapters must never start a server, execute a tool, load third-party
code or send prompts merely to populate a list; unknown runtime/connection or
dependency state is shown explicitly instead of inferred. Mutation flows
revalidate current state immediately before applying, change only the documented
setting for the identified profile/scope, read actual persisted state back,
report verified or unverified outcomes explicitly, preserve running sessions, and
never retain or display credentials, URLs, arguments or environment values.
Reusable helpers for these patterns live in application-specific modules (for
example `menumenu_hermes/resources.py`) rather than in the core.

### Form and directory-selection capabilities

An `Action` may declare `kind="form"`. The core renders the generic compact `FormDialog` backed by `Adapter.form_spec(action_id) -> FormSpec` and submits validated field values through `Adapter.invoke_form(action_id, values) -> Result`. `FormSpec` declares ordered `FormField`s of kind `text`, `directory` (text entry plus the reusable `choose_directory` browser helper) or `select` (bounded `Choice` options with optional blank `empty_label`), required flags, defaults, bounds and help text. The core never interprets field values; adapters validate directory existence, profiles, tokens and executable paths on the background/action side and return results or sequenced notices.

When `FormSpec.saved_label` is non-empty, the dialog can save, load, edit and remove named definitions in MenuMenu `preferences.json` under `saved_forms` (keyed by adapter ID and action ID, bounded and sanitized, rejecting credential-shaped field names). Removing a saved definition edits only MenuMenu preferences and never touches application files or directories. This capability is adapter-neutral and intended for future integrations such as scheduled-job creation/editing; application-specific validation and execution remain in the adapter. A form action's optional `Action.confirm_text` is used by the generic choice confirmation when an action needs tailored confirmation wording.

Future external protocol proposals should preserve the contract while supporting asynchronous state updates, request IDs, errors, timeouts, version negotiation, and explicit local authentication. Expose only declared capabilities; imported layouts must never cause execution on load. Local IPC should be preferred initially. No LAN exposure by default.

## Future capability: Show me (deferred design requirement)

MenuMenu should be able to reveal where an action lives in the controlled application's own interface, including nested menus, rather than merely execute the action. This is an optional educational capability, not a requirement for every adapter. It must be planned into the versioned adapter protocol before that protocol is finalized; no implementation is included in the initial milestone.

### Contract boundary

- Keep action identity independent of screen coordinates, labels and presentation. Associate an optional reveal capability with the same stable action ID used for execution.
- Distinguish **Execute** from **Show me**. Reveal requests must not invoke the final action. They can open the target window, navigate intermediate UI levels, and optionally highlight the destination; the user remains responsible for the final activation.
- Discover reveal support and current availability per action at runtime. Older or unsupported adapters remain valid, and unsupported reveal requests have an explicit result rather than silently executing the action.
- Design asynchronous results with request IDs, progress, cancellation, timeouts, and clear success/failure/unsupported outcomes. Validate the target application instance, window and context before interacting. Keep any platform-specific navigation data within the adapter or optional driver, not in the panel document.
- The UI must be able to offer a separate discoverable reveal gesture or control without changing the meaning of an ordinary action click. No final UI gesture is fixed yet.

### Implementation preference

1. Use an application-provided navigation or reveal API where available.
2. Use semantic accessibility navigation (e.g. Linux AT-SPI) when the application exposes the needed elements.
3. Consider OS-authorized input simulation only as an explicitly enabled fallback (e.g. X11 XTEST or the Wayland Remote Desktop portal). Do not treat coordinate recording as portable or reliable.

Input simulation must start only in response to an explicit user reveal request, with the necessary desktop permission. Verify each intermediate navigation step, stop on unexpected state or user interruption, and never blindly click a final destination. Do not seize or lock the user's pointer; return control immediately. Restoring the pointer is optional only if it will not dismiss the revealed UI or interfere with the user's input. No global input emulation, additional permissions, or automatic execution are enabled by this design decision.

Technical references: [AT-SPI Action interface](https://gnome.pages.gitlab.gnome.org/at-spi2-core/libatspi/iface.Action.html), [XDG Remote Desktop portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html), and [xdotool](https://github.com/jordansissel/xdotool). These are candidate mechanisms, not selected dependencies.

## Technology decisions

Python and Tk provide a small, native proof of concept that can be run with stock Linux distro packages. This is not a permanent commitment to Tk. The toolkit is isolated in the UI module. We will evaluate Qt/QML or a web-rendered desktop frontend when the interaction model is better understood.

The layout is stored as data, not generated executable source. User-editable documents do not contain Python, JavaScript, or arbitrary shell commands.

## Skinnable appearance (implemented baseline and future design requirements)

The visual appearance must be replaceable without changing panel documents, adapter bindings, action behavior, or the workspace's tab identities and ordering. The initial Tk renderer is a prototype, not the permanent theme API.

- Keep theme tokens (colors, typography, spacing, borders, icons, and control states) separate from behavioral and layout logic. Centralize styling in the presentation layer; avoid introducing new hard-coded styling in feature code where a shared token or style can be used.
- Support built-in themes and user-installed, shareable skins through a documented, versioned declarative format. Skins may change appearance, but must not execute code, alter action bindings, or silently rearrange controls.
- Preserve legibility, keyboard focus, hover, disabled and active states, and distinguish selected tabs and actionable controls in every skin.
- Store the selected skin as an application preference separate from panel files. Provide a safe default and fall back to it if a skin cannot be loaded or validated.
- Allow future renderers to implement the same visual token semantics without depending on Tk-specific style names. The exact skin format, editor, and selection UI will be designed later.

The 0.2.0 baseline and 0.3.0 release candidate implement built-in Midnight and Daylight palettes, live selection and independent persisted preferences. A user-installed declarative skin format and editor remain deferred.

## Prior art

Bitfocus Companion's versioned module boundary and its distinction between actions and feedback are important architectural references. FUXA is a reference for visual editing and binding controls to live values. Gridstack.js is a candidate if a web-based layout editor is later selected. See the repository's acknowledgments for other references. No third-party project source code has been copied into this milestone.

## Acceptance criteria

The same control remains visible and in the same position while adapter state changes.
The sample panel can be edited without editing JSON, saved, reopened, and invoked.
Unknown bindings are disabled; a missing adapter does not cause controls to disappear.
The core can be tested without any display or target application. VS Code is not a dependency.
