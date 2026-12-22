# MenuMenu for Visual Studio Code — reference integration

MenuMenu 0.3.0 is a published release of the experimental desktop prototype, not a
production-ready product. This is an independent sibling module of `menumenu/`. It uses the
same application registration, adapter contract and catalog renderer as other integrations. No
VS Code installation is required for the core or its simulator; Visual Studio Code and Hermes
Agent are equal optional integrations.

![VS Code personal panel with demo commands](../assets/screenshots/menumenu-vscode-panel-1000x800.png)

The VS Code personal panel binds a subset of allowlisted commands into a compact workspace
layout. The catalog itself remains searchable even when VS Code is not running:

![Command catalog search showing curated VS Code commands](../assets/screenshots/menumenu-catalog-search-1000x800.png)

Both screenshots are genuine 1000×800 MenuMenu captures using isolated demonstration data and
an isolated VS Code window. See [Installation, upgrade and troubleshooting](../docs/INSTALL.md)
for Linux prerequisites, VSIX installation, bridge activation and troubleshooting.

## Install the bridge on Linux

MenuMenu Bridge 0.3.0 is a local VS Code extension (`menumenu.menumenu-bridge`, VS Code 1.74 or
newer). The desktop application and the bridge are separate; for the 0.3.0 release their
versions are aligned. No Marketplace account or development host is needed.

