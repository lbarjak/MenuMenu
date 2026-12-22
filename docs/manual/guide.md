# MenuMenu User Manual

**Linux · 0.3.0** · [PDF and command index](../MenuMenu-0.3.0.pdf) · [Download offline HTML](https://github.com/lbarjak/MenuMenu/raw/main/docs/index.html)

- [Welcome to MenuMenu](#welcome-to-menumenu)
- [Install and start](#install-and-start)
- [Find your way around](#find-your-way-around)
- [Try the Simulator](#try-the-simulator)
- [Build your first panel](#build-your-first-panel)
- [Edit, copy and reopen](#edit-copy-and-reopen)
- [Search and organize commands](#search-and-organize-commands)
- [Customize the catalog](#customize-the-catalog)
- [Connect VS Code](#connect-vs-code)
- [Build a VS Code workspace](#build-a-vs-code-workspace)
- [Read the Hermes dashboard](#read-the-hermes-dashboard)
- [Understand usage and context](#understand-usage-and-context)
- [Choose a model](#choose-a-model)
- [Start a project session](#start-a-project-session)
- [Inspect and resume sessions](#inspect-and-resume-sessions)
- [Manage scheduled jobs](#manage-scheduled-jobs)
- [Skills, tools and MCP](#skills-tools-and-mcp)
- [Back up and upgrade](#back-up-and-upgrade)
- [Troubleshooting](#troubleshooting)
- [Glossary and shortcuts](#glossary-and-shortcuts)

## Welcome to MenuMenu

Build a control panel for the way you work. Keep frequent actions in familiar places and put the information you need beside them.

### Start with one task

Imagine you are writing code and checking on a running agent. Put Search and Explorer on a VS Code panel. On another tab, put the agent’s status, elapsed time and context usage. Switch between the two without remembering a command name.

![A personal Hermes panel in Midnight with gateway activity on the left and token usage on the right. All screenshots use demonstration data.](../../assets/screenshots/menumenu-midnight-1000x800.png)

### Two ways to work

**Explore** an application’s catalog when you need an unfamiliar command. **Build** a personal panel when you want to use the same few controls repeatedly. Editing a catalog leaves your saved panels in place.

> Complexity is optional. Try the Simulator first. You can skip every chapter about applications you do not use.

## Install and start

The desktop runs locally on Linux. For your first run you need Python 3.10 or later, Tk and a graphical desktop. The release was tested on X11.

### Get the release

On Debian or Ubuntu, open a terminal and run the following commands. The clone creates a new MenuMenu folder for this version. Choose a location where that name is free.

```bash
sudo apt install git python3 python3-tk
git clone --branch v0.3.0 --depth 1 https://github.com/lbarjak/MenuMenu.git
cd MenuMenu
python3 -m menumenu --version
python3 -m menumenu
```

The version check should print **0.3.0**. The next command opens Home. If you already extracted the [release source](https://github.com/lbarjak/MenuMenu/releases/tag/v0.3.0), open its top-level directory and run just the last two commands.

### Start again tomorrow

Open a terminal in the folder containing the README and the menumenu directory. Run `python3 -m menumenu`. No additional Python packages are required for the desktop.

### Check the installation without a display

Run `python3 -m menumenu --headless-demo`. The built-in demonstration checks the Simulator in the terminal. It does not check the graphical display or external connections.

## Find your way around

The ☰ tab always leads back to Home. Use it to change settings or open another panel while keeping your place.

### Home and tabs

1. Under **Applications**, open an application to browse its command catalog. Under **Personal panels**, open a saved layout.
2. Select a tab to return to it. If many tabs are open, use **☰ → Open tabs** to pick one by name.
3. Select **×** to close the view. The saved panel stays on disk. A command already sent can still complete.
4. Use **☰ → File → Exit** to leave MenuMenu. Wait for pending operations to finish first.

### Choose a layout

**View → Wrap tabs into rows** keeps titles visible. **Scroll tabs horizontally** leaves more height for the panel. Under **View → Visual skin**, choose **Midnight** or **Daylight**. The change is immediate and survives a restart. This manual has its own independent theme switch.

![Daylight shows the same controls and values as Midnight. Changing the skin leaves the layout intact.](../../assets/screenshots/menumenu-daylight-1000x800.png)

## Try the Simulator

Complete one operation, watch its state change and learn what a disabled button means. No external program is involved.

### Run a cycle

Open the **Simulator** personal panel from Home. If you opened the catalog instead, return to Home and look under **Personal panels**. You can also build the example in the next chapter.

1. In **Idle**, select **Start**. The operation changes to **Running**. Start becomes unavailable.
2. Select **Complete**. The state changes to **Completed** and **Completed runs** increases by one.
3. Select **Reset**. The state returns to **Idle** and the counter keeps its value.
4. Repeat the cycle to see the count increase again.

### Simulate an outage

Choose **☰ → Simulator → Connect / disconnect**. Return to the panel. The actions are disabled while the Simulator is disconnected. Repeat the same menu command to reconnect.

> A disabled action can mean the current state does not allow it. Check the connection and the current operation before changing a binding.

### Read the result

Look at the status line after each action. Right-click it and choose **Copy status** to copy the message. An action button requests a change. An indicator displays the resulting state.

## Build your first panel

Create a two-column panel called My first run. Put three buttons in the left column and two indicators in the right.

### Create the buttons

1. Choose **☰ → File → New personal panel…** and select **Simulator**.
2. Set **Panel title** to **My first run** and **Columns** to **2**. Select the existing **Actions** group.
3. Choose **Add control**. Set **Display label** to **Begin**, keep **Type** set to **action** and choose **Start (start)** under **Application binding**. Confirm.
4. Add two more actions to the same group. Use **Complete** and **Reset** as both the display labels and the corresponding bindings.

### Add the indicators

1. Choose **Add group**, name it **Progress** and select it.
2. Choose **Add control**. Enter **State**, set **Type** to **indicator** and select **Operation state (phase)**.
3. Add a second indicator named **Finished** and bind it to **Completed runs (runs)**.
4. Choose **Save layout**. A new named tab opens. Select **Begin** there and watch **State** change to **Running**. Complete and reset the operation.

> The preview never runs commands. If Begin is disabled in the saved panel, check whether another Simulator panel has already started a run.

## Edit, copy and reopen

One personal panel belongs to one application. Panels for the same application can have different layouts while showing the same live state.

### Change a layout

Open the panel and select **Edit layout** on its toolbar. The designer lets you change group and control names with **Edit selected**. Use **Move up** and **Move down** to reorder items. Use **Move to group** to move a control across groups.

Select **Remove selected** to remove an item from the draft. Check the preview before choosing **Save layout**. Choose **Cancel** to discard the draft. Layouts support 1–8 columns, up to 40 groups and 200 controls in total.

### Make a compact copy

1. Select the original panel’s tab, then choose **☰ → File → Save panel as…**. Choose a new filename such as `compact-personal.json`.
2. The copy opens in a separate tab. Choose **Edit layout** on the copy, set **Columns** to **1**, then save.
3. Switch back to the original. Its layout should still have two columns. Both panels show the same Simulator state.

### Find a saved panel

Use **File → Open panel…** for files elsewhere on disk. Opening the same file twice selects its existing tab. Files named `*-personal.json` or `*-personal-*.json` in the configuration folder are discovered at startup. Use filenames to tell panels with identical titles apart.

## Search and organize commands

Open an application from Home. Select the arrow to expand a category, or select its label to open a panel of related controls.

### Find a command

Open **Visual Studio Code** and type **ssh** in **Search commands**. Each result shows its full category path. Select a result to inspect it. The command runs only when you activate the action on its page.

![Searching for ssh shows each placement with its path, including the separate configuration and diagnostics groups.](../../assets/screenshots/menumenu-catalog-search-1000x800.png)

### Search shortcuts

**Ctrl+F** focuses search from the catalog tree or results. **Down** enters the result list. **Return** opens a result. **Escape** or **Clear** restores the tree. Try words in any order, a category path or an ID such as `workbench.view.search`.

**Unplaced** means the command exists but has no placement in your current catalog. Duplicate results can lead to the same action through different paths.

## Customize the catalog

Give a command a second home. For example, put Search and Explorer together in a category called Daily work, while leaving their original entries available.

### Add a category and references

1. Open **☰ → View → Edit command catalog…** and choose **Visual Studio Code**.
2. Choose **Add category** and name it **Daily work**. Select it as the destination and use **Add action reference** for **Search** and **Explorer** from the available actions.
3. Use **Return** to expand or collapse a category. **Delete** removes the selected draft item. Review the tree before saving.
4. Choose **Save catalog** or press **Ctrl+S**. Reopen the catalog and search for **Daily work** to check both placements.

### What changes when you save

The editor closes open detail tabs for the changed catalog. Reopen the relevant page from the updated tree. Personal panels and other applications remain open. Moving a reference changes discovery only. It cannot grant an application permission to execute a command.

### Restore the original organization

Choose **Reset to default** in the editor. Review the draft, then save to replace your custom organization or cancel to keep it. Back up the catalog first if you may want it again.

> An unknown reference can survive an upgrade. It stays disabled until its application supplies the matching command again.

## Connect VS Code

The optional MenuMenu Bridge makes a curated set of VS Code commands available to a local MenuMenu window. A working 0.2.0 bridge is compatible with this desktop release.

### Install the extension

1. Download the [0.3.0 VSIX](https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix) and its [checksum](https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix.sha256) into the same directory. Run the following command there and check for **OK** before continuing.

```bash
sha256sum -c menumenu-bridge-0.3.0.vsix.sha256
```

2. In VS Code, press **Ctrl+Shift+X**. Choose **… → Install from VSIX…** and select the downloaded VSIX. Reload the window if asked.
3. Keep one local VS Code window open. Start MenuMenu under the same Linux account in the same desktop session.

### Start the bridge and verify the connection

Open **Visual Studio Code → MenuMenu / Connection** and choose **MenuMenu: Start Bridge**. Alternatively, press **Ctrl+Shift+P** in VS Code and run **MenuMenu: Start Bridge**. Wait for **Connected**.

Search for **Explorer** in MenuMenu. Open its action page, then click the button. In VS Code, the Explorer sidebar should appear. Use **Search** to switch views.

> If the window changes, wait for MenuMenu to rediscover it and confirm the intended window before trying again. An old target can be refused even if the commands look identical.

## Build a VS Code workspace

Put navigation, workbench and appearance actions on one personal panel. You can design it offline and connect the bridge when you are ready to try it.

### Arrange three groups

Create a **Visual Studio Code** personal panel with **3** columns. Rename Actions to **Navigate**. Add the other groups and use **Add control → action** for each item.

- **Navigate** — Explorer, Search, Source Control, Run and Debug, Extensions.
- **Workbench** — Toggle Panel (Ctrl+J), Toggle Integrated Terminal, Toggle Sidebar, New Untitled File, Developer: Reload Window.
- **Appearance & preferences** — Settings, Keyboard Shortcuts, Color Theme, Toggle Zen Mode, Zoom In, Zoom Out.

![A three-column VS Code panel. Short display labels keep related actions together.](../../assets/screenshots/menumenu-vscode-panel-1000x800.png)

### Terminal and SSH

**Toggle Panel** changes panel visibility. **Toggle Integrated Terminal** can focus an existing terminal. To create one explicitly, use **Terminal → New Terminal** in VS Code.

Open **Networking → SSH** to find connection commands, configuration files and **Show Log**. Install the relevant Remote - SSH or Remote Explorer extension in VS Code and start the bridge. Only registered commands become available. Host selection and authentication stay in VS Code.

## Read the Hermes dashboard

Open **Hermes Agent** from Home. MenuMenu uses the local Hermes installation for the same Linux account. You can browse the catalog while the gateway is offline.

### Check the connection

Find **Check Hermes version** and run it to check the CLI. Run **Refresh gateway status** separately. A version can be available while the gateway is stopped. The refresh reads status without starting the gateway.

### Follow current work

Run **Refresh agent activity**. Check **Agent state**, **Current activity**, **Elapsed time** and **Pending approvals** together. A running gateway can be idle. If an approval is pending, return to Hermes to review it. The panel cannot approve it for you.

![Hermes Operations combines scheduled jobs and profile information with the controls used to refresh them.](../../assets/screenshots/menumenu-hermes-dashboard-1000x800.png)

### Find the result

On a catalog action page, inspect the values beside or below its controls. Scroll in a short window. **Show notes** expands the guidance for the action. The message at the bottom reports progress or completion.

## Understand usage and context

Run **Refresh usage and context** in Hermes Agent. These figures come from local records. The refresh does not submit a prompt.

### Read four different measurements

- **Session input tokens** and **Session output tokens** count recorded traffic over the session. Cached tokens are reported separately. Avoid adding counters together to estimate the bill.
- **Context usage** is the current recorded context size. **Context limit** is the available window. A value of 66,000 against 131,072 is about 50% utilization.
- **Compressions** counts recorded context compactions. A long session can accumulate more input tokens than its current context holds.
- **Started today** includes sessions that began on the current local date. An overnight session that started yesterday can still be active and absent from this group.

### Read costs carefully

An estimated cost carries a **~** marker. An actual cost depends on provider reporting. **Unavailable** is unknown, **partial** means some records are missing and **Included** indicates included usage. Do not treat any of these as a verified zero charge.

### Recreate the Control Room

Create a two-column Hermes panel. In **Gateway & agent** add indicators for gateway status, agent state, active agents, current activity, elapsed time, pending approvals and Hermes version. In **Usage & context** add session input, output and cached tokens, context usage, limit, utilization and estimated session cost. Save the layout and compare it with the first chapter.

## Choose a model

First decide whether you want a new default for future sessions or a model for just one project launch.

### Read the configured model

Open **Models** and run **Refresh model configuration**. Check the configured default, provider, reasoning setting and fallbacks. A live session may use a different model. **No active turn** means there is no current turn to report.

### Change the default

1. Note the existing model, provider and target profile. Choose **Choose default model…**.
2. Search by model name and filter by provider. Check the provider carefully when the same model appears more than once.
3. Select **Apply** and read the confirmation. Cancel if the scope is wrong. After confirming, wait for verification and refresh the configuration.
4. To change back, select the previous model and provider and verify them again. A running session keeps its existing selection.

### Keep a shortlist

Choose **Add favorite** in the selection dialog. **Use favorite model…** opens the saved model shortlist. Removing a favorite changes the shortlist only. Favorites live in MenuMenu preferences and related model actions share them.

> For a single launch, use **Model override** in **New session…**. This leaves the persistent default alone.

## Start a project session

A saved project is a reusable launch form. A session is a conversation running in Hermes. One project can be used to launch several sessions.

### Open a new terminal

1. Choose **New session…** in Hermes Agent. Select **New project** and enter a local **Project name**.
2. Use **Browse…** to select an existing **Working directory**. Check **Profile**. Keep **Use profile default** or choose a model override.
3. Optionally enter a unique **Session name**. Choose **Save project** to keep the launch settings. Select **Start** when ready.
4. Check the new terminal for the Hermes prompt and working directory. Terminal launch alone does not confirm that Hermes started.

![The launch form uses a sample project. Choose a directory that exists on your own computer.](../../assets/screenshots/menumenu-new-session-dialog.png)

**Delete project** removes only the saved definition. Project directories and conversations remain. Reusing an existing session name can be refused. Pick a fresh name or resume the existing session.

## Inspect and resume sessions

Use inspection to identify the right conversation before opening another terminal.

### Check a profile

Choose **Refresh profiles**, then **Inspect profile…**. Select a profile and review its configured model and provider. Inspection changes the displayed selection only. To launch under that profile, select it separately in **New session…**.

### Inspect a session

1. Run **Refresh sessions** and review the active and recent session entries.
2. Use **Inspect session…** to select a reference. Check its state, last activity, model, provider and selected-session metrics.
3. Compare the selected session with the active one. They may be different. The panel shows metadata without displaying conversation content.

### Continue earlier work

Choose **Resume session…**, select an eligible inactive or completed session and check the confirmation. Active or uncertain sessions are excluded. Check the terminal after it opens. If no working directory was recorded, review the fallback notice and verify the directory before doing any work.

> Session visibility depends on the local store being read. If a session is missing, check the Hermes home and profile that created it. Inspecting a profile does not combine the histories of all profiles.

## Manage scheduled jobs

Start with **Refresh scheduled jobs**. Check the scheduler, next execution, last result, errors and execution history before changing anything.

### Pause and restore a schedule

1. Choose **Disable scheduled job…** and select an existing eligible job. Check the name, schedule and target profile before confirming.
2. Refresh the list and verify the changed state. Disabling a schedule does not undo previous executions.
3. To restore it, choose **Enable scheduled job…**. Verify the next scheduled execution after the change.

### Run once

**Run scheduled job now…** requests a real execution. The job may contact services, change files or incur costs. Review its definition in Hermes before confirming. Refresh execution history to check the result.

> If an acknowledgement is missing, inspect the job history before trying again. A timeout does not establish that the job never ran.

### When controls are disabled

An empty list is normal when no jobs exist. Check the profile and scheduler if you expected entries. Create or edit the job definition in Hermes. MenuMenu manages existing jobs.

## Skills, tools and MCP

These three areas have separate inventories. Start by inspecting one item, then decide whether a change is needed.

### Skills

Run **Refresh skills** and **Inspect skill…**. Check the name, availability and scope. **Disable skill…** changes the disabled list for the displayed scope. The skill files remain installed. Use **Enable skill…** to reverse that choice.

### Toolsets

Run **Refresh tools** and **Inspect toolset…**. Check the CLI platform and profile. **Enable toolset…** and **Disable toolset…** change availability for future CLI sessions. Required external packages may still be missing.

### MCP servers

Run **Refresh MCP servers** and **Inspect MCP server…**. Configuration and live connection state are separate. **Not probed** means the listing did not test a live connection. Enabling or disabling an MCP entry changes configuration without starting or stopping a server.

### Verify any change

Read the target profile and scope in the confirmation. Cancel if they differ from what you expected. Avoid editing the same settings elsewhere while a change runs. Wait for the result, refresh, then check the next session. Running sessions keep their current settings.

## Back up and upgrade

MenuMenu normally stores settings under `~/.config/menumenu/`. If you set XDG_CONFIG_HOME, use its menumenu subdirectory instead.

### Make a backup

Close MenuMenu. Copy the entire configuration folder to a new private location. Also copy any panel files saved elsewhere. A backup can contain local paths and project labels. Keep it private.

- **panel.json** and personal panel files contain the layouts, labels and bindings.
- **preferences.json** includes the visual skin, tab behavior, favorite choices and saved form definitions.
- **<adapter>-taxonomy.json** stores a customized command catalog for one application.

### Move from 0.2.0

Install 0.3.0 in a separate source folder using the same Linux account. Start it with the same configuration directory. Open a familiar panel and compare its layout, skin, tab behavior and custom categories. The 0.2.0 bridge remains compatible. For a newer VSIX, install it, reload VS Code and start the bridge again.

### Recover settings

Close the app, rename the current configuration folder to keep a copy, then copy your backup back to the original location. Restart and check the panels. Restore external panel files separately. This does not restore Hermes configuration or conversations.

> Earlier development builds stored some favorites together. MenuMenu waits for complete lists before assigning old entries. Ambiguous choices are retained in an archive. You can add the intended item to its current list yourself.

## Troubleshooting

Find the symptom first. Use the smallest check that can distinguish a connection issue from a panel configuration issue.

### The program does not open

**No module named menumenu** — run the start command from the directory containing the menumenu folder. **No module named tkinter** — install python3-tk for your Python interpreter. If the display is unavailable, try a local graphical session. The headless demo checks only the core.

### A button is gray or a value is missing

Check the application connection, the selected profile and whether the action applies in the current state. An old binding may still exist in a panel after its command disappears. Use **Edit layout → Edit selected** to inspect the binding. Unavailable data should not be read as zero.

### The bridge is ready but commands are disabled

Run **MenuMenu: Start Bridge**. After a reload, wait for the local bridge and start it again. Close extra VS Code windows if the target is ambiguous. For SSH actions, confirm the provider extension is installed locally. Check VS Code before repeating an unacknowledged command.

### Hermes shows no activity

Verify the CLI separately from the gateway. Confirm that the desktop uses the same account and Hermes home as the intended session. Refresh the relevant section. A stopped gateway, an idle agent and a missing session store are different conditions.

### A click seems to do nothing

Check the bottom status line, expand **Show notes** and look in the target application. A pending action can temporarily disable its button. Avoid repeated clicks. When reporting an issue, include the version and steps, and remove private paths, tokens and conversation content.

## Glossary and shortcuts

### Words used in this guide

**Adapter** — the part of MenuMenu that supplies an application’s commands and state. **Bridge** — the local VS Code extension that accepts the supported requests.

**Catalog** — a searchable organization of commands. **Placement** — one location in the catalog. A single command can have several placements.

**Panel** — your saved arrangement of controls for one application. **Binding** — the action or state field behind a control. **Indicator** — a read-only display of a value.

**Gateway** — a Hermes service that can report live activity. **Profile** — a Hermes configuration context. **Project** — saved launch settings in MenuMenu. **Session** — an individual Hermes conversation.

**VSIX** — an installable VS Code extension archive. **MCP** — Model Context Protocol, used by Hermes to access configured servers.

### Keyboard reference

- **Catalog** — Ctrl+F focuses search, Down moves to results, Return opens a page and Escape clears the query.
- **Catalog editor** — Return toggles a branch, Delete removes a draft item and Ctrl+S saves.
- **VS Code** — Ctrl+Shift+P opens the Command Palette, Ctrl+Shift+X opens Extensions and Ctrl+J toggles the panel.

### Further reading

Read the [installation guide](https://github.com/lbarjak/MenuMenu/blob/v0.3.0/docs/INSTALL.md), [VS Code guide](https://github.com/lbarjak/MenuMenu/blob/v0.3.0/menumenu_vscode/README.md) or [Hermes indicator reference](https://github.com/lbarjak/MenuMenu/blob/v0.3.0/menumenu_hermes/README.md) for technical details.

