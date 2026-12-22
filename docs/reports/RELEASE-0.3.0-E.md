# RELEASE-0.3.0-E — Documentation and release preparation

Baseline: `task/hermes-009-skills-tools-mcp` at `c886405` (RELEASE-0.3.0-D). Version and public documentation preparation only; no release artifact was published, no release tag was created, no merge was performed and phase F was not started. Owner MenuMenu/Hermes/VS Code preferences, configuration, sessions and installations were not modified.

## 1. Public README

- Preserved the compact logo (`menumenu/assets/branding/menumenu-logo-about.png`) with the slogan **Your applications. Your interface.**
- Preserved the opening statement about VS Code and the difficulty of remembering commands and options in modern applications including Hermes Agent.
- Preserved the **Complexity is optional.** design principle and the rest of the design-principles list.
- Rewrote the introduction concisely: MenuMenu is presented as an independent, configurable desktop control panel for multiple applications, with the practical benefits of personal panels, searchable command catalogs, user-defined categories/placements and visual skins.
- Presented Visual Studio Code and Hermes Agent as equal, optional integrations; explicitly states that MenuMenu and its Simulator work with neither external application installed and remain usable when a service is offline.
- Describes version 0.3.0 as an **unpublished release candidate, not production-ready**.
- Moved lengthy catalog, integration, storage, headless, troubleshooting and audio details into linked documents: [Installation, upgrade and troubleshooting](../INSTALL.md), [VS Code integration](../../menumenu_vscode/README.md), [Hermes Agent integration](../../menumenu_hermes/README.md), [Personal panels](../PERSONAL_PANELS.md), [Task-oriented command catalog](../TASK_CATALOG.md), [Visual skins](../VISUAL_SKINS.md), [Workspace navigation](../WORKSPACE.md) and [Architecture](../ARCHITECTURE.md).

## 2. Screenshots

Captured fresh genuine application windows using isolated temporary HOME/XDG configuration and runtime directories, isolated demonstration fixture data and actual current adapter/UI code. No mockups or fabricated GUI widgets were used. Demonstration text, model/profile/project names, job names and session references are synthetic; no credentials, owner paths, real session names or personal data appear.

| Screenshot | Placement | Content and check |
| --- | --- | --- |
| `assets/screenshots/menumenu-midnight-1000x800.png` | README introduction, Visual skins | Genuine 1000×800 Midnight capture of the populated **Hermes Control Room** personal panel: gateway running, working agent, 2 active agents, tool activity, elapsed time, pending approvals, version, token counts, context 66,000/131,072 tokens (50% meter), session cost estimated. All values fit without clipping. |
| `assets/screenshots/menumenu-daylight-1000x800.png` | README introduction, Visual skins | Genuine 1000×800 Daylight capture of the same panel, layout and demonstration values; readability and contrast checked in both skins. |
| `assets/screenshots/menumenu-hermes-dashboard-1000x800.png` | Hermes Agent integration guide | Genuine 1000×800 Midnight capture of the **Hermes Operations** dashboard with live demo indicators: scheduler Running, errors No errors, last activity 4.0s ago, completion In progress (2), current profile default, profile model hermes-4-70b · nous, context usage/limit/50% meter, and refresh/new-session actions. All values fit. |
| `assets/screenshots/menumenu-vscode-panel-1000x800.png` | VS Code integration guide | Genuine 1000×800 Midnight capture of the **VS Code Workspace** personal panel connected to an isolated VS Code 1.150.0 window through the real current bridge extension; all displayed actions enabled. |
| `assets/screenshots/menumenu-catalog-search-1000x800.png` | VS Code integration guide, Task-oriented command catalog | Genuine 1000×800 Midnight capture of the VS Code catalog with live search query `ssh`, 14 legible results and category paths. |
| `assets/screenshots/menumenu-new-session-dialog.png` | Hermes Agent integration guide | Genuine 697×531 capture of the actual reusable **New Hermes session** dialog populated with synthetic saved project `Atlas dashboard` and working directory `/workspace/atlas`; no clipping. |

Both skin screenshots are stacked near the README introduction. The additional captures are embedded in their relevant integration/catalog documentation. Old screenshots remain in the repository as legacy references and are not used by the README.

## 3. Installation and upgrade documentation

Added [docs/INSTALL.md](../INSTALL.md), based on the verified phase D results and documenting:

- Linux prerequisites (`python3`, `python3-tk`, Python 3.10+ with Tk, X11 display; optional git, venv, Xvfb/xauth; Node.js 22+/npm only for building the VSIX) and source/virtual-environment installation.
- Running without external applications and the availability behavior with neither, only one, both, or temporarily unavailable services.
- VS Code bridge VSIX installation, checksum verification, activation, single-window rule, Stop Bridge/uninstall and building the candidate VSIX from source.
- Optional Hermes Agent integration: local CLI/gateway, read-only inspection vs confirmed actions, new/resume session behavior, privacy handling and future-session scope.
- Upgrade from 0.2.0 and preference preservation: schema-1 panels, layouts/bindings, skin and tab preferences, custom taxonomies, saved forms, scoped favorites and safe deferred legacy Hermes preference migration; backup guidance and downgrade limitation.
- Existing published 0.2.0 bridge compatibility and the recommendation to install the matching 0.3.0 candidate package; both packages must not share version 0.2.0.
- Troubleshooting for Tk/display failures, VS Code bridge discovery/activation/ambiguity/stale targets, Hermes offline/unavailable states, optional media playback and test commands.
- Known limitations and verification scope, explicitly stating the D environment was an isolated clean virtual environment on an existing X11 Linux host, not a bare clean OS image.

