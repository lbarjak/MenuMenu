![MenuMenu — Your applications. Your interface.](menumenu/assets/branding/menumenu-logo-about.png)

**VS Code — that's where MenuMenu began.** What started as an idea for making Visual Studio Code easier to navigate grew into a project for other software applications as well.

Modern applications such as Visual Studio Code and Hermes Agent offer far more commands and options than users can reasonably be expected to remember. **This is exactly the problem MenuMenu is designed to solve.**

MenuMenu is an independent, configurable desktop control panel for multiple applications. It puts the controls, status indicators and shortcuts you use within reach and lets you organize them the way you work. Personal panels turn frequent tasks into a focused dashboard; searchable command catalogs help you find an action by its label, path or purpose; and user-defined categories, labels and layouts keep each application understandable without learning every command by heart.

Visual Studio Code and Hermes Agent are equal, optional integrations. MenuMenu starts and remains fully usable with neither application installed. Switch between Midnight and Daylight skins at any time without restarting; the choice is stored in your UI preferences independently of panels.

## Quick access

**User manual** — [Read online](https://lbarjak.github.io/MenuMenu/) · [Read on GitHub](docs/manual/guide.md) · [PDF with command index](https://lbarjak.github.io/MenuMenu/MenuMenu-0.3.0.pdf) · [Download the searchable offline manual](https://github.com/lbarjak/MenuMenu/raw/main/docs/index.html) (open the saved HTML file in a browser)

**Start MenuMenu on Linux** from the folder you cloned or extracted. [First-time setup](docs/INSTALL.md#linux-prerequisites-and-installation)

```bash
python3 -m menumenu
```

**VS Code bridge (optional)** — [Download the 0.3.0 VSIX](https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix) · [SHA-256 checksum](https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix.sha256) · [Build from source](docs/INSTALL.md#build-the-vsix-from-source)

1. Download `menumenu-bridge-0.3.0.vsix` and its checksum from the GitHub Release, then [verify the checksum](docs/INSTALL.md#visual-studio-code-bridge).
2. In VS Code, open **Extensions** (Ctrl+Shift+X) → **…** → **Install from VSIX…** and select `menumenu-bridge-0.3.0.vsix`.
3. With one local VS Code window open, press **Ctrl+Shift+P** and run **MenuMenu: Start Bridge**.

## Visual skins

**Midnight — dark skin**

![MenuMenu Midnight skin — Hermes Control Room personal panel with demo data](assets/screenshots/menumenu-midnight-1000x800.png)

**Daylight — light skin**

![MenuMenu Daylight skin — the same Hermes Control Room personal panel in Daylight](assets/screenshots/menumenu-daylight-1000x800.png)

The screenshots show the same populated personal panel in both skins using isolated demonstration data. See [Visual skins](docs/VISUAL_SKINS.md) and the [Hermes Agent integration guide](menumenu_hermes/README.md) for more images.

## What you can do with MenuMenu

- **Build personal panels.** Arrange actions and live indicators into focused dashboards with the visual editor. Several panels can stay open in their own tabs; layouts are saved as ordinary files and remain in place until you deliberately change them.
- **Search and organize command catalogs.** Browse task-oriented categories, search commands and their full category paths, and edit categories, names and placements for your own workflow. One canonical action can appear under several categories without granting extra permissions.
- **Use only what you need.** The Simulator works with no external application. Install the optional VS Code bridge, the Hermes Agent integration, or both; unavailable actions stay visible but disabled, and MenuMenu remains usable when either service is offline.
- **Choose your appearance.** Midnight and Daylight share the same layout and behavior, and switch live while preferences remain separate from panel documents.

## Design principles

- The application defines what can be done. The user defines how.
- **Complexity is optional.** Advanced features are organized into independent, discoverable sections. Users who need them can find them easily, while those who don't are never forced to navigate through them.
- A control stays in the same place until the user deliberately changes its layout.
- Unavailable actions remain visible but disabled.
- The panel, visual designer, and application adapters are separate concerns.
- Linux first; no application-specific behavior in the core.
- No mandatory hand editing of configuration files.
- All project text, UI labels, documentation, and source comments are in English.

## Release 0.3.0

Version 0.3.0 is a published release of the experimental desktop prototype, not a production-ready product. It adds the Hermes Agent integration alongside Visual Studio Code, built-in Midnight and Daylight skins, an editable task-oriented catalog with live search, reusable personal panels, responsive background status/command handling, protected VS Code target identity and scoped preference storage. See the [changelog](CHANGELOG.md) and [0.3.0 release notes](docs/RELEASE_NOTES_0.3.0.md) for the user-visible changes.

The core uses Python's standard-library Tk interface and has no third-party Python dependencies. The adapter contract keeps application-specific behavior outside the core; the simulator is deliberately isolated from real applications and shell commands.

### Install and run on Linux

Python 3.10+ with Tk is required for the GUI. On Debian/Ubuntu:

```bash
sudo apt install python3 python3-tk
git clone https://github.com/lbarjak/MenuMenu.git
cd MenuMenu
python3 -m menumenu
```

Try the headless demonstration with `python3 -m menumenu --headless-demo`. Follow the [installation, upgrade and troubleshooting guide](docs/INSTALL.md) for clean environment setup, the VS Code bridge, optional Hermes Agent integration, upgrading from 0.2.0, bridge compatibility and troubleshooting. The verified 0.3.0 release is available from this repository and the [GitHub Release v0.3.0](https://github.com/lbarjak/MenuMenu/releases/tag/v0.3.0).

### Integrations

| Integration | What it adds | Required? |
| --- | --- | --- |
| **Simulator** | Harmless demonstration actions, two live indicators and a panel/catalog sandbox. | Always available. |
| **Visual Studio Code** | Local bridge extension with 17 curated built-in commands, a bridge-start action, 13 SSH-related commands and editable task categories. | Optional; see the [VS Code integration guide](menumenu_vscode/README.md) and [bridge installation guide](docs/INSTALL.md#visual-studio-code-bridge). |
| **Hermes Agent** | Live gateway/activity, usage/context, session, profile, scheduled-job, skills, tools and MCP indicators, plus inspection and explicitly confirmed operations. | Optional; see the [Hermes Agent integration guide](menumenu_hermes/README.md) and [optional Hermes setup](docs/INSTALL.md#optional-hermes-agent-integration). |

Neither external application is required for the core, Simulator, personal panels, visual designer, catalogs, search, skins or settings. See [Personal panels](docs/PERSONAL_PANELS.md), [Task-oriented command catalog](docs/TASK_CATALOG.md), [Workspace navigation](docs/WORKSPACE.md), [Architecture](docs/ARCHITECTURE.md) and [Release checklist](docs/RELEASE_0.3.0.md).

## More documentation

- [Installation, upgrade and troubleshooting](docs/INSTALL.md)
- [Changelog](CHANGELOG.md) · [0.3.0 release notes](docs/RELEASE_NOTES_0.3.0.md)
- [Visual Studio Code bridge](menumenu_vscode/README.md) · [Hermes Agent integration](menumenu_hermes/README.md)
- [Personal panels](docs/PERSONAL_PANELS.md) · [Task-oriented command catalog](docs/TASK_CATALOG.md) · [Visual skins](docs/VISUAL_SKINS.md) · [Workspace navigation](docs/WORKSPACE.md)
- [Architecture](docs/ARCHITECTURE.md) · [Branch lifecycle](docs/BRANCH_LIFECYCLE.md)
- [Release verification reports](docs/reports/) · [Acknowledgments](ACKNOWLEDGMENTS.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [MIT license](LICENSE)

The About tab contains the original MenuMenu logo artwork and an optional local audio player; installing `ffplay` (from `ffmpeg`) or `mpv` is only needed for that optional audio feature. See [Installation notes](docs/INSTALL.md#optional-media-playback).
