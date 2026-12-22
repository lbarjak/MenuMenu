# Installation, upgrade and troubleshooting (0.3.0 release candidate)

MenuMenu 0.3.0 is an unpublished release candidate, not a production release. The core is an
independent Linux desktop application with no third-party Python dependencies; both Visual
Studio Code and Hermes Agent are optional external integrations.

## Linux prerequisites and installation

The GUI requires Python 3.10+ with Tkinter/Tcl-Tk and an X11 display. On Debian/Ubuntu:

```bash
sudo apt install python3 python3-tk
git clone https://github.com/lbarjak/MenuMenu.git
cd MenuMenu
python3 -m menumenu --version
python3 -m menumenu
```

The application can also run from an isolated virtual environment:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m menumenu --version
python -m menumenu
```

No third-party Python package is needed in that environment. `python3-venv` is only required if
you choose to create a virtual environment; `git` is only required for a checkout. The 0.3.0
release candidate was verified in an isolated clean virtual environment with Python 3.14.4 and
Tcl/Tk 8.6, and in the existing developer environment with Python 3.14.9 and Tcl/Tk 9.0.

### First run and headless operation

- Start the application with `python3 -m menumenu` (or `python -m menumenu` inside the virtual
  environment).
- Try the built-in Simulator without any external application installed.
- Run the display-free demonstration with `python3 -m menumenu --headless-demo`. It prints
  `Operation: Running`, `Operation: Completed`, and `Operation: Idle` and exits successfully.
- The GUI opens at the Home page. Use **☰ → File → New personal panel…** to create a personal
  panel, **☰ → View → Visual skin → Midnight / Daylight** to switch skins live, and
  **☰ → View → Edit command catalog…** to edit the task catalog. See
  [Personal panels](PERSONAL_PANELS.md), [Visual skins](VISUAL_SKINS.md), and
  [Task-oriented command catalog](TASK_CATALOG.md).
- `--version` prints the release-candidate version, `0.3.0`, without opening a window.

### Storage and defaults

MenuMenu stores its files under the XDG configuration directory, normally
`~/.config/menumenu/`:

- `panel.json` — the current default panel; conventional personal panels are
  `*-personal.json` and `*-personal-*.json` in the same directory.
- `preferences.json` — UI preferences such as visual skin, tab overflow mode, saved forms, and
  favorite choices. Preferences are separate from panel documents.
- `<adapter>-taxonomy.json` — an edited command catalog, for example `vscode-taxonomy.json`.
- Use **☰ → File → Open panel…** or **Save panel as…** to work with other panel files; hand
  editing configuration files is never required.

Invalid, missing, or malformed preferences and catalog files fall back safely without deleting
the user's files. See the [architecture](ARCHITECTURE.md) for the storage and adapter model.

## Running without external applications

MenuMenu does not require VS Code or Hermes Agent. With neither installed, the Simulator,
personal panels, visual designer, command catalog editing, search, skin switching, tab
navigation, and all core preferences work normally. The unavailable integrations remain visible
as applications whose actions are disabled; they do not block startup, shutdown, or other
catalogs.

The same rule applies when an optional service is installed but temporarily unavailable:
stopping VS Code removes its bridge endpoint, a stopped Hermes gateway becomes disconnected, and
MenuMenu continues to operate. When the service becomes available again, refresh or reopen the
relevant view; stale VS Code targets are rejected rather than redirected.

## Visual Studio Code bridge

The VS Code bridge is optional. It requires a local VS Code installation (VS Code 1.74 or newer
is declared by the extension), Node.js only for building the VSIX from source, and a private
XDG runtime directory shared by the same Linux user and session. See the
[VS Code integration guide](../menumenu_vscode/README.md) for bridge scope, SSH commands, target
identity, and development-host details.

The release-candidate bridge package is **MenuMenu Bridge 0.3.0**
(`menumenu.menumenu-bridge`). The desktop application and bridge share the 0.3.0 version for the
release candidate. No Marketplace account or VS Code development host is required to install a
locally obtained VSIX.

1. Obtain `menumenu-bridge-0.3.0.vsix` and `menumenu-bridge-0.3.0.vsix.sha256` from the verified
   release-candidate build artifacts, or build them from source (below). Do not install an
   unverified VSIX from an untrusted source.
2. Verify the checksum and install the extension:

   ```bash
   sha256sum -c menumenu-bridge-0.3.0.vsix.sha256
   code --install-extension ./menumenu-bridge-0.3.0.vsix
   code --list-extensions --show-versions | grep -Fx 'menumenu.menumenu-bridge@0.3.0'
   ```

   Alternatively, in VS Code open Extensions (Ctrl+Shift+X), choose **... → Install from
   VSIX...**, and select the file.
3. Close other VS Code windows that have the bridge active, then open one ordinary local VS Code
   window (or reload the retained window with **Developer: Reload Window**). The bridge supports
   one unambiguous window at a time.
4. Start MenuMenu (`python3 -m menumenu`), choose **Visual Studio Code → MenuMenu / Connection →
   MenuMenu: Start Bridge**, or invoke **MenuMenu: Start Bridge** in the VS Code Command Palette
   (Ctrl+Shift+P). Confirm that MenuMenu reports a connected bridge and that the 17 curated
   built-in commands are available.
5. To stop command execution without uninstalling, run **MenuMenu: Stop Bridge** in VS Code. To
   remove the extension:

   ```bash
   code --uninstall-extension menumenu.menumenu-bridge
   ```

   Reload or close VS Code after removal. Installing, upgrading, or removing the bridge does not
   delete MenuMenu panel files or preferences.

### Build the candidate VSIX from source

From the repository root on Linux, with Python 3, Node.js 22+, and npm available (npm registry
access is needed for the pinned packaging tool):

```bash
bash scripts/package_vscode_bridge.sh
code --install-extension dist/menumenu-bridge-0.3.0.vsix
```

The script stages only extension files and documentation, uses Microsoft's pinned
`@vscode/vsce`, verifies the archive against the source, and writes the VSIX plus its SHA-256
checksum to `dist/`. It does not install the extension or change your VS Code settings. The
existing `v0.2.0` git tag is unchanged.

### Existing 0.2.0 bridge compatibility

The published MenuMenu Bridge 0.2.0 remains protocol-version-1 compatible with the MenuMenu
0.3.0 desktop release candidate. Discovery, activation, command execution, graceful shutdown,
and stale-target rejection were verified with both the published 0.2.0 VSIX and the current
0.3.0 package in isolated VS Code 1.150.0 environments. Upgrading an existing 0.2.0 bridge is
therefore **not required** for basic operation, but installing the 0.3.0 bridge is recommended
for the matching release-candidate version and the corrected Toggle Terminal guidance note.
VSIX-installed extensions are not updated automatically by the Marketplace; install the new
VSIX, reload the VS Code window, and start the bridge again. The 0.2.0 and 0.3.0 artifacts must
not be published under the same version number. See
[RELEASE-0.3.0-D](reports/RELEASE-0.3.0-D.md) for the compatibility test evidence.

## Optional Hermes Agent integration

Hermes Agent is a separate, equally optional integration. It requires the installed Hermes
Agent CLI and/or local gateway for the same Linux user. MenuMenu itself does not need Hermes to
start or to run the Simulator, and it does not start third-party servers merely to populate a
catalog. See the [Hermes Agent integration guide](../menumenu_hermes/README.md) for the full
indicator/action reference, profile rules, privacy behavior, and fixture-based test coverage.

- MenuMenu discovers the local Hermes home (by default `~/.hermes`, overridable through the
  usual Hermes home environment) and the Hermes CLI. With the CLI but no running gateway,
  MenuMenu can still show CLI/model information while gateway-dependent indicators remain
  unavailable; with neither available, Hermes actions are disabled and MenuMenu remains usable.
- Status, activity, usage/context, sessions, profiles, scheduled jobs, skills, tools, and MCP
  catalogs are read-only unless you explicitly choose a confirmed operation. The model selection
  actions change the persistent Hermes default only after confirmation and read-back; scheduled
  job enable/disable/run-now and resource enable/disable actions are explicit, scope-checked, and
  verified. Inspection actions never execute a session or switch a profile.
- **New session…** opens a reusable form with saved MenuMenu-local project definitions and
  launches Hermes chat in a new terminal window using validated executable paths and argument
  arrays without a shell. **Resume session…** checks active leases and duplicate launches before
  opening an inactive/completed session. A terminal launch acknowledgement is not proof of
  session startup.
- Credentials, URLs, arguments, environment values, prompts, private paths, and raw session IDs
  are not displayed in indicators, choices, or notices. Secret-shaped fragments in error text
  are redacted.
- Hermes changes affect future sessions; MenuMenu does not modify a running Hermes session or
  start MCP servers during listing. A gateway protocol change is rejected conservatively rather
  than guessed.

The integration is available in the release-candidate source tree; no production plugin
discovery or transport layer is claimed.

## Upgrade from 0.2.0 and preference preservation

Upgrade to the 0.3.0 release candidate with the same Linux user and configuration directory.
There is no mandatory preference migration or hand editing.

- **Panels and layouts are preserved.** Schema-version-1 `panel.json` and personal panels keep
  their titles, column counts, group order, control IDs/labels/kinds, and bindings. All v0.2.0
  panel files loaded unchanged in the upgrade verification fixture.
- **Visual settings are preserved.** Existing skin (`light`/`daylight` or `dark`/`midnight`) and
  tab overflow preferences (`wrap` or `scroll`) continue to work. Current UI preferences are
  stored separately from panel documents.
- **Command catalog customizations are preserved.** Edited categories, nested categories,
  renamed paths, moved references, and unknown/extension references load intact; unknown
  references remain visible and disabled and are never silently dropped or merged.
- **Existing preferences and saved forms are preserved.** Domain-scoped favorite choices, saved
  forms, and unrelated preference keys survive upgrade. Legacy Hermes development preferences
  (`favorite_choices.hermes` entries and saved session/project definitions) are preserved when
  migration cannot safely determine a destination: loading, unavailable inventories, or partial
  failures do not rewrite or delete them. Migration proceeds only when the relevant inventories
  are available and complete; unique entries move to their domain, while ambiguous or unknown
  entries are archived in a private `_legacy` domain instead of being guessed. Deferred entries
  remain eligible for a later safe migration attempt.
- **Unchanged files stay unchanged.** In the v0.2.0 tag upgrade verification, panel, preference,
  and taxonomy files were byte-for-byte identical after loading and GUI startup. See
  [RELEASE-0.3.0-D](reports/RELEASE-0.3.0-D.md) and
  [V020UpgradeCompatibilityTests](../tests/test_upgrade_compat.py).
- **Back up your configuration before a major upgrade.** Although existing files are preserved
  by the current upgrade path, a backup of `~/.config/menumenu/` (or `$XDG_CONFIG_HOME/menumenu/`)
  makes rollback or diagnostic comparison easy. New 0.3.0 preference fields are not needed by
  the core panel model and old panel/taxonomy files remain valid, but downgrading an
  already-modified 0.3.0 preference file to 0.2.0 was not a supported migration target.
- **Bridge upgrade:** existing 0.2.0 VSIX remains compatible; install 0.3.0 when you want the
  matching version and updated command note, then reload VS Code and start the bridge again.
  MenuMenu preferences and panels are unaffected by bridge installation or removal.

## Troubleshooting

### The GUI does not start

- `ModuleNotFoundError: No module named 'tkinter'` means Tk is missing for the selected Python.
  On Debian/Ubuntu install `python3-tk` and run the same interpreter (`python3 -m menumenu`).
- `no display name and no $DISPLAY environment variable` means there is no X11 display. Run
  `python3 -m menumenu --headless-demo` for the non-GUI demo, or start MenuMenu in a graphical
  session. For automated rendering without a monitor, install `xvfb` and `xauth` and use
  `xvfb-run -a python3 -m menumenu`.
- If another Python environment is active, confirm `python3 -m menumenu --version` reports
  `0.3.0` and run from the repository checkout or the intended virtual environment.
- The default configuration path is `$XDG_CONFIG_HOME/menumenu/`, or `~/.config/menumenu/` when
  unset. Check that this directory is owned by the current user and writable; MenuMenu does not
  require root privileges.

### VS Code bridge is not connected or actions are disabled

- Confirm the extension is installed in the same VS Code instance:
  `code --list-extensions --show-versions | grep menumenu.menumenu-bridge`.
- Use one local VS Code window with the bridge loaded at a time. Multiple live lifecycle
  endpoints are treated as ambiguous and disable actions. Close other windows or development
  hosts, or run **MenuMenu: Stop Bridge** in the extra window.
- In MenuMenu, choose **Visual Studio Code → MenuMenu / Connection → Refresh connection** or
  reopen the application view. If the status says **Bridge ready — start required**, choose
  **MenuMenu: Start Bridge** in MenuMenu or the VS Code Command Palette. After **Developer:
  Reload Window**, start the bridge again.
- If the status reports an older bridge, reload the VS Code window manually so the current
  startup mechanism is loaded. If a command returns **VS Code bridge unavailable or changed.
  Refresh and try again.**, the window was closed, replaced, or its target identity changed;
  refresh and start the bridge in the new window rather than retrying blindly.
- Confirm both MenuMenu and VS Code run as the same Linux user in the same session with a
  private `XDG_RUNTIME_DIR`. The bridge creates a private `menumenu-vscode-*` directory and Unix
  socket there; no network listener is used. Check that no other process replays or deletes the
  socket.
- SSH actions remain disabled if the Remote - SSH/Remote Explorer providers are unavailable.
  Start Bridge explicitly asks the bridge to prepare them when installed; other actions remain
  usable.

### Hermes Agent indicators are unavailable

- Verify the Hermes CLI is installed and discoverable for the same user/session, for example
  `hermes --version`, and verify the intended Hermes home/configuration. For a gateway-backed
  view, check that the local Hermes gateway is running and its control socket is private to the
  user. With the gateway offline, CLI/model information may still be available while gateway
  activity, usage, or session indicators show `Unavailable` or `Stopped`.
- Use the integration's **Refresh** actions (for example **Refresh gateway status**, **Refresh
  agent activity**, **Refresh usage and context**, **Refresh scheduled jobs**, **Refresh
  sessions**, **Refresh profiles**, **Refresh skills**, **Refresh tools**, **Refresh MCP
  servers**) after a service becomes available. If inventory data is loading, unavailable,
  malformed, or truncated, MenuMenu keeps the affected values conservative and never treats it
  as proof that an item is absent.
- A missing terminal executable disables **New session…** and **Resume session…** without
  affecting other Hermes actions. Check the validated terminal discovery reported by **Terminal
  integration**.
- Hermes changes apply to future sessions only. MenuMenu does not approve prompts, start MCP
  servers, or modify running sessions. If Hermes changes its control-socket protocol in a future
  version, MenuMenu rejects the unknown protocol rather than guessing.

### Optional media playback

The About tab includes an optional local MP3 player for your own audio file. MenuMenu stores a
local copy in its configuration directory and never includes or downloads recordings. If audio
construction is unavailable, install `ffplay` (from `ffmpeg`) or `mpv`; without either, the rest
of MenuMenu remains usable.

### Test and development checks

```bash
python3 -m menumenu --headless-demo
python3 -m unittest discover -s tests -v
```

Graphical tests skip when no display is available. On a headless Linux machine with Xvfb:

```bash
sudo apt install xvfb xauth
xvfb-run -a python3 -m unittest discover -s tests -v
```

## Known limitations and verification scope

- MenuMenu 0.3.0 is a **release candidate and experimental desktop prototype**, not a
  production-ready product. The release is not published or tagged yet.
- The 0.3.0 upgrade verification used the actual v0.2.0 git tag and isolated disposable
  configuration directories; it did not attempt a downgrade from 0.3.0 to 0.2.0 after new
  preferences were created.
- Installation was verified in an isolated clean virtual environment on an existing X11 Linux
  host with the documented Debian/Ubuntu prerequisites already present. A bare clean OS image,
  APT package installation from scratch, Wayland-specific behavior, other Linux distributions,
  and non-x86 architectures were not tested.
- VS Code integration is a curated local bridge, not the complete VS Code command catalog:
  automatic extension discovery is out of scope, one bridge window is supported at a time, and
  command acknowledgement does not independently prove editor focus or every resulting UI state.
  The 17 built-in commands, bridge-start action, and 13 curated SSH references remain the
  supported set.
- Hermes Agent is an experimental local integration. Its read-only inspection and confirmed
  actions are covered by automated fixture tests; real desktop sessions, live network model
  providers, and future protocol versions are outside the verified scope. Changes affect future
  sessions only.
- Visual skins are built-in Midnight and Daylight palettes; a user-installed declarative skin
  format and editor are deferred. Nested groups, drag-and-drop layout editing, and undo remain
  future work.
- The Tk renderer currently shows a per-widget Tcl/Tk 9.0.4 C-heap growth characteristic during
  repeated widget recreation; the About and designer/dialog retention leaks were fixed, and the
  growth is documented in the phase verification reports.
- Automated verification and audit details live in [docs/reports/](reports/); they are
  development evidence, not production-readiness claims.
