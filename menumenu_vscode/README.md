# MenuMenu for Visual Studio Code — reference integration

This is an independent sibling module of `menumenu/`. It uses the same application registration, adapter contract and catalog renderer as other integrations. No VS Code installation is required for the core or its simulator.

## Local Linux trial

From the repository root, with the VS Code `code` launcher available:

```bash
code --new-window --extensionDevelopmentPath="$PWD/menumenu_vscode/extension"
```

In the resulting **Extension Development Host** window, open the Command Palette (Ctrl+Shift+P), choose **MenuMenu: Start Bridge**, and wait for the notification.

In a separate terminal at the repository root:

```bash
python3 -m menumenu
```

On Home, select **Applications → Visual Studio Code**. Expand a category with its arrow, or click its label to open a group tab. For an individual command, open its tab and click the action button. Try **View → Sidebar → Explorer**, **Preferences → Settings**, or **Terminal → Toggle Integrated Terminal**.

The catalog is available even when VS Code is not connected. The connection state and action availability refresh automatically. Choose **MenuMenu: Stop Bridge** in VS Code to disconnect; the controls stay visible but disabled. The bridge stops when its extension host closes normally.

No Node.js packages need to be installed separately for the extension host; it already provides the Node runtime.

## Scope and limitations

- A curated trial of 16 built-in, no-argument commands. This is not the complete VS Code command catalog and does not yet enumerate add-on commands.
- The Python module and the VS Code extension share a catalog manifest, `extension/commands.json`. The adapter exposes hierarchical categories and stable native command IDs.
- One explicitly connected VS Code window at a time. Two live bridges are considered ambiguous and disable actions. Stop the bridge in the other window. A change in the detected target during invocation is rejected.
- Local desktop only; the same Linux user and session must run both applications, with a private `XDG_RUNTIME_DIR`.
- The bridge uses private, per-instance Unix sockets and a bounded version-1 JSON-line request/response protocol. Requests contain no executable script or command arguments. The extension independently enforces its allowlist; no network listener is created.
- An acknowledgement indicates that VS Code's command API returned successfully, not that focus or editor state has been independently verified. Some commands open dialogs or pickers; an acknowledgement timeout has an uncertain outcome and is never automatically retried.
- The native VS Code window can remain on another monitor; no input simulation or window focus manipulation is included.
- Personal-panel editing is still the simulator prototype. Cross-application personal panels, extension discovery, packaging, and the production adapter protocol remain future work.

## Technical references

- [VS Code commands API](https://code.visualstudio.com/api/extension-guides/command)
- [Default keyboard shortcuts and command identifiers](https://code.visualstudio.com/docs/reference/default-keybindings)
- [Extension anatomy](https://code.visualstudio.com/api/get-started/extension-anatomy)

All integration code is original and uses the documented VS Code API.