Updated the VS Code and Hermes integration READMEs and the personal-panel/catalog/skin/workspace/architecture docs to reflect equal optional integrations, current screenshot locations and consistent terminology. Local links and image paths were validated across all 25 Markdown files (100 local links/images; 0 missing files or anchors). English spelling and terminology were reviewed manually.

## 4. Changelog and release notes

- Added a `0.3.0 — release candidate (unpublished)` section to [CHANGELOG.md](../../CHANGELOG.md), summarizing user-visible changes since 0.2.0: the multi-application workspace and Hermes Agent integration, responsive background status/command handling, VS Code target identity protection, domain-scoped favorites and safe preference migration, configuration/integrity/privacy improvements, aligned release-candidate metadata and expanded test coverage. Historical `0.2.0` entries remain intact.
- Added draft [docs/RELEASE_NOTES_0.3.0.md](../RELEASE_NOTES_0.3.0.md) with release-candidate status, highlights, upgrade notes, quick start, known limitations and links to detailed verification reports.
- Both documents explicitly state the release is unpublished, not production-ready, and must not be tagged/published as part of this task. Technical audit evidence remains in `docs/reports/`, not in the public release notes.

## 5. Version preparation

- Aligned desktop and VS Code bridge release-candidate metadata:
  - `menumenu/__init__.py`: `__version__ = "0.3.0"` (`python3 -m menumenu --version` prints `0.3.0`).
  - `menumenu_vscode/extension/package.json`: `"version": "0.3.0"`.
  - Packaging script dynamically derives `menumenu-bridge-0.3.0.vsix` from the manifest; no hard-coded version was added.
  - Current documentation references for the candidate bridge/VSIX are 0.3.0; historical `v0.2.0` tag/report/audit references and the 0.2.0 VSIX compatibility notes were kept intact.
- Added `tests/test_release_metadata.py` verifying desktop and bridge package versions match at 0.3.0 and extension identity is `menumenu/menumenu-bridge`.
- Built the candidate package with `scripts/package_vscode_bridge.sh`: `dist/menumenu-bridge-0.3.0.vsix` (SHA-256 `aabaaa9ad8d0c1e1b458ac41f3277018d85df1a27eb61bd296b3190989b48767`), `sha256sum -c` passed, the archive manifest reports `0.3.0`, and the script's archive/runtime/source comparison passed.
- Installed the candidate VSIX into a fresh isolated VS Code extensions directory: `menumenu.menumenu-bridge@0.3.0` installed cleanly. An isolated real VS Code 1.150.0 smoke run discovered `Bridge ready — start required`, started the bridge (`MenuMenu bridge started.`), exposed 17 enabled commands, executed `workbench.action.togglePanel` (`VS Code command executed.`) and removed its private socket directory on graceful window close.

## 6. Verification

- `python3 -m menumenu --version` → `0.3.0`.
- `python3 -m menumenu --headless-demo` → `Operation: Running`, `Operation: Completed`, `Operation: Idle`.
- Full regression suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` → **309 tests OK** (308 previous tests plus release metadata consistency test).
- Candidate VSIX built, checksum verified, isolated installation and real isolated VS Code activation/command/graceful-shutdown smoke passed.
- All local documentation links and image references validated: 25 Markdown files, 100 local links/images, 0 missing files.
- All new screenshots inspected visually for clipping/readability; dimensions verified (`identify`): four 1000×800 captions, one 697×531 dialog capture.
- Owner Hermes config hash remains `d7168368af4c7af19312db050ead4751363bfb9ea9df6958837cebf6aaa40fe2`; owner MenuMenu preferences/panel hashes unchanged; no owner VS Code extension/process was modified. All screenshot/test VS Code instances used isolated HOME/XDG/user-data/extensions/runtime directories and were closed cleanly.
- CI and final handoff verification are recorded after commit/push on `task/hermes-009-skills-tools-mcp`. No merge, tag, release publication or phase F was started.

## 7. Checklist disposition and limitations

- Marked the README/screenshots/installation/release-notes checklist item and the release-candidate metadata item complete in [docs/RELEASE_0.3.0.md](../RELEASE_0.3.0.md).
- Left owner acceptance and final reconciliation/tagging unchecked; this task did not tag or publish 0.3.0.
- No production-readiness claim is made. Installation environment limitation from D remains: verified in an isolated clean venv on an existing X11 Linux host, not a bare clean OS image; Wayland, other distributions and non-x86 platforms were not exercised.
- The VS Code bridge remains a curated local extension rather than a Marketplace-published or automatically discovering catalog; the candidate VSIX is a build artifact only and was not uploaded or released.
