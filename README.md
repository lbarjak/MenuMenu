![MenuMenu — Your applications. Your interface.](menumenu/assets/branding/menumenu-logo-about.png)

**VS Code — that's where MenuMenu began.** What started as an idea for making Visual Studio Code easier to navigate grew into a project for other software applications as well.

Modern applications such as Visual Studio Code and Hermes Agent offer far more commands and options than users can reasonably be expected to remember. **This is exactly the problem MenuMenu is designed to solve.**

MenuMenu is an independent, user-configurable control panel for software applications. Its goal is to make complex software easier to discover, operate, and remember by giving users control over the location of their own controls. VS Code is the first external integration.

Choose **☰ → View → Visual skin → Midnight / Daylight** to switch skins live without restart; the choice persists in UI preferences independently of panels. See [Visual skins](docs/VISUAL_SKINS.md) for design decisions, screenshots and how to add a skin.

**Midnight — dark skin**

![MenuMenu Midnight skin — actual Hermes Control Room personal panel](assets/screenshots/menumenu-midnight-1000x800.png)

**Daylight — light skin**

![MenuMenu Daylight skin — actual Hermes Control Room personal panel](assets/screenshots/menumenu-daylight-1000x800.png)

The application catalogs are organized as an editable, adapter-neutral **task-oriented command catalog**. Multiple branches can present the same canonical action (for example **Toggle Panel** under *Terminal* and *Workspace & Appearance*), and **☰ → View → Edit command catalog...** lets you add, rename, move or remove categories and action references without changing panels or adapter permissions. The catalog's live **Search commands** field searches labels, category paths and canonical IDs and shows separate results for each placement. Action notes are shared across adapters: collapsed notes stay a compact two-line preview with an ellipsis when more text exists, **Show notes** expands the full wrapped text, and both states reflow when the window is resized so text never clips at the right edge. See [Task-oriented command catalog](docs/TASK_CATALOG.md) for usage, persistence, compatibility and current limits (a curated SSH catalog is included; automatic extension discovery is not required).

## Design principles

- The application defines what can be done. The user defines how.
- **Complexity is optional.** Advanced features are organized into independent, discoverable sections. Users who need them can find them easily, while those who don't are never forced to navigate through them.
- A control stays in the same place until the user deliberately changes its layout.
- Unavailable actions remain visible but disabled.
- The panel, visual designer, and application adapters are separate concerns.
- Linux first; no application-specific behavior in the core.
- No mandatory hand editing of configuration files.
- All project text, UI labels, documentation, and source comments are in English.

## Current milestone: 0.2.0

Version 0.2.0 is a tested **prototype milestone**, not a production release. It combines the native desktop workspace, visual skins, editable task catalog, live search and personal panels with the experimental VS Code integration. See the [changelog](CHANGELOG.md). The native window can be moved to a second monitor. It includes a demonstration adapter that exposes three harmless actions and two live status fields. The layout editor can create, rename, delete, reorder, and move groups and controls, change the panel title and column count, and save and reopen declarative panel files.

No VS Code integration is needed to run it. The simulator is deliberately isolated from any real application or shell command.

The initial UI uses the Python standard-library Tk interface. This is a pragmatic, low-dependency experiment; the core is independent of the toolkit, so a future Qt/QML frontend remains possible.

### Try it on Linux

Python 3.10+ and Tk are required for the GUI. On Ubuntu:

```bash
sudo apt install python3 python3-tk
git clone https://github.com/lbarjak/MenuMenu.git
cd MenuMenu
python3 -m menumenu
```

The default `main` branch holds the tested milestone; `develop` is used for ongoing development.

Use **☰ → Panel → Edit layout** to customize the panel. The live preview shows the draft layout as you edit; preview buttons never execute actions. Drag the divider to resize the preview area. Save to apply changes, or Cancel to discard them. Use **☰ → Simulator → Connect / disconnect** to verify that unavailable actions remain in their original positions. Use **☰ → File → New personal panel…** to create a panel for a chosen registered adapter (Simulator or Visual Studio Code), bind controls to that adapter's declared actions, save it atomically and reopen it later. Several separate personal panels may stay open in their own tabs; see `docs/PERSONAL_PANELS.md` for the full usage steps.

The Home page lists applications and personal panels. Open the simulator function catalog by selecting **Simulator**. Each tab completely replaces the Home page and closes immediately via its × button. Return to Home directly by clicking the permanent square hamburger tab (☰) or by closing the last tab. Home shows the horizontal main menu and an Exit button at the bottom. Expand a tree branch with its arrow, or select a label to open a separate tab. The **☰ → View** menu offers wrapping tabs into rows (default) or horizontal scrolling; the choice is remembered in the local preferences file.

See [Workspace navigation](docs/WORKSPACE.md) for the UI decisions and current scope.