1. Download `menumenu-bridge-0.3.0.vsix` and its SHA-256 checksum from the
   [GitHub Release v0.3.0](https://github.com/lbarjak/MenuMenu/releases/tag/v0.3.0) or build
   them using the instructions below. Do not install an unverified VSIX from an untrusted
   source.
2. In the directory containing the downloaded files, optionally verify the checksum and install:

   ```bash
   sha256sum -c menumenu-bridge-0.3.0.vsix.sha256
   code --install-extension ./menumenu-bridge-0.3.0.vsix
   code --list-extensions --show-versions | grep -Fx 'menumenu.menumenu-bridge@0.3.0'
   ```

   Alternatively, in VS Code open Extensions (Ctrl+Shift+X), choose **... → Install from
   VSIX...**, and select the file. If prompted to trust the publisher, review the extension
   identity and the source of the package before confirming.
3. Close any old Extension Development Host and other VS Code windows that have the bridge
   active. Open one ordinary **local** VS Code window, or reload the retained window using
   **Developer: Reload Window**. The bridge currently supports a single unambiguous window.
4. Start MenuMenu from the checkout:

   ```bash
   cd ~/MenuMenu
   python3 -m menumenu
   ```

5. Choose **Visual Studio Code → MenuMenu / Connection → MenuMenu: Start Bridge** in MenuMenu, or
   invoke **MenuMenu: Start Bridge** from the VS Code Command Palette (Ctrl+Shift+P). Confirm
   that MenuMenu reports a connected bridge. Try **Terminal → Integrated Terminal → Toggle
   Integrated Terminal**. The private lifecycle socket starts when VS Code loads the extension;
   command execution becomes available only after Start Bridge.

### Existing 0.2.0 bridge compatibility

The published MenuMenu Bridge 0.2.0 remains protocol-version-1 compatible with the MenuMenu
0.3.0 desktop release and does not need to be upgraded for basic operation. Install the 0.3.0
VSIX when you want the matching version and the corrected Toggle Terminal guidance note; reload
the VS Code window and start the bridge again. The 0.2.0 and 0.3.0 packages are distinct
releases. See
[RELEASE-0.3.0-D](../docs/reports/RELEASE-0.3.0-D.md) for the published-vs-current compatibility
evidence.

### Upgrade or remove

Install the matching new VSIX using the same command or Extensions menu; reload the VS Code
window and start the bridge again. VSIX-installed extensions are not automatically updated by
the Marketplace. To disable execution without uninstalling, run **MenuMenu: Stop Bridge** in VS
Code. To uninstall:

```bash
code --uninstall-extension menumenu.menumenu-bridge
```

Reload or close VS Code after uninstalling. Neither installation nor removal deletes MenuMenu's
desktop panel files or user preferences.

### Build the VSIX from source

From the repository root on Linux, with Python 3, Node.js 22+ and npm installed (npm registry
access is required for the pinned packaging tool):

```bash
bash scripts/package_vscode_bridge.sh
code --install-extension dist/menumenu-bridge-0.3.0.vsix
```

The build stages only extension files and documentation, uses Microsoft's `@vscode/vsce`,
verifies the archive against the source, and writes the VSIX and its SHA-256 checksum into
`dist/`. It does not install the extension or change your VS Code settings. The existing
`v0.2.0` source tag is unchanged; building a package from source does not publish a release.

## Local development-host trial (optional)

From the repository root, with the VS Code `code` launcher available:

```bash
code --new-window --extensionDevelopmentPath="$PWD/menumenu_vscode/extension"
```

The resulting **Extension Development Host** loads the MenuMenu extension automatically after
startup. It advertises a private lifecycle endpoint, but regular commands are disabled until
Start Bridge is explicitly invoked.

In a separate terminal at the repository root:

```bash
python3 -m menumenu
```

On Home, select **Applications → Visual Studio Code → MenuMenu / Connection → MenuMenu: Start
Bridge** when the page reports **Bridge ready — start required**. Under **Workspace & Appearance
→ Window**, **Developer: Reload Window** requests a VS Code window reload; after the replacement
host appears, click Start Bridge again. The commands also remain available from the native
Command Palette. Expand a category with its arrow, or click its label to open a group tab. For
an individual command, open its tab and click the action button. The task-oriented catalog
groups native commands without requiring the keyboard-driven palette in VS Code. Try
**Navigation & Search → Explorer**, **Preferences → Settings**, or **Terminal → Integrated
Terminal → Toggle Integrated Terminal**.

The catalog is available even when VS Code is not connected. The connection state and action
availability refresh automatically. Choose **MenuMenu: Stop Bridge** in VS Code to disable
regular commands while retaining the local lifecycle endpoint. All endpoints close when the
extension host closes normally. When upgrading an older bridge, MenuMenu displays **Connected —
older bridge; reload the VS Code window manually**. The previous bridge cannot accept the new
lifecycle commands. Reload the VS Code development host manually once so the new startup
mechanism is loaded.

No Node.js packages need to be installed separately for the extension host; it already provides
the Node runtime.

## Scope and limitations

- A curated trial of 17 built-in commands, a bridge-start action and 13 SSH-related commands. All
  use the no-argument command interface. This is not the complete VS Code command catalog; no
  automatic add-on enumeration is performed.
- The Python module and the VS Code extension share a catalog manifest, `extension/commands.json`.
  The adapter exposes stable native command IDs, with a separate editable task-oriented taxonomy.
- One VS Code window with the bridge extension loaded at a time (whether installed or running in
  an Extension Development Host). Multiple live lifecycle endpoints are considered ambiguous and
  disable actions; close other windows or development hosts with the extension loaded. A change
  in the detected target during invocation is rejected.
- Local desktop only; the same Linux user and session must run both applications, with a private
  `XDG_RUNTIME_DIR`.
- The lifecycle listener starts when the extension activates; until explicitly started, only the
  Start Bridge action is enabled. The bridge uses private, per-instance Unix sockets and a
  bounded version-1 JSON-line request/response protocol. Requests contain no executable script
  or command arguments. The extension independently enforces its allowlist; no network listener
  is created.
- Except for Reload Window (request acceptance before the connection closes), an acknowledgement
  indicates that VS Code's command API returned successfully, not that focus or editor state has
  been independently verified. Some commands open dialogs or pickers; an acknowledgement timeout
  has an uncertain outcome and is never automatically retried.
- The native VS Code window can remain on another monitor; no input simulation or window focus
  manipulation is included.
- Personal panels can be edited and saved for the VS Code adapter. Cross-application personal
  panels, extension discovery, Marketplace publication, and the production adapter protocol
  remain future work.

## Remote SSH

The default **Networking → SSH** taxonomy groups explicit command IDs verified from the
installed Remote - SSH 0.128.0 and Remote Explorer 0.5.0 extension manifests:

- **Connections:** Connect to Host, Connect Current Window to Host, New Window on Active Host,
  Open Web UI.
- **Configuration:** Open SSH Configuration File, Open SSH Config File (Remote Explorer), Add
  New SSH Host, Settings (also under Preferences).
- **Diagnostics:** Show Log.
- **Help & Support:** Help, Get Started with SSH, Report Issue, Provide Feedback.

These are native interactive VS Code commands, not shell scripts. Connection requests occur only
in response to explicit command invocation; VS Code controls any subsequent prompts and
interactions. Availability depends on the active bridge and the registered commands; an
acknowledgement does not guarantee an SSH connection or successful remote operation. Reload an
existing VS Code window and explicitly start its bridge after upgrading the extension. Missing
commands remain disabled; the absence of an extension does not hide the catalog.

When **Start Bridge** is explicitly invoked in either MenuMenu or VS Code, the bridge asks VS
Code to activate the two known optional SSH providers if available and not already active. This
does not enumerate, install, enable, or invoke commands from extensions. The bridge acknowledges
immediately and reports **Connected — preparing SSH providers...** while the activation runs.
Built-in commands remain usable; SSH actions enable only after their IDs are registered and
advertised in status. Missing or failing providers do not disable built-in commands. Repeating
Start Bridge while activation is pending does not launch a second activation. Existing customized
taxonomy files retain their layout; add new references in the editor.

The server uninstall/kill commands (`opensshremotes.cleanDevBox`,
`opensshremotes.cleanRemoteServer`, `opensshremotes.cleanCurrentRemoteServer`,
`opensshremotes.cleanLocalServer`) and `opensshremotes.clearAllSessionHints` are deliberately not
in the bridge allowlist for this slice. No unverified disconnect command was invented. Remote
commands were verified with a mock host; real desktop/connection testing remains separate.

## Technical references

- [VS Code commands API](https://code.visualstudio.com/api/extension-guides/command)
- [Default keyboard shortcuts and command identifiers](https://code.visualstudio.com/docs/reference/default-keybindings)
- [Extension anatomy](https://code.visualstudio.com/api/get-started/extension-anatomy)

All integration code is original and uses the documented VS Code API.
