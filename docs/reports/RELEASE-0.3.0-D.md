# RELEASE-0.3.0-D — Clean installation and upgrade testing

Baseline: `task/hermes-009-skills-tools-mcp` at `cd05683` (includes `tests/test_upgrade_compat.py` added by this task). All tests used isolated temporary directories, a clean Python virtual environment and disposable HOME/XDG configuration/runtime directories. No owner preferences, Hermes configuration/sessions/jobs, VS Code installation/settings or external services were modified. The owner Hermes config hash, owner MenuMenu preference/panel hashes and owner-installed VS Code bridge file hashes were unchanged. No merge, tag or phase E work was started.

## 1. Clean Linux installation

| Check | Result | Evidence |
| --- | --- | --- |
| Documented installation steps | PASS with environment limitation | Followed the README path on this Linux host: source extracted from the branch into an isolated directory, `/usr/bin/python3 -m venv` created a clean virtual environment, and the application was started with `python -m menumenu` from the extracted source. `pip list --format=freeze` showed only `pip==25.1.1`; no third-party Python package was installed. |
| Dependencies and startup | PASS | Host environment: Linux 7.0.0-48-generic x86_64, Python 3.14.4 with Tcl/Tk 8.6 inside the clean venv, X11 `DISPLAY=:0`. `python -m menumenu --version` returned `0.2.0` and all application modules imported successfully. The owner environment (Python 3.14.9/Tk 9.0) also passes the full suite. |
| Headless operation | PASS | `python -m menumenu --headless-demo` returned `Operation: Running`, `Operation: Completed`, `Operation: Idle` and exit status 0 in the clean venv. |
| GUI operation | PASS | The clean-venv application created a real Tk `MenuMenu` window (`1000x800`, X11), remained responsive, and closed cleanly with no stderr output. It created no preference files merely by starting. |
| Undocumented dependencies | PASS | Runtime uses Python standard library plus Tkinter/display; optional integrations use documented external tools only: `ffplay` or `mpv` for About audio, `hermes`/Hermes home for Hermes Agent, VS Code plus the local bridge extension for VS Code, and Node.js/npm/npx with registry access for building the VSIX (vsce packaging is documented in `menumenu_vscode/README.md`). No undocumented runtime dependency was found for the tested paths. Test-harness-only tools (`xvfb`/`xauth` when headless, `xdotool`/`wmctrl` for isolated window lifecycle) are not application dependencies. |

**Installation-environment limitation:** this was an isolated clean virtual environment on the existing host, not a clean OS image. The host already had the documented Debian/Ubuntu packages (`python3`, `python3-tk`, X11 display, fonts, coreutils and browser/VS Code prerequisites). APT installation from a bare OS, other distributions, Wayland, non-x86 platforms and older Python/Tk combinations were not exercised. A clean-venv full-suite run initially hit one test-fixture expectation because the isolated `HOME` directory did not exist; creating the isolated home directory made the test pass with no product change.

## 2. Upgrade from v0.2.0

Used the actual `v0.2.0` tag (`966e313`, commit `966e3130e9b9c7bef7af99f0a2420eb6bfc75d1a`) extracted into an isolated directory and ran its own code to create the baseline user data, then opened the same disposable configuration with the current branch.