**About** contains the original MenuMenu logo artwork (a reusable SVG master with antialiased PNG variants under `menumenu/assets/branding/`) and an optional red theme button. On first use, select your own MP3; MenuMenu stores a local copy as `menu-menu.mp3` in its configuration directory. Play or stop it by clicking the red dot. Install `ffmpeg` (ffplay) or `mpv` if neither player is available. No recording is included in the repository.

Layouts are stored at `$XDG_CONFIG_HOME/menumenu/panel.json` (or `~/.config/menumenu/panel.json` when the environment variable is unset). The **☰ → File** menu can open and save alternative layouts.

### Test without a display

```bash
python3 -m menumenu --headless-demo
python3 -m unittest discover -s tests -v
```

Graphical smoke tests skip when no display is available. To run them in a headless Linux environment with Xvfb:

```bash
sudo apt install xvfb xauth
xvfb-run -a python3 -m unittest discover -s tests -v
```

## First external integration: VS Code

The sibling module [menumenu_vscode](menumenu_vscode/README.md) includes an experimental local bridge extension and a catalog of 17 built-in commands, a bridge-start action, and 13 curated SSH-related commands. Install the MenuMenu Bridge VSIX into your regular VS Code (no development host required). See the [installation and upgrade guide](menumenu_vscode/README.md#install-the-bridge-on-linux), including how to download or build the package. Then select **Visual Studio Code → MenuMenu / Connection → MenuMenu: Start Bridge** to start the connection. Native commands use task-oriented categories such as Terminal and Workspace & Appearance. Remote SSH commands are under Networking → SSH. The simulator remains independent and works without VS Code.

## Second external integration: Hermes Agent

The sibling module [menumenu_hermes](menumenu_hermes/README.md) adds an experimental local integration for the installed Hermes Agent. It appears as a separate **Hermes Agent** application and exposes ninety indicators (Hermes version, terminal integration status, profile, gateway status, active agent count, live session model, configured default model/provider/reasoning/fallbacks, verified agent state, work units, current activity, elapsed time, pending approvals/input, last activity, completion status, safe session identity for metrics, session input/output/cached tokens, sessions-started-today input/output/cached tokens, context usage/limit/utilization, session and sessions-started-today estimated/actual cost, compressions, sessions-started-today usage by model/provider, scheduler status, scheduled jobs overview/list, next/last execution, error information and execution history, sessions overview/newest-first list/currently active sessions/selected-session state/model/tokens/cost/context/compressions/profile/project, profiles overview/current profile and model/list/selected-profile status, skills overview/list/target and scope/selected skill status/category/source/description, tools overview/list/target and scope/selected toolset status/kind/description/dependencies, MCP servers overview/list/target and scope/selected server transport/configured state/connection/runtime/tools filter) plus twenty-nine actions (**Refresh gateway status**, **Check Hermes version**, **Refresh model configuration**, **Choose default model...**, **Use favorite model...**, **Refresh agent activity**, **Refresh usage and context**, **Refresh scheduled jobs**, **Enable scheduled job...**, **Disable scheduled job...**, **Run scheduled job now...**, **Refresh sessions**, **Inspect session...**, **New session...**, **Resume session...**, **Refresh profiles**, **Inspect profile...**, **Refresh skills**, **Inspect skill...**, **Enable skill...**, **Disable skill...**, **Refresh tools**, **Inspect toolset...**, **Enable toolset...**, **Disable toolset...**, **Refresh MCP servers**, **Inspect MCP server...**, **Enable MCP server...** and **Disable MCP server...**). Gateway status and live agent/session activity come from the local Hermes control socket's read-only `identify`/`status`/`active-work` verbs, with activity polled in a bounded background worker and never inferred from elapsed time; usage/context metrics come from Hermes' local `state.db` session store opened read-only with schema guards, aggregate numeric queries only, no session content or credentials, and explicit `Unavailable` for missing values; configuration values come from fixed read-only `hermes config get ... --json` probes in a background loader; the version check runs only the fixed `hermes --version` command without a shell. The two model-selection actions use a generic searchable choice dialog with MenuMenu-managed favorites, explicit confirmation of the selected provider/model and persistent-default scope, and verified background updates to Hermes configuration; they never switch running sessions, and session-scoped switching remains a documented limitation. Scheduled jobs come from Hermes' guarded local cron store (`cron/jobs.json`, `cron/executions.db`, ticker heartbeat) read read-only with `Unavailable` for untrusted/incompatible data; refresh is a background read, while enable/disable/run-now use generic choice actions with confirmation, fixed `hermes cron resume|pause|run <job_id>` subcommands in a bounded background worker and store read-back verification, with uncertain outcomes reported explicitly. Prompts, scripts, origins/chat IDs, workdirs, credentials and paused reasons are never displayed; job creation/editing is excluded because MenuMenu has no safe free-text form/fixed-argv path for arbitrary Hermes cron arguments. Sessions are listed newest first from the guarded read-only local session store (hidden/archived excluded, excess explicit) with active/inactive/completed classification from persisted end markers and the liveness-checked active-session lease registry—never from elapsed time; selecting **Inspect session...** opens the reused searchable/filterable generic choice list and updates only inspection fields, keeping the selected session distinct from currently active sessions. **New session...** uses a reusable adapter-neutral form with a directory browser, existing profile selection, optional per-session model override and optional session name, with MenuMenu-local saved project definitions (never credentials/conversations; deleting a definition never deletes files or directories); **Start** launches explicit-profile Hermes chat in a new terminal window (XFCE Terminal primary, validated executable paths/argv arrays, no shell, asynchronous, no persistent configuration or default-profile change) and explicitly distinguishes terminal launch from unverified startup. **Resume session...** opens historical inactive/completed sessions in a new terminal via fixed `hermes chat --resume <id>` after fresh active-lease and in-flight duplicate-attachment checks; active/unknown sessions are excluded. Session rows show profile and reliable project association only when metadata exists (Hermes project id mapping or folder ownership), never inventing associations. Profiles are listed from guarded local Hermes profile directories, identify the current profile (including a named-profile home or sticky `active_profile`), show safe parsed model/provider values, and **Inspect profile...** selects a profile for inspection only without writing `active_profile`, switching profiles or changing the running environment; profile switching remains documented as unsupported. Session raw IDs, titles, messages, workspaces, profile credentials and `.env`/`auth.json` content are never displayed during inspection. **Skills** are listed from the guarded local profile skills directory (frontmatter name/description/category and safe bundled/hub/local provenance, no skill code execution) with searchable/group-filtered inspection and confirmed enable/disable that revalidates fresh state, updates only the owning profile's global `skills.disabled` list through fixed argv, reads config back and verifies; essential `hermes-agent` cannot be disabled and malformed config shows `Unknown`. **Tools** list built-in and plugin toolsets with enabled/disabled state, concise descriptions and profile/CLI-platform scope from fixed non-interactive `hermes tools list`; dependency status is explicitly `Not evaluated` rather than probed. Confirmed toolset enable/disable revalidates, runs fixed `hermes tools enable|disable`, re-reads and verifies; running sessions are never changed. **MCP Servers** list configured servers with transport, configured enabled/disabled state, connection/runtime explicitly `Not probed`/`Unknown (not probed)` (or disabled/not running) and the configured tools filter from non-probing `mcp list/get` commands; URLs, commands, arguments, environment values and credentials are discarded immediately and never displayed. Confirmed process-free configuration toggles revalidate and verify by rereading; no server is started, stopped or probed merely to populate a list. The default taxonomy has **Agent / Activity**, **Models**, **Usage & Context**, **Scheduled Jobs**, **Sessions**, **Profiles**, **Skills**, **Tools** and **MCP Servers** categories in addition to Status/Gateway/Diagnostics; related state fields are displayed alongside actions with adapter-neutral semantic color tones and reusable compact progress meters (immediately beside context utilization), the generic choice dialog supports search plus a group filter for all adapters, and the generic all-field page is called **Status overview** and stays compact/scrollable as fields grow. The catalog, search, personal panels and skins work as usual. Configured values are labelled separately and are never presented as the verified live session model, cumulative token usage is kept distinct from current context occupancy, time-bounded aggregates are explicitly labelled as sessions started today (Hermes stores no per-call usage timestamps for true calendar-day usage), session metrics identify the selected session by source, started time and a short id hash without private content, and estimated costs are marked `~$` while actual reported costs show only when Hermes records them. The catalog stays visible when Hermes is unavailable, and CLI-only actions remain usable while the Hermes gateway is offline. No automatic approvals, session interruption, new watcher, session tickets, WebSocket RPC, gateway mutations, fallback or reasoning writes, credentials or paid requests are used; only explicit user-started **New session...**/**Resume session...** actions open a Hermes chat in a new terminal window, and MenuMenu does not verify session startup or send prompts itself. See the [HERMES-001 assessment](docs/assessments/HERMES-001.md) for the interface findings behind this adapter.

## Next steps

1. Continue real-desktop usability testing, especially on a dedicated second monitor.
2. Refine the layout designer and support nested groups, richer control types, drag-and-drop, and undo.
3. Define a versioned, transport-independent adapter protocol and implement an out-of-process simulator.
4. Validate and expand the VS Code reference integration, including real-desktop validation and additional curated capabilities.
5. Later, explore the optional **Show me** capability for revealing an action in its native application UI without executing it. Reserve the capability boundary in the adapter protocol from the start.

See [Architecture](docs/ARCHITECTURE.md), [Branch lifecycle](docs/BRANCH_LIFECYCLE.md), [Acknowledgments](ACKNOWLEDGMENTS.md), [Third-party notices](THIRD_PARTY_NOTICES.md), and the [MIT license](LICENSE).
