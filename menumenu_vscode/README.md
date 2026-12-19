# MenuMenu for Visual Studio Code — reference integration

This is an independent sibling module of `menumenu/`. It uses the same application registration, adapter contract and catalog renderer as other integrations. No VS Code installation is required for the core or its simulator.

## Local Linux trial

From the repository root, with the VS Code `code` launcher available:

```bash
code --new-window --extensionDevelopmentPath="$PWD/menumenu_vscode/extension"
```

The resulting **Extension Development Host** loads the MenuMenu extension automatically after startup. It advertises a private lifecycle endpoint, but regular commands are disabled until Start Bridge is explicitly invoked.

In a separate terminal at the repository root:

```bash
python3 -m menumenu
```

On Home, select **Applications → Visual Studio Code → MenuMenu / Connection → MenuMenu: Start Bridge** when the page reports **Bridge ready — start required**. Under **Workspace & Appearance → Window**, **Developer: Reload Window** requests a VS Code window reload; after the replacement host appears, click Start Bridge again. The commands also remain available from the native Command Palette. Expand a category with its arrow, or click its label to open a group tab. For an individual command, open its tab and click the action button. The task-oriented catalog groups native commands without requiring the keyboard-driven palette in VS Code. Try **Navigation & Search → Explorer**, **Preferences → Settings**, or **Terminal → Integrated Terminal → Toggle Integrated Terminal**.

The catalog is available even when VS Code is not connected. The connection state and action availability refresh automatically. Choose **MenuMenu: Stop Bridge** in VS Code to disable regular commands while retaining the local lifecycle endpoint. All endpoints close when the extension host closes normally. When upgrading an older bridge, MenuMenu displays **Connected — older bridge; reload the VS Code window manually**. The previous bridge cannot accept the new lifecycle commands. Reload the VS Code development host manually once so the new startup mechanism is loaded.

No Node.js packages need to be installed separately for the extension host; it already provides the Node runtime.

## Scope and limitations

- A curated trial of 17 built-in commands, a bridge-start action and 13 SSH-related commands. All use the no-argument command interface. This is not the complete VS Code command catalog; no automatic add-on enumeration is performed.
- The Python module and the VS Code extension share a catalog manifest, `extension/commands.json`. The adapter exposes stable native command IDs, with a separate editable task-oriented taxonomy.
- One VS Code development host with the bridge extension at a time. Multiple live lifecycle endpoints are considered ambiguous and disable actions; close the other development host(s). A change in the detected target during invocation is rejected.
- Local desktop only; the same Linux user and session must run both applications, with a private `XDG_RUNTIME_DIR`.
- The lifecycle listener starts when the extension activates; until explicitly started, only the Start Bridge action is enabled. The bridge uses private, per-instance Unix sockets and a bounded version-1 JSON-line request/response protocol. Requests contain no executable script or command arguments. The extension independently enforces its allowlist; no network listener is created.
- Except for Reload Window (request acceptance before the connection closes), an acknowledgement indicates that VS Code's command API returned successfully, not that focus or editor state has been independently verified. Some commands open dialogs or pickers; an acknowledgement timeout has an uncertain outcome and is never automatically retried.
- The native VS Code window can remain on another monitor; no input simulation or window focus manipulation is included.
- Personal panels can be edited and saved for the VS Code adapter. Cross-application personal panels, extension discovery, packaging, and the production adapter protocol remain future work.

## Remote SSH

The default **Networking → SSH** taxonomy groups explicit command IDs verified from the
installed Remote - SSH 0.128.0 and Remote Explorer 0.5.0 extension manifests:

- **Connections:** Connect to Host, Connect Current Window to Host, New Window on Active Host, Open Web UI.
- **Configuration:** Open SSH Configuration File, Open SSH Config File (Remote Explorer), Add New SSH Host, Settings (also under Preferences).
- **Diagnostics:** Show Log.
- **Help & Support:** Help, Get Started with SSH, Report Issue, Provide Feedback.

These are native interactive VS Code commands, not shell scripts. Connection requests occur only in response to explicit command invocation; VS Code controls
any subsequent prompts and interactions.
Availability depends on the active bridge and the registered commands; an acknowledgement
does not guarantee an SSH connection or successful remote operation. Reload an existing
development host and explicitly start its bridge after upgrading the extension's manifest.
Missing commands remain disabled; the absence of an extension does not hide the catalog.

When **Start Bridge** is explicitly invoked in either MenuMenu or VS Code, the bridge asks
VS Code to activate the two known optional SSH providers if available and not already active.
This does not enumerate, install, enable, or invoke commands from extensions. The bridge
acknowledges immediately and reports **Connected — preparing SSH providers...** while the
activation runs. Built-in commands remain usable; SSH actions enable only after their IDs
are registered and advertised in status. Missing or failing providers do not disable built-in
commands. Repeating Start Bridge while activation is pending does not launch a second activation.
Existing customized taxonomy files retain their layout; add new references in the editor.

The server uninstall/kill commands (`opensshremotes.cleanDevBox`,
`opensshremotes.cleanRemoteServer`, `opensshremotes.cleanCurrentRemoteServer`,
`opensshremotes.cleanLocalServer`) and `opensshremotes.clearAllSessionHints` are deliberately
not in the bridge allowlist for this slice. No unverified disconnect command was invented.
Remote commands were verified with a mock host; real desktop/connection testing remains separate.

## Technical references

- [VS Code commands API](https://code.visualstudio.com/api/extension-guides/command)
- [Default keyboard shortcuts and command identifiers](https://code.visualstudio.com/docs/reference/default-keybindings)
- [Extension anatomy](https://code.visualstudio.com/api/get-started/extension-anatomy)

All integration code is original and uses the documented VS Code API.