| Check | Result | Evidence |
| --- | --- | --- |
| v0.2.0 baseline fixture | PASS | v0.2.0 code created a schema-1 `panel.json` (Simulator), two personal panels (`vscode-personal.json` with 2 columns/2 custom groups/5 controls and `vscode-personal-2.json` with 1 column/2 controls), `preferences.json` (`skin: light`, `tab_overflow: scroll`), and a customized `vscode-taxonomy.json` with an added nested category, renamed `Terminal & Panels`, a moved/added action reference and an unknown extension reference (`custom.extension.action`). |
| Panels, layouts and bindings | PASS | Current code loaded every panel and preserved titles, column counts, group order, control labels/IDs/kinds and command bindings exactly. Current GUI opened both personal panels in separate tabs with their controls rendered. |
| Preferences and visual settings | PASS | Current code loaded `skin=light` and `tab_overflow=scroll`; the actual GUI started in Daylight with horizontal tab-scroll mode and the owning files remained byte-for-byte identical after startup and clean exit. |
| Customized catalog/command references | PASS | Current taxonomy loader preserved 25 categories and 40 placements, including the nested custom category, both custom references (known and unknown), the renamed category and existing placements; unknown references remain visible/disabled and were not dropped or silently merged. |
| Legacy Hermes development preferences | PASS (separate fixture) | A separate disposable preferences fixture with a legacy adapter-level `favorite_choices.hermes` list (dict and string entries), legacy `saved_forms.hermes` project definition, skin and tab mode loaded without loss. An actual Hermes adapter/UI dialog with unavailable inventories deferred migration and left the legacy preference bytes unchanged; complete-inventory migration tests safely migrated unique entries and archived ambiguous/unknown entries while preserving unrelated preferences and saved forms. |
| Upgrade mutation safety | PASS | SHA-256 hashes of all v0.2.0-created panel, preference and taxonomy files were unchanged after current-code verification and GUI startup. No data migration was required for v0.2.0 panel/taxonomy schema or skin/tab preferences. |

## 3. Optional application availability

Tested the current `PanelWindow` with the real `VSCodeAdapter` and `HermesAdapter`, both application catalogs, the Simulator and actual isolated service endpoints. Hermes gateway scenarios used the test suite's local protocol-1 gateway fixture; VS Code scenarios used real VS Code 1.150.0 with the isolated current VSIX.

| Scenario | Result | Evidence |
| --- | --- | --- |
| Neither Hermes nor VS Code installed | PASS | Simulator connected and executed Start → `Operation: Running` and Complete → `Operation: Completed`; VS Code and Hermes snapshots disconnected with no enabled actions; both catalogs opened; MenuWindow shut down cleanly. |
| VS Code only | PASS | Real isolated VS Code bridge discovered (`Bridge ready — start required`, start action enabled); Hermes disconnected; Simulator start/complete and both catalogs worked. |
| Hermes only | PASS | Local gateway fixture connected (`Connected — gateway running`) with Hermes actions enabled; VS Code disconnected; Simulator start/complete and both catalogs worked. Stopping the gateway transitioned Hermes to disconnected and the Simulator remained usable. |
| Both available | PASS | VS Code connected and Hermes connected simultaneously; Simulator start/complete and both catalogs worked with no cross-adapter interference. |
| Installed but temporarily unavailable services | PASS | Closing VS Code removed its bridge socket; a fresh window reported VS Code disconnected and still ran Simulator actions/catalogs. Relaunching VS Code restored a connected bridge with a new target identity and normal operation. Stopping the Hermes test gateway similarly left Hermes unavailable while MenuMenu remained usable. An additional probe with the installed Hermes CLI and isolated HOME/HERMES_HOME detected the CLI while reporting the gateway offline; no owner Hermes state was touched. |

## 4. VS Code bridge compatibility

Tested the published v0.2.0 VSIX (local verified artifact `/home/lbarjak/tools/menumenu-bridge-vsix/menumenu-bridge-0.2.0.vsix`, SHA-256 `dd96addb0c619d71c743fe65bee3d993ff666e0b236a61297716bceeb3cbfe07`, checksum verified) and the currently packaged VSIX (`dist/menumenu-bridge-0.2.0.vsix`, SHA-256 `e480431d51b68b83fbb12fe7d859cb0cdd02045177077c1bfbb73957b9804bdb`). Each was installed into its own isolated extensions directory and launched in its own isolated VS Code 1.150.0 user-data/runtime environment. The published artifact and current package differ only in `extension/commands.json` (the corrected B1 Toggle Terminal guidance note); `bridge.js`, `extension.js`, `providers.js`, manifests and license are identical.

