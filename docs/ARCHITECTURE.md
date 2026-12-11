# Architecture — initial milestone

MenuMenu is a software HMI: the controlled application owns capabilities and state; the user owns the visual layout.

## Separation of concerns

| Component | Responsibility |
| --- | --- |
| `menumenu.model` | Immutable, versioned panel document and layout editing |
| `menumenu.adapter` | Application-neutral catalog, status snapshot, action invocation contract |
| `menumenu.runtime` | Bind controls to the adapter; determine availability and display values |
| `menumenu.storage` | Validate and atomically save declarative JSON |
| `menumenu.ui` | Native desktop panel and visual tree editor |
| `menumenu.simulator` | Reference fake application, not a special case in the model or runtime |

The simulator is currently in-process. The GUI composition root instantiates it; the data model and runtime do not import it. The external adapter transport and plugin discovery have not yet been implemented. No network listeners, shell command execution, or global input emulation are included.

## Panel document

Schema version 1 includes one adapter identifier, a title, an explicit fixed column count, and an ordered array of groups. A group has a stable unique ID, a label, and an ordered array of controls. Each control has its own stable ID, display label, kind, and binding ID. The binding is not executable code. Multiple controls may bind to the same capability.

The current layout is intentionally simple: groups have fixed relative grid positions and controls have fixed positions within a group. Resizing does not change order or automatically add/remove groups. The user explicitly changes position by editing the document. Nested groups and freeform placement are deferred.

An unavailable, disconnected, or unknown adapter binding remains in the document and in the layout. The visual runtime changes enabled state or a status value, not widget identity or order. The designer works on an immutable draft; closing or cancelling it discards changes. Its live preview shares the panel control renderer, but receives no invocation callback or live adapter reference. Indicators display sample values. Invalid draft fields retain the last valid preview and display a validation hint.

## Adapter contract

An adapter supplies:

- A catalog containing stable action IDs with human-readable labels and descriptions, and stable state-field IDs.
- A snapshot containing a connection flag, currently enabled action IDs, and field values.
- An invocation result indicating success/failure and a human-readable message.

The runtime checks both the catalog and snapshot before invoking. The adapter must independently validate availability at execution time because state can change between the checks.

Future external protocol proposals should preserve the contract while supporting asynchronous state updates, request IDs, errors, timeouts, version negotiation, and explicit local authentication. Expose only declared capabilities; imported layouts must never cause execution on load. Local IPC should be preferred initially. No LAN exposure by default.

## Technology decisions

Python and Tk provide a small, native proof of concept that can be run with stock Linux distro packages. This is not a permanent commitment to Tk. The toolkit is isolated in the UI module. We will evaluate Qt/QML or a web-rendered desktop frontend when the interaction model is better understood.

The layout is stored as data, not generated executable source. User-editable documents do not contain Python, JavaScript, or arbitrary shell commands.

## Prior art

Bitfocus Companion's versioned module boundary and its distinction between actions and feedback are important architectural references. FUXA is a reference for visual editing and binding controls to live values. Gridstack.js is a candidate if a web-based layout editor is later selected. See the repository's acknowledgments for other references. No third-party project source code has been copied into this milestone.

## Acceptance criteria

The same control remains visible and in the same position while adapter state changes.
The sample panel can be edited without editing JSON, saved, reopened, and invoked.
Unknown bindings are disabled; a missing adapter does not cause controls to disappear.
The core can be tested without any display or target application. VS Code is not a dependency.
