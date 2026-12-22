# MenuMenu 0.3.0 release notes

**MenuMenu 0.3.0 is published as an experimental desktop prototype, not a production-ready
product.** Download the release from the [GitHub Release v0.3.0](https://github.com/lbarjak/MenuMenu/releases/tag/v0.3.0):
[VS Code bridge VSIX](https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix) ·
[SHA-256 checksum](https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix.sha256).

MenuMenu 0.3.0 expands the independent desktop control panel from a VS Code-focused prototype
into a multi-application workspace. Visual Studio Code and Hermes Agent are now equal, optional
integrations, and the core — Simulator, personal panels, visual designer, task catalogs, live
search and Midnight/Daylight skins — works without either external application installed.

## Highlights

### Hermes Agent alongside Visual Studio Code

- The Hermes Agent integration adds live gateway and agent status, usage and context meters,
  session, profile and scheduled-job views, and searchable Skills, Tools and MCP Servers
  catalogs.
- Personal panels can combine Hermes indicators and actions into useful dashboards, or focus on
  VS Code commands, or stay on the Simulator. Both integrations use the same panel, catalog,
  search and skin model.
- Inspection is read-only. Model defaults, scheduled-job enable/disable/run-now, and resource
  enable/disable operations are explicit, confirmed and read back; **New session…** and
  **Resume session…** open validated terminal launches with saved project definitions and
  duplicate/active-session checks.
- Missing applications, an offline gateway or stopped VS Code do not block MenuMenu: unavailable
  actions stay visible but disabled, and recovery works when the service returns.

### More responsive operation

- Adapter status probes run on bounded background workers with cached snapshots and version
  gating, so slow or unavailable external services do not freeze navigation, panel rendering or
  skin changes.
- External command execution is handled by bounded per-adapter workers with immediate feedback,
  duplicate/queue limits and no automatic retries. Long-running work no longer blocks the
  desktop UI, and shutdown waits cleanly for workers to finish.
- Panels keep their layout and identity while values update; unavailable controls are not moved
  or silently removed.

### Protected VS Code target identity

- VS Code commands are bound to the snapshot's target identity. Closing, replacing or switching
  the VS Code bridge window makes an old target stale, and the request is rejected instead of
  being sent to a different window.
- Ambiguous multiple live bridge endpoints remain disabled until resolved. Reloading VS Code and
  starting the bridge again recovers cleanly with a new target identity.
- The local bridge uses private per-instance Unix sockets and a fixed command allowlist; the
  Start Bridge step remains explicit after extension activation.

### Scoped favorites and safer preferences

- Favorite choices in Hermes catalogs are stored per domain (models, profiles, sessions, jobs,
  skills, tools, MCP servers) instead of one ambiguous adapter-wide list. Existing favorites are
  preserved during upgrade.
- Legacy Hermes development favorites migrate only when every relevant inventory is available
  and complete. Loading, unavailable, malformed or truncated inventories defer migration rather
  than guessing; unique entries migrate to their domain, ambiguous or unknown entries are
  archived privately instead of being guessed, and deferred entries can still migrate safely
  later.
- Preference writes are serialized and atomic, malformed or oversized files are handled
  conservatively, and saving one preference or panel does not overwrite unrelated settings.
  Existing panels, visual settings, saved forms, custom taxonomies and 0.2.0 data load without
  mandatory hand editing.
- Configuration and privacy handling is stricter: profile model parsing only reads intended
  configuration keys, scheduled-job and error text redacts secret-shaped fragments, and
  credentials, URLs, arguments, environment values, prompts, private paths and raw session IDs
  are not shown in indicators, choices or notices.
- Form confirmation and session launch handling were tightened: deleting a saved project never
  deletes files, terminal actions do not use a shell, and unverified session startup is reported
  as unverified.

### Visual polish and documentation

- Fresh 1000×800 Midnight and Daylight screenshots show the same populated personal panel in
  both skins, with additional Hermes Agent, VS Code personal-panel, catalog search and new-session
  dialog screenshots in the integration documentation.
- New [installation, upgrade and troubleshooting documentation](INSTALL.md) covers clean Linux
  setup, running without external applications, bridge installation and activation, optional
  Hermes integration, 0.2.0 upgrades, existing 0.2.0 bridge compatibility and known limitations.
- Desktop and VS Code bridge metadata are aligned at version 0.3.0. The published 0.2.0 bridge
  remains compatible with the 0.3.0 desktop release; installing the 0.3.0 bridge is recommended
  for matching versions and the corrected Toggle Terminal note.

## Upgrade notes

- Upgrade with the same Linux user and configuration directory. Existing `panel.json` and
  personal panels, bindings, layouts, visual skin/tab preferences, saved forms, and customized
  taxonomy files are preserved. A v0.2.0-to-0.3.0 verification using the actual v0.2.0 tag showed
  no mutation of existing panel, preference or taxonomy files.
- Legacy Hermes development preferences are preserved separately; migration is safe and deferred
  when inventories are incomplete. See [Installation, upgrade and troubleshooting](INSTALL.md#upgrade-from-020-and-preference-preservation).
- Existing VS Code bridge 0.2.0 installations continue to work with MenuMenu 0.3.0. For the
  matching 0.3.0 version, install `menumenu-bridge-0.3.0.vsix`, reload VS Code and start the
  bridge again. The 0.2.0 and 0.3.0 bridge packages are distinct releases.
- Back up `~/.config/menumenu/` (or `$XDG_CONFIG_HOME/menumenu/`) before upgrading if you want an
  easy rollback; downgrading a modified 0.3.0 preference file to 0.2.0 is not a supported
  migration target.

## Installation quick start

```bash
sudo apt install python3 python3-tk
git clone https://github.com/lbarjak/MenuMenu.git
cd MenuMenu
python3 -m menumenu
```

No VS Code or Hermes installation is required. Use `python3 -m menumenu --headless-demo` for the
display-free demonstration. See [Installation, upgrade and troubleshooting](INSTALL.md) for the
full instructions.

## Known limitations

- 0.3.0 is an experimental desktop prototype release, not production-ready.
- VS Code support remains a curated local bridge (17 built-in commands, bridge-start action and
  13 SSH references), not automatic discovery of extension commands; one active bridge window is
  supported at a time.
- Hermes Agent support is an experimental local integration; real desktop sessions, live model
  providers and future protocol versions are outside the verified scope. Actions affect future
  sessions only unless explicitly documented otherwise.
- Built-in Midnight and Daylight skins are included; user-installed skins, nested layout groups,
  drag-and-drop/undo editing, automatic extension discovery, and production adapter transport
  remain future work.
- The verified installation environment was an isolated clean virtual environment on an existing
  X11 Linux host; a bare clean OS image, Wayland-specific behavior, other distributions and
  non-x86 platforms were not exercised.
- Detailed audit, performance, privacy and compatibility evidence remains in the
  [release verification reports](reports/); those reports are development evidence, not a
  production-readiness claim.