| Check | Published v0.2.0 VSIX | Currently packaged VSIX |
| --- | --- | --- |
| Discovery and activation | PASS — startup created private 0700 runtime directory/0600 socket; adapter discovered `Bridge ready — start required` with only `menumenu.startBridge` enabled and a target identity. | PASS — same discovery/activation state and identity handling after installation. |
| Start Bridge and command execution | PASS — Start Bridge moved to `active` with 17 enabled commands; allowlisted Toggle Panel returned `VS Code command executed.` | PASS — Start Bridge reached 17 enabled commands; allowlisted Toggle Panel returned `VS Code command executed.`. |
| Shutdown and cleanup | PASS — graceful window close exited VS Code and removed the MenuMenu bridge socket directory. | PASS — graceful window close removed the bridge socket directory and exited cleanly. |
| Restart and target identity | PASS — relaunch created a new endpoint/target identity; an old active-snapshot invocation was rejected with `VS Code bridge unavailable or changed. Refresh and try again.` and sent no command; new snapshot discovered `Bridge ready — start required`. | PASS — relaunch created a new identity; stale invocation rejected with the same message and no command; recovered snapshot started the bridge and executed a command successfully. |
| Existing bridge compatibility | PASS — protocol version 1 bridge works with current desktop adapter. | PASS — current packaged bridge works with current desktop adapter. |

**Bridge release recommendation:** publish the release-candidate bridge as **0.3.0** alongside MenuMenu 0.3.0 (matching the documented version-alignment policy), because the current package contains the corrected B1 command note and two different artifacts must not both be published as 0.2.0. The published 0.2.0 bridge remains protocol-v1 compatible with the 0.3.0 desktop candidate, so upgrading an existing 0.2.0 bridge is not required for functionality; if bridge versioning is intentionally independent, **0.2.1** is the minimum safe version for the changed package. Release metadata was not bumped in this task.

## 5. Restart persistence, recoverability and graceful shutdown

| Check | Result | Evidence |
| --- | --- | --- |
| Restart persistence | PASS | Actual MenuMenu process launched twice against the same isolated configuration: before/after hashes of panels, preferences, domain-scoped favorite choices and saved forms remained identical; both runs created the standard 1000x800 window and both exited via normal window close. Reloading confirmed skin, tab mode, panels, favorites and saved forms. |
| Unavailable adapter recovery | PASS | VS Code bridge stopped/restarted across actual isolated launches recovered from disconnected to connected and rejected stale target snapshots; Hermes gateway stop transitioned to unavailable and new windows remained fully usable. |
| Graceful shutdown | PASS | Actual isolated Tk application closed via normal window close with no stderr output, exited within ~1 second, and left no child processes; isolated VS Code graceful close removed private bridge sockets; MenuWindow shutdown left no live background workers after the test process exited. |

## 6. Defects, observations and release checklist disposition

- **Confirmed product defects:** none. No product code was changed.
- **Regression coverage added:** `tests/test_upgrade_compat.py` covers v0.2.0 schema-1 panel/preferences/custom taxonomy loading without mutation and legacy Hermes development preference preservation/deferred migration/recovery.
- **Observations / limitations:**
  - `menumenu/__init__.py`, README milestone/changelog and bridge `package.json` still identify version 0.2.0; this is the already-open release-metadata checklist item, not changed in D.
  - Clean OS/image installation, APT package installation on a bare system, Wayland, other Linux distributions and architectures were not tested; only an isolated clean venv on the existing X11 Linux host was available.
  - The published v0.2.0 VSIX artifact (SHA-256 `dd96addb0c619d71c743fe65bee3d993ff666e0b236a61297716bceeb3cbfe07`) was verified from its retained local release-test copy; the currently packaged VSIX (SHA-256 `e480431d51b68b83fbb12fe7d859cb0cdd02045177077c1bfbb73957b9804bdb`) differs only in the corrected B1 command note.
  - Owner Hermes CLI probe used an isolated HOME/HERMES_HOME; no owner Hermes gateway, sessions or jobs were contacted or modified.

## 7. Verification

- Owner environment full suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — **308 tests OK**.
- Clean-venv suite: **306 tests OK** in the isolated archive at `cd05683`, plus both new upgrade-compatibility tests OK under the clean venv (equivalent to 308 tests with the added file).
- Headless smoke: `python3 -m menumenu --headless-demo` — OK.
- Owner configuration/preferences/installed extension hashes unchanged; no real VS Code/Hermes services or owner data modified. MenuMenu was relaunched for owner testing after the final push.
- Commit, push and GitHub CI verification are recorded in the final handoff on `task/hermes-009-skills-tools-mcp`; no merge, tag or phase E started.
