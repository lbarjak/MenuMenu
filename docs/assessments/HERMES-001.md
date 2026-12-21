# HERMES-001 — Hermes adapter interface assessment

Date: 2026-12-21 (UTC)
Project: MenuMenu (`~/MenuMenu`), base branch `develop` (commit `966e313`)
Subject: installed Hermes Agent as a candidate second MenuMenu integration
Status: assessment only — no source, configuration, service or session was modified

## Scope and method

This assessment is based on the installed Hermes Agent source tree and its local
documentation, plus read-only runtime probes of the already-running gateway. Primary
evidence was:

- the installed checkout `/home/lbarjak/.hermes/hermes-agent` (git install) and its
  `install-stamp.json`;
- the executable `/home/lbarjak/.local/bin/hermes` and its `--help` / `--version`
  output;
- a programmatic dump of the real argparse tree built by
  `hermes_cli.main._build_cli_parser()` inside the installed Hermes Python runtime
  (run from a scratch script outside the repository);
- direct inspection of `hermes_cli/`, `gateway/`, `tui_gateway/`, `acp_adapter/` and
  `hermes_cli/web_routers/`;
- local developer documentation (`tui_gateway/AGENTS.md`, `ui-tui/CANONICAL_GATEWAY.md`,
  `gateway/AGENTS.md`, `cli-config.yaml.example`);
- read-only live probes: one `identify` and one `status` line on the local control
  socket, and HTTP GET on the public `GET /api/health` and `GET /api/status` routes.

No configuration file or `.env` was read, no credentials were captured, no session
transcript or session list was requested, and no watcher or Agent-Orchestrator was
started. The only live interaction was reading liveness/status metadata from the
already-running gateway process.

---

## 1. Installed version and source revision

| Item | Value |
| --- | --- |
| Version banner | `Hermes Agent v1.0.4 (2026.9.24) · stable · local 3158e0779add` |
| `hermes --version` | `1.0.4` (also `hermes acp --version` → `1.0.4`) |
| Install directory | `/home/lbarjak/.hermes/hermes-agent` |
| Install method | `git` |
| Source revision (HEAD) | `3158e0779add50282a6fa69e16e4eb2a26a9a623` (detached HEAD) |
| `git describe` | `canary.20261214T150348Z-v1.0.4` |
| Commit date | 2026-12-14 04:10:18 -0800 |
| Commit subject | `refactor(desktop): keep session-states.ts line count under code-health cap` |
| Remote | `git@github.com:NousResearch/hermes-agent.git` |
| `install-stamp.json` | schemaVersion 2, same commit, `baseVersion`/`displayVersion` `1.0.4`, `source: git`, `dirty: false` at build, `builtAt: 2026-12-15T16:23:44Z`, `updateMechanism: self` |
| Python runtime | 3.14.9 (`/home/lbarjak/.hermes/tools/python-3.14.9+20261021-linux-x64/bin/python3`) |
| OpenAI SDK | 2.54.0 |
| Installed-but-uncommitted change | `hermes_cli/cli_status_bar_mixin.py` has +75 working-tree lines (`inbox_watch_status_title`, an inbox status-title helper) |

Notes:

- The version string reports the short revision `3158e0779add`, which matches HEAD
  and the `install-stamp.json` commit.
- The checkout is **dirty** relative to HEAD at assessment time (one modified file,
  75 added lines). That local change is unrelated to the CLI/API surfaces described
  here, but it means "installed source" is not byte-identical to commit
  `3158e0779add...`. The running gateway reports `code_sha = 3158e0779add50282a6fa69e16e4eb2a26a9a623`,
  so the daemon was started from this HEAD identity.
- Hermes is a self-updating git checkout (`updateMechanism: self`); any MenuMenu
  integration must not assume a frozen CLI/protocol surface across updates.

---

## 2. CLI, subcommand, option and slash-command inventory

### 2.1 Summary counts

| Surface | Count |
| --- | --- |
| Top-level CLI commands (`hermes <command>`) | 77 |
| argparse parser nodes (commands + subcommands + alias subparsers) | 528 |
| Parser nodes that have subcommands | 61 |
| Option entries, excluding `-h/--help` | 1,381 |
| Option entries, including `-h/--help` on every node | 1,909 |
| Top-level global options (excluding `-h/--help`) | 34 |
| Maximum parser depth | 3 (`hermes secrets bitwarden setup`, etc.) |
| Top-level commands with subcommands | 48 |
| Command nodes exposing `--json` | 70 |
| Built-in slash commands in `COMMAND_REGISTRY` | 91 |
| Slash-command categories | 5 (`Session` 41, `Tools & Skills` 17, `Info` 16, `Configuration` 16, `Exit` 1) |
| Slash commands CLI-only / gateway-only | 28 / 7 |
| Slash aliases | 16 (15 commands carry aliases) |
| Slash commands with tab-completable subcommands | 29 |

The complete option-level CLI inventory (all 528 nodes, every option flag, destination,
metavar, arity and choices) is in
[`docs/assessments/HERMES-001_cli_inventory.json`](HERMES-001_cli_inventory.json).
The complete slash registry dump is in
[`docs/assessments/HERMES-001_slash_inventory.json`](HERMES-001_slash_inventory.json).

### 2.2 Top-level global options

From `hermes --help` and the real parser root:

`-h/--help`, `-V/--version`, `-z/--oneshot PROMPT`, `--usage-file PATH`,
`--cpu-profile PATH`, `-m/--model`, `--provider`, `--reasoning LEVEL`,
`-t/--toolsets`, `--resume/-r SESSION_ID`, `--no-restore-cwd`, `--in DIR`,
`-c/--continue [SESSION_NAME]`, `-w/--worktree`, `--accept-hooks`,
`-s/--skills`, `--yolo`, `--pass-session-id`, `--checkpoints`,
`--ignore-user-config`, `--ignore-rules`, `--safe-mode`, `--tui`,
`--native/--tui-native`, `--cli`, `--dev`.

Two important pre-argparse options are not in the parser root: `-p/--profile NAME`
(consumed in `hermes_cli/main.py` to select a profile home and strip itself before
argparse; documented in `hermes_cli/_parser.py:1-14`) and the `chat` subcommand's
own `-q/--query`, `--query-file`, `--oneshot`, `--image`, `--format`, `-v/--verbose`,
`-Q/--quiet`, `--base-url`, `--api-key`, `--create-if-missing`, `--max-turns`,
`--run-budget`, `--source`, `--tui`, `--cli`, etc. (`hermes chat --help`).

### 2.3 Top-level commands and classification

Class legend: **R** read-only, **S** state-changing, **I** interactive/TTY,
**D** potentially destructive. A combined class means the command has mixed
subcommands/flags or is both. The class describes the command's direct intent; an
agent turn or an executed project recipe can have wider effects.

| Command | Subcommands | Class | Notes |
|---|---|---|---|
| `chat` | 0 | I/S | Runs an agent turn; tools/side effects depend on config; writes session history; `-q`/`-z` are scripted modes. |
| `model` | 0 | I/S | Interactive model picker; persists default when chosen. |
| `moa` | 6 | S | Edits Mixture-of-Agents provider/model slots. |
| `fallback` | 7 | S | Manages fallback provider chain (list/check are read-only). |
| `worktree` | 5 | S/D | Creates, audits and prunes git worktrees (`prune` deletes trees; `--emergency` deletes dependency folders). |
| `browser` | 2 | S | Closes a browser profile or exports browser sign-in data (sensitive). |
| `secrets` | 5 | S | Configures external secret sources (Bitwarden/1Password); touches credentials. |
| `egress` | 9 | S/D | Installs/starts/stops the egress firewall service. |
| `migrate` | 8 | S/D | Migrates or rewrites configuration from other agents/retired models. |
| `codex-runtime` | 1 | S | Manages optional codex app-server runtime and MCP migration. |
| `gateway` | 16 | R/S/I/D | Mixed: `status`, `list`, `service-status`, `tickets --probe` are read-only; `run`/`attach` act on the daemon; `stop`/`restart`/`uninstall` interrupt live work. |
| `proxy` | 3 | S | Starts/stops local OpenAI-compatible proxy to OAuth providers. |
| `lsp` | 6 | R/S | `status`/`list`/`which` read-only; `install`/`restart` change packages/processes. |
| `setup` | 0 | I/S | Interactive setup wizard; writes config and credentials. |
| `whatsapp` | 0 | I/S | Sets up WhatsApp integration; writes config/secrets. |
| `whatsapp-cloud` | 0 | I/S | Sets up WhatsApp Business Cloud; writes config/secrets. |
| `slack` | 1 | R | Emits the Slack app manifest (optionally to a file). |
| `send` | 0 | S | Sends a message to a configured messaging platform (external side effect; `--json`). |
| `login` | 0 | I/S | Signs in with a Nous account; writes stored auth. |
| `logout` | 0 | S | Clears stored inference-provider authentication. |
| `auth` | 10 | R/S | `list`/`status` read-only; `add`/`remove`/`reset`/`refresh`/`logout`/`upgrade` change credential pool. |
| `status` | 0 | R | Shows component status (human-readable only; no `--json`). |
| `pause` | 0 | S | Global emergency stop: pauses cron/kanban dispatch and new gateway turns. Reversible only with `resume`. |
| `resume` | 0 | S | Lifts the global emergency stop. |
| `cron` | 18 | R/S/D | `list`/`status`/`runs`/`history` read-only; create/edit/run/remove mutate scheduled work; `run` starts agent runs. |
| `webhook` | 7 | R/S | `list` read-only; subscribe/remove mutate routes; `test` sends a signed POST. |
| `peer` | 10 | R/S | `list`/`status` read-only; `add`/`remove`/`dm`/`run`/`stop` act on peer gateways. |
| `portal` | 5 | R/S/I | `info`/`status` read-only; `login`/`open`/`tools` change account/setup state. |
| `kanban` | 47 | R/S/D | 47 subcommands: list/show/stats/diagnostics/context read-only; create/edit/assign/dispatch/claim/complete mutate board; `gc`/`repair`/archive destructive. |
| `project` | 12 | R/S | List/show read-only; create/add-folder/rename/archive/restore modify project registry (archive is reversible). |
| `hooks` | 7 | R/S | `list`/`doctor` read-only; `test` executes a configured hook; `remove`/`revoke` delete hook registrations. |
| `doctor` | 0 | R/S | Read-only diagnosis by default; `--fix` changes setup; `--live` makes network calls. |
| `verify` | 0 | S | Detects a project run recipe and smoke-tests it: executes project commands; `--detect-only` is read-only. |
| `security` | 1 | R | Supply-chain audit via OSV.dev (network read-only). |
| `approvals` | 2 | R/S | `suggest` mines history into allowlist proposals; `test` exercises approval handling. |
| `dump` | 0 | R | Prints setup summary for support/debugging; privacy-sensitive (config keys, paths redacted). |
| `debug` | 2 | S | `share` uploads logs/system info; `delete` removes them. |
| `backup` | 0 | S | Writes a zip of the Hermes home directory (reads private data; writes a file). |
| `checkpoints` | 5 | R/S/D | `status`/`list` read-only; `prune`/`clear` delete filesystem checkpoints. |
| `import` | 0 | D | Restores a Hermes backup over the current home directory. |
| `cloud` | 3 | S | Moves/transfers this Hermes into Hermes Cloud; `undo` reverts. |
| `config` | 9 | R/S | `show`/`get`/`path`/`env-path`/`check` read-only; `edit`/`set`/`unset`/`migrate` change configuration. |
| `skin` | 3 | R/S | `list` read-only; `use`/`set` change display skin. |
| `console` | 0 | I | Curated command REPL (not a raw shell); can execute selected Hermes commands. |
| `pairing` | 4 | R/S | `list` read-only; approve/revoke/clear-pending change DM authorization. |
| `skills` | 21 | R/S/D | Search/list/inspect/diff read-only; install/uninstall/update/trust/publish change files and trust; reset deletes local changes. |
| `bundles` | 5 | R/S | List/show read-only; create/delete/reload change skill bundles. |
| `plugins` | 27 | R/S/D | List/search/validate/check read-only; install/remove/enable/disable/update mutate plugin install. |
| `curator` | 19 | R/S/D | Status/usage/ledger read-only; run/pause/pin/archive/restore mutate skills; `purge` deletes. |
| `pets` | 8 | R/S | List/show read-only; install/select/remove change local pet assets. |
| `clipboard` | 1 | R | Reads this machine's clipboard image (`--json`); privacy-sensitive. |
| `journey` | 3 | R/S/D | `list`/`--json` read-only; `edit` changes entries; `delete` removes them. |
| `learning` | 3 | R/S/D | Alias surface of `journey` (learning graph). |
| `memory-graph` | 3 | R/S/D | Alias surface of `journey` (memory graph). |
| `memory` | 4 | R/S/D | `status` read-only; setup/off change memory backend; `reset` deletes stored memory. |
| `tools` | 4 | R/S | `list` read-only; disable/enable change the tool surface. |
| `computer-use` | 5 | R/S | Status/doctor/permissions/screen read-only; `install` changes backend packages. |
| `mcp` | 14 | R/S | List/get/test read-only; add/remove/configure/login/enable/disable mutate MCP servers and credentials. |
| `connectors` | 6 | R/S | List/accounts read-only; connect/rename/disconnect change hosted connector accounts. |
| `connector-transfer` | 0 | S | Processes a Desktop file transfer from stdin (writes files). |
| `sessions` | 25 | R/S/D | List/stats/export read-only (export writes files; `--upload` publishes); rename/pin mutate metadata; delete/prune/archive destructive. |
| `insights` | 0 | R | Analyzes session history for usage/cost/tool patterns (reads private transcripts). |
| `usage` | 0 | R | Shows account rate-limit windows. |
| `monitoring` | 1 | R | Inspects gateway monitoring health/diagnostics. |
| `vault` | 5 | R/S | `list`/`sources` metadata; add/rm/update/key change the encrypted autofill vault (credential-sensitive). |
| `update` | 0 | S/D | Updates the Hermes install; may restart the gateway and interrupt live work. |
| `uninstall` | 0 | D | Uninstalls Hermes Agent (removes installation/state). |
| `acp` | 0 | I/S | Runs an ACP JSON-RPC server over stdio for editor integration. |
| `profile` | 15 | R/S/D | List/show/describe read-only; create/use/rename/export/import mutate profiles; delete/purge delete profile data. |
| `completion` | 0 | R | Prints shell completion script. |
| `dashboard` | 2 | R/S/I | `--status` read-only; bare launch starts web dashboard; `--stop` stops running servers; register/password change auth. |
| `serve` | 0 | R/S/I | `--status` read-only; bare launch starts headless backend; `--stop` stops servers. |
| `webapp` | 2 | R/S/I | `--status` read-only; launch/rebuild serves the Webapp; `--sign-out` revokes sessions; register/password change auth. |
| `desktop` | 0 | I/S | Builds/launches the native desktop app. |
| `gui` | 0 | I/S | Alias for the desktop/gui launch surface. |
| `logs` | 0 | R/I | Reads log files (may contain session/user content); `-f` follows interactively. |
| `prompt-size` | 0 | R | Offline byte breakdown of system prompt/tool schemas (`--json`). |

### 2.4 Subcommand groups

The table lists every top-level command that has subparsers (48 groups). Besides
those, 12 nested groups have their own subparsers: `secrets/bitwarden|bw`,
`secrets/onepassword|op|1password`, `kanban/boards`, `skills/snapshot`,
`skills/tap`, `plugins/pack`, `computer-use/permissions`, `computer-use/screen`,
`vault/key`; together with the root parser node (whose subcommand list is the 77
top-level commands) this yields the 61 parser nodes that have subcommands. All of
them are enumerated verbatim in the CLI inventory JSON.

| Group | Count | Subcommands |
|---|---|---|
| `moa` | 6 | list, ls, configure, config, delete, rm |
| `fallback` | 7 | list, ls, add, remove, rm, clear, check |
| `worktree` | 5 | list, ls, audit, prune, restore |
| `browser` | 2 | close-profile, export-signins |
| `secrets` | 5 | bitwarden, bw, onepassword, op, 1password |
| `egress` | 9 | install, setup, start, stop, restart, reload, status, disable, config |
| `migrate` | 8 | xai, relay, openclaw, claude-code, codex, cursor, grok-bot, openbot |
| `codex-runtime` | 1 | migrate |
| `gateway` | 16 | run, ensure, attach, service-status, tickets, start, stop, restart, status, install, uninstall, list, setup, migrate-legacy, migrate, enroll |
| `proxy` | 3 | start, status, providers |
| `lsp` | 6 | status, list, install, install-all, restart, which |
| `slack` | 1 | manifest |
| `auth` | 10 | add, list, remove, reset, priority, refresh, status, logout, disconnect, upgrade |
| `cron` | 18 | list, create, add, edit, pause, resume, run, cancel, remove, rm, delete, status, runs, history, incidents, notepad, doctor, tick |
| `webhook` | 7 | subscribe, add, list, ls, remove, rm, test |
| `peer` | 10 | add, set, list, ls, remove, rm, dm, run, status, stop |
| `portal` | 5 | login, info, status, open, tools |
| `kanban` | 47 | init, boards, create, swarm, list, ls, show, assign, set-model, reclaim, reassign, diagnostics, diag, link, unlink, claim, comment, attach, attachments, attach-rm, complete, edit, block, schedule, unblock, request-review, request-changes, reopen-review, promote, archive, tail, dispatch, daemon, watch, stats, notify-subscribe, notify-list, notify-unsubscribe, log, runs, heartbeat, assignees, context, specify, decompose, gc, repair |
| `project` | 12 | create, list, ls, show, add-folder, remove-folder, rename, set-primary, use, archive, restore, bind-board |
| `hooks` | 7 | list, ls, test, revoke, remove, rm, doctor |
| `security` | 1 | audit |
| `approvals` | 2 | suggest, test |
| `debug` | 2 | share, delete |
| `checkpoints` | 5 | status, list, prune, clear, clear-legacy |
| `cloud` | 3 | list, transfer, undo |
| `config` | 9 | show, edit, get, set, unset, path, env-path, check, migrate |
| `skin` | 3 | list, use, set |
| `pairing` | 4 | list, approve, revoke, clear-pending |
| `skills` | 21 | trust, untrust, browse, search, install, inspect, list, check, update, audit, uninstall, reset, list-modified, diff, opt-out, opt-in, repair-official, publish, snapshot, tap, config |
| `bundles` | 5 | list, show, create, delete, reload |
| `plugins` | 27 | install, search, browse, validate, update, auto-update, autoupdate, adopt, trust-update-url, check-updates, check, remove, rm, uninstall, list, ls, enable, disable, capabilities, idle-tasks, doctor, pack, show, info, config, configure, settings |
| `curator` | 19 | status, usage, run, pause, resume, pin, unpin, lock, unlock, list-unmanaged, adopt, restore, list-archived, archive, prune, backup, rollback, ledger, purge |
| `pets` | 8 | list, install, select, show, off, scale, remove, doctor |
| `clipboard` | 1 | image |
| `journey` | 3 | list, delete, edit |
| `learning` | 3 | list, delete, edit |
| `memory-graph` | 3 | list, delete, edit |
| `memory` | 4 | setup, status, off, reset |
| `tools` | 4 | list, disable, enable, post-setup |
| `computer-use` | 5 | install, status, doctor, permissions, screen |
| `mcp` | 14 | add, remove, rm, list, ls, get, test, configure, config, login, reauth, logout, enable, disable |
| `connectors` | 6 | list, ls, accounts, connect, rename, disconnect |
| `sessions` | 25 | list, export, delete, prune, archive, optimize, clean-markers, optimize-storage, repair, set-journal-mode, repair-routing, repair-profiles, repair-prompts, refresh-prompts, recover, stats, rename, discard, adopt, pin, unpin, pinned, retitle-skills, browse, import |
| `monitoring` | 1 | status |
| `vault` | 5 | add, list, rm, sources, key |
| `profile` | 15 | list, use, create, delete, describe, show, alias, rename, purge-identity, migrate-identity, export, import, install, update, info |
| `dashboard` | 2 | register, password |
| `webapp` | 2 | register, password |

### 2.5 Interactive slash commands

Source of truth: `hermes_cli/commands.py::COMMAND_REGISTRY` (91 `CommandDef` entries),
plus dynamic sources that are merged at runtime:

- **Quick commands** from user configuration `quick_commands` (category
  "User commands"), see `tui_gateway/command_discovery.py::_catalog_quick_commands`.
- **Plugin commands** registered by plugins (category "Plugin commands").
- **Skill commands**: every interactive skill is exposed as `/<skill-name>` (subject
  to collisions; `agent.skill_commands.get_interactive_skill_commands`), plus
  `/help skills`.
- **Retired names**: 27 legacy names are mapped to a rename notice
  (`hermes_cli/commands.py::RETIRED_COMMANDS`, e.g. `/sessions` → `/resume`,
  `/platform` → `/platforms`, `/reload-mcp` → `/reload mcp`). They are not commands
  themselves.
- Availability is context-dependent: CLI vs gateway (`cli_only`/`gateway_only`),
  configuration gates (`gateway_config_gate`, e.g. `/verbose`), and per-command
  busy policy while the agent is running.

| Slash command | Category | Flags / arguments | Class | Notes |
| --- | --- | --- | --- | --- |

| Slash | Category | Flags / arguments | Class | Notes |
|---|---|---|---|---|
| `/approvals` | Configuration | `[manual\|smart\|off]` | S | Shows or sets the persistent dangerous-command approval mode. |
| `/autoprune` | Configuration | `[on\|off\|later\|status]` | S | Turns automatic session pruning on/off. |
| `/busy` | Configuration | `[queue\|steer\|interrupt\|status]` | S | Controls behaviour of messages while Hermes is working. |
| `/config` | Configuration | CLI only | R | Shows current configuration (CLI only). |
| `/fast` | Configuration | `[normal\|fast\|auto\|cold\|ultrafast\|status] [--global]` | S | Manages fast-mode processing setting. |
| `/footer` | Configuration | `[on\|off\|status]` | S | Toggles gateway runtime-metadata footer. |
| `/model` | Configuration | `[model\|reset] [--provider name] [--reasoning level] [--global\|--session] [--refresh] \| --runtime [auto\|codex_app_server]` | S | Switches model for the session or globally. |
| `/personality` | Configuration | `[name]` | S | Sets a predefined personality. |
| `/reasoning` | Configuration | `[level\|show\|hide\|full\|clamp] [--global]` | S | Manages reasoning effort and display. |
| `/skin` | Configuration | CLI only — `[name]` | S | Shows or changes the display skin. |
| `/statusbar` | Configuration | CLI only; aliases: /sb — `[battery [on\|off\|status] \| indicator [ascii\|emoji\|kaomoji\|unicode]]` | S | Toggles context/model status bar; battery/indicator settings. |
| `/timestamps` | Configuration | CLI only; aliases: /ts — `[on\|off\|status]` | S | Toggles message timestamps. |
| `/verbose` | Configuration | CLI only — `[off\|new\|all\|verbose]` | S | Cycles tool progress display verbosity. |
| `/voice` | Configuration | `[on\|off\|tts\|status]` | S | Toggles voice mode / TTS. |
| `/wake` | Configuration | CLI only — `[on\|off\|status]` | S | Toggles the wake-word listener. |
| `/yolo` | Configuration | — | S | Toggles YOLO mode: skips all dangerous-command approvals (security-sensitive). |
| `/quit` | Exit | CLI only; aliases: /exit — `[--delete]` | I/D | Exits the CLI; `--delete` also removes session history. |
| `/billing` | Info | `[topup\|upgrade]` | R/S | Shows balance/plan; `topup`/`upgrade` navigate purchase flow. |
| `/copy` | Info | CLI only — `[number]` | R | Copies the last assistant response to clipboard. |
| `/debug` | Info | `[upload\|nous upload\|local]` | R/S | Shows debug report; `upload` shares it externally. |
| `/diff` | Info | `[staged\|all\|session] [--stat] [path...]` | R | Shows git changes in the working directory. |
| `/help` | Info | `[<page>\|skills\|<filter>]` | R | Shows available commands or filters them. |
| `/image` | Info | CLI only — `<path>` | S | Attaches a local image file for the next prompt. |
| `/insights` | Info | `[days]` | R | Shows usage insights and analytics. |
| `/login` | Info | — | S/I | Signs in with a Nous account. |
| `/palette` | Info | CLI only | I | Opens the fuzzy command palette. |
| `/paste` | Info | CLI only | S | Attaches a clipboard image to the next prompt. |
| `/platforms` | Info | `[list\|pause <name>\|resume <name>]` | R/S | Lists platform status; pause/resume messaging platform reconnects. |
| `/profile` | Info | — | R | Shows active profile name and home. |
| `/update` | Info | — | S/D | Updates Hermes Agent. |
| `/usage` | Info | `[reset [--force]]` | R/S | Shows usage/rate limits; `reset` redeems a banked limit reset. |
| `/version` | Info | aliases: /v | R | Shows Hermes Agent version; alias /v. |
| `/whoami` | Info | — | R | Shows slash-command access level. |
| `/agents` | Session | aliases: /tasks | R | Shows active agents and running tasks; alias /tasks. |
| `/approve` | Session | gateway only — `[session\|always]` | S | Approves a pending dangerous command (gateway only). |
| `/backup` | Session | CLI only — `[snapshot [list\|create [label]\|restore <id>\|prune [N]] \| export [profile] [-o out.tar.gz] \| import <archive.tar.gz> [--name <name>]]` | S/D | State snapshots and profile archives; `restore`/`import` replace state. |
| `/bg` | Session | `<prompt>` | S | Runs a prompt in a separate background session. |
| `/branch` | Session | aliases: /fork — `[--here] [name]` | S | Branches the session into a new thread; alias /fork. |
| `/btw` | Session | `<question>` | S | Asks a side question; triggers an LLM call without interrupting. |
| `/clear` | Session | CLI only | S/I | Clears the screen and starts a new session. |
| `/compress` | Session | aliases: /compact — `[here [N] \| focus topic \| --preview\|--dry-run]` | S | Compresses conversation context; `--preview`/`--dry-run` read-only. |
| `/context` | Session | aliases: /ctx — `[all]` | R | Shows detailed context-window usage; alias /ctx. |
| `/deny` | Session | gateway only — `[all] [reason]` | S | Denies a pending dangerous command (gateway only). |
| `/discard` | Session | — | S | Drops a turn lost when Hermes restarted so the queue runs again. |
| `/goal` | Session | `[text \| -- <text> \| draft <text> \| show \| add <criterion> \| remove <N\|all> \| subgoals \| gate add <cmd> \| pause \| resume \| clear \| status \| wait <pid> \| unwait]` | S | Sets/edits a standing goal and its gates/waits. |
| `/handoff` | Session | CLI only — `<platform>` | S | Hands the session off to a messaging platform. |
| `/history` | Session | CLI only | R | Shows conversation history (private content). |
| `/journey` | Session | CLI only; aliases: /learning, /memory-graph — `[list\|delete <id>\|edit <id>]` | R/S/D | `list` read-only; `edit` changes entries; `delete` removes them. |
| `/loop` | Session | `[interval] <prompt> [--times N] [--forever] [--later] [--until <condition>] \| status \| pause \| resume \| stop` | S | Schedules a recurring prompt in this session; status is read-only. |
| `/moa` | Session | `<prompt>` | S | Runs one prompt through the Mixture-of-Agents preset. |
| `/mute` | Session | gateway only — `[duration]` | S | Silences this chat until /mute is sent again (gateway only). |
| `/new` | Session | aliases: /reset — `[name]` | S | Starts a new session (fresh id + history); alias /reset. |
| `/pause` | Session | `[reason \| off]` | S | Global emergency stop; `/pause off` resumes. |
| `/plan` | Session | `[task]` | S | Writes a markdown plan to .hermes/plans/ without executing it. |
| `/prompt` | Session | CLI only; aliases: /compose — `[initial text]` | I/S | Composes the next prompt in $EDITOR and sends it. |
| `/queue` | Session | aliases: /q — `[<prompt>\|list\|edit N <prompt>\|rm N\|move A B\|clear]` | R/S | `list` read-only; add/edit/rm/move/clear change queued prompts. |
| `/redraw` | Session | CLI only | R/I | Forces a full terminal repaint. |
| `/refine` | Session | `[focus instructions]` | S | Reviews the conversation and writes lessons to memory/skills. |
| `/restart` | Session | gateway only | S/D | Gracefully restarts the gateway after draining active runs. |
| `/resume` | Session | `[name\|id\|number \| all \| full \| search <query>]` | S | Browses previous sessions or switches to one. |
| `/retry` | Session | — | S | Resends the last message to the agent (new model/tool effects). |
| `/review` | Session | `[review instructions]` | S | Spawns an independent subagent review. |
| `/rewind` | Session | CLI only — `[N \| fork N]` | I/S | Rewinds to an earlier prompt to edit/resend or fork. |
| `/rollback` | Session | `[number] [--all]` | D | Lists or restores filesystem checkpoints (overwrites working files unless hand-edited). |
| `/save` | Session | `<json\|md\|html> [filename] [redact]` | S | Exports the current conversation to json/md/html; may include private content. |
| `/sethome` | Session | gateway only | S | Sets this chat as the home channel (gateway only). |
| `/start` | Session | gateway only | R | Gateway start ping acknowledgement; no reply. |
| `/status` | Session | — | R | Shows session, model, token and context info. |
| `/steer` | Session | aliases: /s — `<prompt>` | S | Injects a message after the next tool call. |
| `/stop` | Session | — | S | Interrupts the running turn and stops session background work. |
| `/title` | Session | `[name]` | S | Sets the current session title. |
| `/topic` | Session | gateway only — `[off\|help\|session-id]` | S | Enables/inspects Telegram DM topic sessions (gateway only). |
| `/undo` | Session | `[N]` | S | Backs up N user turns and re-prompts. |
| `/worktree` | Session | CLI only — `[new [--anyway] [name]\|list\|prune [--dry-run]]` | S/D | Shows/lists/creates/prunes isolated git worktrees (`prune` deletes). |
| `/blueprint` | Tools & Skills | aliases: /bp — `[name] [slot=value ...]` | S | Sets up an automation from a blueprint template. |
| `/browser` | Tools & Skills | CLI only — `[connect\|disconnect\|status]` | S | Connects/disconnects browser tools via CDP. |
| `/bundles` | Tools & Skills | — | R | Lists skill bundles and their aliases. |
| `/cron` | Tools & Skills | CLI only — `[subcommand]` | S/I | Manages scheduled tasks. |
| `/curator` | Tools & Skills | `[subcommand]` | S/I | Background skill maintenance (status/subcommands). |
| `/init` | Tools & Skills | `[notes]` | S | Generates or updates AGENTS.md from a repo scan. |
| `/kanban` | Tools & Skills | `[subcommand]` | S/I | Multi-profile collaboration board mutations. |
| `/learn` | Tools & Skills | `<what to learn from>` | S | Learns a reusable skill from a description/source. |
| `/mcp` | Tools & Skills | CLI only | S/I | Interactive MCP server manager. |
| `/memory` | Tools & Skills | `[pending\|approve\|reject\|approval] [id\|on\|off]` | S | Reviews pending memory writes / toggles approval gate. |
| `/pet` | Tools & Skills | CLI only — `[toggle\|list\|scale <n>\|hatch <description>\|<slug>]` | S/I | Toggles or adopts a petdex mascot. |
| `/plugins` | Tools & Skills | CLI only — `[update\|auto-update [on\|off]]` | S | Lists plugins; updates/auto-update settings. |
| `/reload` | Tools & Skills | `[mcp\|skills]` | S | Reloads MCP servers or the skills list. |
| `/skills` | Tools & Skills | CLI only | S/I | Searches/installs/inspects/manages skills (hub mutations interactive). |
| `/suggestions` | Tools & Skills | aliases: /suggest — `[accept\|dismiss N \| catalog]` | S | Reviews/accepts/dismisses suggested automations. |
| `/tools` | Tools & Skills | CLI only — `[list\|disable\|enable] [name...]` | S | Lists, enables or disables tools (interactive). |
| `/toolsets` | Tools & Skills | CLI only | R | Lists available toolsets. |

Notable slash behaviour for an adapter:

- `/yolo` disables dangerous-command approvals; `/approvals` changes the persistent
  approval mode; both are security-relevant state changes.
- `/rollback`, `/backup ... restore|import`, `/quit --delete`, `/worktree ... prune`,
  `/restart`, `/update` are potentially destructive.
- `/retry`, `/bg`, `/btw`, `/review`, `/refine`, `/learn`, `/queue`, `/steer`,
  `/goal`, `/loop`, `/moa` and `/prompt` cause agent turns or persistence effects.
- `/clear`, `/redraw`, `/history`, `/prompt`, `/rewind`, `/worktree`, `/backup`,
  `/config`, `/statusbar`, `/timestamps`, `/verbose`, `/skin`, `/wake`, `/tools`,
  `/mcp`, `/toolsets`, `/skills`, `/pet`, `/cron`, `/browser`, `/plugins`,
  `/palette`, `/copy`, `/paste`, `/image`, `/quit` are CLI-only.
- `/start`, `/topic`, `/approve`, `/deny`, `/sethome`, `/mute`, `/restart` are
  gateway-only.
- Slash commands execute Python handlers inside the session process; they are not a
  subprocess surface. They cannot be invoked by setting `argv` of a new CLI process
  unless an interactive/scripted frontend is used.

---

## 3. Available APIs, sockets, RPC interfaces and machine-readable outputs

### 3.1 Machine-readable CLI outputs

| Mechanism | Syntax | Notes |
| --- | --- | --- |
| One-shot prompt | `hermes -z "PROMPT"` / `hermes --oneshot` | Prints only the final response text to stdout; no banner/session id; approvals auto-bypassed. Runs a real agent turn. |
| One-shot usage report | `hermes -z ... --usage-file PATH` | JSON report written to PATH even when the run fails. |
| Chat single-query | `hermes chat -q "..." --format text|stream-json` | `stream-json` is newline-delimited JSON events (JSONL), implies quiet, cannot combine with `--tui`. |
| JSON flags | 70 parser nodes expose `--json` | e.g. `config get --json`, `prompt-size --json`, `gateway ensure/attach/service-status/tickets/migrate --json`, `sessions export --format jsonl`, `send --json`, `skills search --json`, `plugins list --json`, `usage --json`, `security audit --json`, many `kanban ... --json`. |
| Session export | `hermes sessions export --format {jsonl,md,qmd,html,trace}` | Writes transcripts; privacy-sensitive; `--upload` publishes. |
| Shell completion | `hermes completion {bash,zsh,fish}` | Generates completions from the argparse parser. |
| `--version` | `hermes --version` / `hermes -V` | Stable human/script version line. |

Gaps: `hermes status`, `hermes sessions list`, and `hermes gateway status` do **not**
offer `--json`; their output is human-formatted text. `hermes doctor` offers no JSON.
`hermes logs` has no JSON mode. Text parsing of these commands would be fragile.

### 3.2 Gateway local control socket

- Path: `$HERMES_HOME/gateway.sock` (default `/home/lbarjak/.hermes/gateway.sock`),
  or a private fallback path pointed to by `$HERMES_HOME/gateway.sock.path`;
  Windows: named pipe `\\.\pipe\hermes-gateway-<hash>`.
- POSIX permissions: mode `0600`, owned by the user; peer identity is verified via
  `SO_PEERCRED`; the filesystem ACL is the authentication boundary
  (`gateway/control_socket.py:1-15`, `gateway/control_socket.py:479-504`).
- Framing: **one JSON request line in, one JSON response line out**, then close.
  Protocol version `1`; request max 64 KiB, response max 512 KiB; default client
  timeout 2 s (`gateway/control_socket.py:26-40`).
- Core verbs: `identify`, `status`, `resolve-profile`, `session-ticket`.
- Verbs registered by the gateway runtime (`gateway/run_bootstrap.py:439-466`):
  `pause-for-update`, `cancel-update-pause`, `rescan-profiles`,
  `migrate-profile-identity`, `unserve-profile`, `serve-profile`,
  `purge-profile-identity`, `active-work`, `reload-plugins`,
  `reconcile-platforms`, `relay-link`, `cron-fire`, `cron-run-now`.
- Webapp verbs (`gateway/webapp_listener.py:562-563`): `webapp-status`,
  `webapp-launch`, `webapp-sign-out`.
- Hosted transport private verbs: `hosted-attest`, `hosted-producer`.
- Private verbs and `session-ticket` require an authenticated same-user peer and the
  exact private envelope (`protocol:1`, `verb`, `id`, `params`) — `session-ticket`
  requires `profile_id`, `instance_id`, `purpose`, and optionally `scope`,
  `subject`, `restart_wait`, `via`.
- `identify` returns (among other fields): `protocol`, `kind`, `pid`, `profile`,
  `hermes_home`, `supervisor`/`launch_supervisor`, `code_sha`, `code_version`,
  `runtime_protocol`, `instance_id`, `authority_epoch`, `capabilities`,
  `api_origin`, `served_profiles`, `state`. `status` returns runtime status:
  `gateway_state`, `active_agents`, `active_work`, `platforms`, `code_sha`,
  `code_version`, `served_profiles`, `session_store`, etc.
- Important limitation: this socket is **coordination and liveness**, not a prompt
  or session-content API. It has no verb that submits a prompt, reads a transcript or
  controls a live session. `session-ticket` only mints a single-use WebSocket ticket.

Live probe (read-only) on the running instance: `identify` and `status` both answered
`ok: true`; the gateway reported `state: ready`, `profile: default`,
`code_sha: 3158e0779add50282a6fa69e16e4eb2a26a9a623`, `code_version: 1.0.4`,
`runtime_protocol: 1`, `api_origin: http://127.0.0.1:40253`, capabilities
`['session-authority-v1', 'durable-admission-v1', 'event-replay-v1']`.

### 3.3 Gateway HTTP/WebSocket application (`hermes serve`, `dashboard`, `gateway run`)

`hermes serve` is documented in its own `--help` as "the JSON-RPC/WebSocket gateway
the desktop app and remote clients connect to. Headless: it never opens a browser
UI." `hermes gateway run` starts the same FastAPI/ASGI application on a private
loopback listener (ephemeral port unless `gateway.api_port` is pinned), and `hermes
dashboard` is the browser UI variant.

- HTTP surface: 365 distinct method+path route declarations in
  `hermes_cli/web_routers/*.py` and `hermes_cli/web_server*.py` (157 GET, 139 POST,
  33 PUT, 24 DELETE, 3 PATCH, 9 WebSocket); the source comments describe the mounted
  dashboard app as "about 690 routes" (`hermes_cli/web_server_boundary.py:5`). The
  route table is in
  [`docs/assessments/HERMES-001_http_routes.tsv`](HERMES-001_http_routes.tsv).
- WebSocket endpoints (`hermes_cli/web_routers/chat_ws.py`): `/api/ws` (gateway
  JSON-RPC), `/api/console`, `/api/pty`, `/api/pub`, `/api/events`; plus
  `/api/display/ws`, `/api/audio/transcribe-stream`, `/api/audio/speak-stream`.
- JSON-RPC protocol on `/api/ws` (`tui_gateway/ws.py:866+`,
  `tui_gateway/AGENTS.md`): newline-delimited JSON-RPC 2.0 frames over a WebSocket;
  server sends a `gateway.ready` event immediately after accept; client→server
  methods, server→client requests (`approval`, `clarify`, `sudo`, `secret`,
  `vault.*`, `connection`, ...) and server→client `event` notifications. The wire
  contract is declared in Python under `tui_gateway/contracts/*.py`, generated for
  TypeScript, and includes OpenRPC output
  (`gateway-contract.openrpc.json` generated by `scripts/gen_gateway_contracts.py`).
- Contracted method names: **291 distinct** (42 `session.*`, 25 `groups.*`,
  15 `projects.*`, 15 `pet.*`, 12 `shared_metrics.*`, 11 `mcp.*`, 9 `vault.*`,
  8 `prompt.*`, 8 `display.*`, ...). A complete list by namespace is in
  [`docs/assessments/HERMES-001_gateway_rpc_methods.json`](HERMES-001_gateway_rpc_methods.json).
  Important read-only/status methods include `ping`, `commands.catalog`,
  `command.resolve`, `complete.slash`, `runtime.describe`, `session.list`,
  `session.active_list`, `session.info`, `session.status`, `session.usage`,
  `session.stats`, `tools.list`, `toolsets.list`, `model.options`, `config.get`,
  `config.show`, `cron.status`, `mcp.servers.list`, `profiles.list`,
  `projects.list`, `gateway.capabilities`, `client.capabilities`.
  Important state-changing methods include `session.create`, `session.resume`,
  `session.activate`, `session.title`, `session.branch`, `session.close`,
  `session.delete`, `session.prune`, `prompt.submit`, `prompt.cancel`,
  `session.steer`, `session.interrupt`, `approval.respond`, `clarify.respond`,
  `config.set`, `model.*` selectors, `skills.manage`, `cron.submit/cancel/manage`,
  `shell.exec`, `cli.exec`, `slash.exec`, `command.dispatch`, `rollback.restore`.
- Authentication:
  - The listener applies Host-header validation (DNS-rebinding defense) and a
    loopback peer check; a non-loopback bind or a non-loopback `public_url` engages
    the OAuth/sign-in gate.
  - `GET /api/health`, `/api/status`, `/api/config/defaults`, `/api/config/schema`,
    `/api/model/info`, `/api/dashboard/themes`, `/api/dashboard/plugins`, and
    `/api/cron/fire` are public (the last validates its own JWT)
    (`hermes_cli/dashboard_auth/public_paths.py`). Everything else under `/api/`
    requires the session token (`X-Hermes-Session-Token` header or
    `Authorization: Bearer`), or the gated-mode cookie, or a native ticket
    (`hermes_cli/web_server.py:307-335, 340-370, 474-500`).
  - The loopback session token comes from `HERMES_DASHBOARD_SESSION_TOKEN` (plain or
    `file:<path>`) or is randomly minted per server start and dies with the process
    (`hermes_cli/web_server_session_token.py`). A browser gets it through a
    one-use launch link; a local client that needs it must be same-user and obtain
    it from the process environment/launch channel. It is not printed by `--status`.
  - WebSocket auth on loopback accepts a one-use ticket (preferred) or `?token=`;
    tickets are minted through authenticated endpoints. A ticket is scoped to one
    socket and one profile; `hermes gateway attach --json` mints the native
    `/api/ws` ticket directly.
  - `/api/status` on the running gateway returned `auth_required: false` (the
    loopback OAuth gate is not engaged), `gateway_running: true`,
    `gateway_state: "running"`, `gateway_platforms: {}`; `/api/health` returned
    `{"ok":true,"version":"1.0.4","commit":"3158e0779add50282a6fa69e16e4eb2a26a9a623","auth_required":false}`.
    The absence of a per-request session token on the other routes still enforces
    401; `auth_required: false` does not make `/api/*` public.
- Stability: this is an internal contract shared by Hermes' own TUI, Desktop,
  dashboard and CLI clients, not a published third-party SDK. Method names and
  payloads are checked by Hermes' own generated tests, but there is no documented
  compatibility promise for external consumers. Clients are expected to inspect
  `runtime.describe`, the `gateway.ready` payload and capability flags, and to
  handle `-32601` unknown-method responses and `client_code_sha` differences.

### 3.4 `hermes gateway attach --json` (documented machine-readable attach receipt)

This is the cleanest CLI-level entry point for an external local client. Its own
`--help` says it prints "the WebSocket URL of the gateway serving this profile and
one single-use session ticket for it, for a local client that dials `/api/ws`
itself. The ticket is a credential ... expires 30 seconds after it is minted."

```bash
hermes gateway attach --json            # discover only; never starts a gateway
hermes gateway attach --json --start    # may start a gateway if none serves the profile
```

The JSON receipt includes the `ensure`-style verdict and, when attachable, fields
`url`, `protocol` (`hermes-gateway-v1`), `protocols` (the dial list, e.g.
`["hermes-gateway-v1", "hermes-gateway-ticket.<ticket>"]`), and `ticket`. It also
carries `endpoint`, `client_code_sha`, and `start_context`. Exit codes follow
`hermes gateway ensure`: 0 attached, 2 invalid invocation, 5 absent/starting/deadline,
4 authorization/profile/session refusal, 6 draining, 7 inaccessible/conflict, 3
incompatible (`hermes_cli/gateway_runtime_cli.py:1-90`). Without `--start` it only
discovers and mints a ticket; it does not launch or wake the daemon.

### 3.5 OpenAI-compatible API server platform (optional, currently inactive)

`gateway/platforms/api_server.py` implements an aiohttp server (default
`127.0.0.1:8642`, configured by `platforms.api_server.extra.host/port` or
`API_SERVER_HOST`/`API_SERVER_PORT`). It is enabled only when the `api_server`
platform is enabled in config (`platforms.api_server.enabled: true` or the
corresponding env seeding) and requires an API key (`platforms.api_server.extra.key`
or `API_SERVER_KEY`; the adapter refuses an unauthenticated startup on the default
path). Endpoints (from the module docstring and `_http_route_table`):

- `POST /v1/chat/completions`, `POST /v1/responses`,
  `GET/DELETE /v1/responses/{id}`, `POST /v1/runs`,
  `GET /v1/runs/{id}`, `GET /v1/runs/{id}/events`,
  `POST /v1/runs/{id}/approval`, `POST /v1/runs/{id}/steer`,
  `POST /v1/runs/{id}/stop`, `POST /v1/runs/{id}/resolve-unknown`;
- `GET /v1/models`, `GET /v1/capabilities`, `GET /v1/skills`,
  `GET /v1/toolsets`, `GET /v1/health`;
- `GET /api/sessions` and session resources (the `session_resources` and
  `session_chat` capabilities advertise `/api/sessions/{id}/chat`),
  `POST /api/jobs` (jobs are admin-disabled by default);
- session continuity headers `X-Hermes-Session-Id` and `X-Hermes-Session-Key`
  (the latter requires API key authentication);
- optional per-client model routing via `platforms.api_server.extra.model_routes`.

This is the most stable-looking HTTP/JSON surface for an external integration, but
it is a separate gateway platform: on the assessed installation
`gateway_platforms: {}` and no 8642/8644 listener was present, so it is inactive
until the user changes configuration and restarts the gateway. It is a first-class
product surface (`hermes peer` uses it for bot-to-bot DMs), not a small add-on.

### 3.6 Webhook ingress platform (optional, currently inactive)

`gateway/platforms/webhook.py` is a generic aiohttp webhook receiver (default port
`8644`, host defaults to all interfaces when unset; override with
`platforms.webhook.extra.host/port`). It requires an HMAC secret per route (a
non-loopback bind refuses the `INSECURE_NO_AUTH` test secret). Routes:

- `GET /health`
- `POST /webhooks/{route_name}`
- `POST /p/{profile}/webhooks/{route_name}` (multiplexed profiles)
- `* /p/{profile}/{tail:.*}` (secondary inbound-port platforms under the shared
  listener)

Dynamic subscriptions are managed with `hermes webhook subscribe|add|list|remove|test`
(stored in `webhook_subscriptions.json` under the profile home; a `--prompt` template
renders `{dot.notation}` payload fields; `--deliver-only` skips the agent and pushes
the rendered message to a real delivery target; `--script` filters payloads; default
rate limit 30/min; default max body 1 MB; idempotency TTL 1 hour). A webhook POST
starts/queues an agent run in the route's session; it does not attach a client to an
existing interactive session. It can be enabled by env or config
(`WEBHOOK_ENABLED` / `webhook.enabled` or the `webhook` platform entry). Not enabled
on this installation.

### 3.7 ACP stdio server

`hermes acp` (or `hermes-acp`) runs an Agent Client Protocol JSON-RPC server over
**stdio**: stdout is reserved for ACP JSON-RPC, logs go to stderr
(`acp_adapter/entry.py`). It is intended for editor integration (VS Code, Zed,
JetBrains) and requires `agent-client-protocol`; `--check` verifies dependencies,
`--version` prints the ACP version. It is a child-process protocol, not a local
socket or network API, and cannot attach to an already-running session.

### 3.8 Outbound messaging: `hermes send`

`hermes send --to TARGET [--json] [--file PATH] [--subject LINE] [--quiet] [message]`
sends text to a configured messaging platform using the gateway's stored credentials;
for bot-token platforms it does not require a running gateway and never invokes an
LLM. It is one-way delivery only, not a query or control interface. `--list` shows
available targets.

### 3.9 Interface summary

| Interface | Transport | Endpoint / path | Auth boundary | Can read state | Can submit prompt / control session |
| --- | --- | --- | --- | --- | --- |
| CLI `--help`, `--version`, `completion` | process stdio | `hermes ...` | OS user | yes (no state) | no |
| CLI one-shot `-z`, `chat -q`, `--format stream-json` | process stdio | `hermes` | OS user + provider auth | no | yes (new/own session; real LLM/tool cost) |
| CLI JSON subcommands (`--json`, 70 nodes) | process stdio | `hermes <cmd> --json` | OS user | usually | varies; many mutate |
| Gateway control socket | AF_UNIX SOCK_STREAM (Windows named pipe) | `$HERMES_HOME/gateway.sock`, JSON-lines, protocol 1 | same OS user, 0600, SO_PEERCRED | `identify`, `status`, `active-work` | no prompt; mints `session-ticket` for WS |
| `hermes gateway attach --json` | process + control socket | CLI → `api_origin` + one-use ticket | same OS user | gateway verdict | provides ticket for `/api/ws` |
| Gateway WebSocket JSON-RPC | WebSocket `/api/ws` (newline-delimited JSON-RPC 2.0) | loopback `api_origin` + ticket subprotocol | single-use scoped ticket (30 s) | `session.list/info/status/usage/...` | yes: `session.resume/activate`, `prompt.submit`, `session.steer/interrupt`, approvals/clarify |
| Gateway HTTP REST | HTTP | `http://127.0.0.1:<api_port>/api/...` (ephemeral unless pinned) | session token / ticket / gated cookie; public subset | health/status/config schema; sessions with token | session/CRUD routes depend on token; no generic prompt REST route is documented outside session chat routes |
| OpenAI-compatible API server platform | HTTP/SSE (aiohttp) | `http://127.0.0.1:8642/v1/...` | `API_SERVER_KEY` bearer | `/v1/models`, `/v1/capabilities`, `/api/sessions` | yes: `/v1/chat/completions`, `/v1/responses`, `/v1/runs` + approval/steer/stop |
| Webhook platform | HTTP POST (aiohttp) | `http://<host>:8644/webhooks/<route>` | per-route HMAC signature | `GET /health` | starts a new agent run (template/script), no attach |
| ACP server | JSON-RPC over stdio | `hermes acp` | OS user (child process) | editor-controlled | yes, for the child session only |
| TUI/Desktop sidecar | stdio JSON-RPC | `tui_gateway.entry` | parent process only | session state | in-process only |
| `hermes send` | CLI → platform credentials | outbound only | stored platform tokens | targets list | no |

---

## 4. Can an external application interact with an already running Hermes session?

**Short answer: yes for sessions hosted by the profile's gateway, but only through
the gateway's ticketed WebSocket JSON-RPC (or an enabled API-server platform), not
by writing to the CLI process's stdin or attaching a PTY.**

Details, with evidence:

1. **Where a session lives in 1.0.4.** The normal classic CLI launch uses
   `hermes_cli/gateway_agent.py` as its `AIAgent` implementation — its module docstring
   is "The AIAgent surface main's HermesCLI uses, backed by the shared gateway
   session" — and `hermes_cli/main.py:1464` comments that the classic CLI
   (interactive, `-q`/`-Q`) is `HermesCLI` with a gateway-backed agent. The TUI/Ink
   documentation (`ui-tui/CANONICAL_GATEWAY.md`) states that Ink attaches to the
   profile's shared gateway owner over an authenticated WebSocket
   (`hermes-gateway-v1`), never to a private child, and that closing Ink detaches
   without stopping the gateway. The gateway's own listener docstring says every
   local CLI/TUI/Desktop session is served by the ticketed `/api/ws`
   (`gateway/run_api.py:7`). Therefore a standard interactive session started with
   this install is a live session inside the profile gateway, and the gateway can be
   reached by another same-user local process.
2. **How to attach.** An external local client should run
   `hermes gateway attach --json` (without `--start`) to obtain `url`, `protocol`,
   `protocols`, and a single-use `ticket` (30 s TTL). It then dials the URL
   (`ws://127.0.0.1:<port>/api/ws`) offering the subprotocols
   `hermes-gateway-v1` and `hermes-gateway-ticket.<ticket>`. After `gateway.ready`,
   it can call `runtime.describe`, `session.list`, `session.resume` (by id),
   `session.activate` (attach a frontend to an already-live session without closing
   the previous viewer), `session.events.since` and `client.hello` for replay. This
   is exactly the path Hermes' own TUI bootstrap and desktop/CLI clients use
   (`hermes_cli/gateway_client.py::connect_gateway`, `ui-tui/scripts/gateway_bootstrap.py`).
   The `tui_gateway/session_lifecycle.py::_rebind_live_transport` code keeps a
   `viewers` map and does not displace existing subscribers; multiple viewers of one
   live session are supported.
3. **What an attached client can do.** A ticket minted with `purpose='interactive'`
   grants capabilities `session:create`, `session:read`, `session:submit`,
   `session:control`, `session:approve`, `session:respond`
   (`gateway/runtime_bootstrap.py:9-12`), scoped to one profile by default
   (`scope: "profile"`). With the session's granted authority, a client can read the
   transcript/events, submit prompts (`prompt.submit`), steer/interrupt, and answer
   pending approvals/clarifications. If a client submits work, it must handle
   server→client requests (`approval`, `clarify`, `sudo`, `secret`, `vault.*`,
   `connection`), or the agent turn can stall waiting for an answer. A read-only
   viewer only needs to read; it will still receive open-request replay if it
   resumes a session with pending prompts.
4. **What does not work.**
   - There is no documented interface to inject text into the stdin of an arbitrary
     already-running CLI/TUI process, nor to attach to it through a PTY.
   - The control socket cannot read sessions or send prompts; it only reports
     liveness/status and mints tickets/coordinates lifecycle.
   - A gateway that is stopped/restarting has no live session; the stored session
     can be resumed in a new gateway process, but in-flight work is interrupted.
   - A session in a different OS user's gateway is unreachable: the socket is 0600,
     peer credentials are checked, and the WebSocket listener is loopback-only with
     Host validation. Non-loopback exposure requires the sign-in gate / explicit
     auth configuration.
   - The `/api/ws` wire contract is internal and versioned by `runtime_protocol`
     and `runtime.describe` capability flags. A client that ignores
     `client_code_sha`/protocol mismatches should expect refusal or undefined
     behavior after a Hermes update.
5. **Simpler alternatives that do not attach to an existing session.**
   - `hermes gateway attach --json --start` (or `hermes gateway ensure --json`)
     starts a gateway if none serves the profile and then mints a ticket; this is a
     state change and must be an explicit user choice.
   - `hermes -z "..."` / `hermes chat -q ...` starts/uses its own gateway session and
     returns text or JSONL. Useful for scripted tasks, not for observing or steering
     an interactive conversation.
   - Enabling `platforms.api_server` gives an OpenAI-compatible HTTP API for new runs
     and sessions; enabling the webhook platform gives signed event-triggered runs.
     Both require config changes and a gateway restart; neither is active on this
     installation.
6. **Live-instance observation.** The running gateway (`pid` owned by the user,
   started via `hermes gateway run` under systemd supervision) answered both control
   verbs and the public health/status endpoints; `gateway_platforms` was `{}` and no
   8642/8644 listener was present. This confirms the local control socket and the
   loopback HTTP/WS listener exist now, while api_server/webhook/ACP are not active.

---

## 5. Command discovery and configuration interfaces

### 5.1 Command discovery

| Mechanism | What it exposes | Notes |
| --- | --- | --- |
| `hermes --help`, `hermes <command> --help` | argparse help for every command/subcommand | 77 top-level commands; help calls exit before doing work. |
| `hermes completion bash|zsh|fish` | shell completion script generated from the argparse parser | Requires no running agent. |
| `hermes prompt-size --json` | fixed prompt budget breakdown (system prompt, skills index, memory, user profile, tool schemas) | Offline, no API call (`--platform` selects a simulated surface). |
| `/help`, `/help <page>`, `/help skills`, `/help <text>` | interactive slash help, skills list, filtered search | Available in CLI and gateway surfaces (per-command permission/availability filters). |
| `/palette` | fuzzy command palette | CLI only. |
| Autocomplete | prompt_toolkit completer over the same registry (`hermes_cli/commands_completion.py`) | Suggests commands, aliases, subcommands and paths. |
| RPC `commands.catalog` | categorized slash registry plus dynamic sources | Payload fields: `pairs`, `sub`, `canon`, `commands`, `categories`, `skills`, `skill_count`, `warning`, `plugin_discovery_error`, `plugin_commands`, `plugin_busy_commands`, `retired`. Includes quick commands, plugin commands and skill aliases; cached with stale-while-revalidate and scope-aware (`tui_gateway/command_discovery.py:400-438, 514-560`). |
| RPC `command.resolve`, `complete.path`, `complete.slash`, `command.dispatch`, `slash.exec` | command resolution, completion, execution | Execution methods are state-changing/agent-invoking. |
| RPC `runtime.describe` | runtime version/capability description and supported session-create parameters | Use before assuming a method or parameter exists. |
| `hermes gateway tickets --probe` | protocol version and ticket purposes | Read-only; live output `{"protocol":1,"purposes":["native-http","native-profile-create","native-profile-registry","interactive"],"windows_service_session":false}`. |
| `hermes tools list`, `hermes toolsets` (slash), `hermes skills`, `hermes plugins list` | enabled tool/skill/plugin surfaces | Some require config/plugin loading; `list`/`search`/`inspect` are read-only. |

Discovery limitations: the CLI argparse surface is static Python code and cannot be
queried as JSON directly without running the Hermes interpreter or parsing `--help`;
there is no `hermes commands --json` command. `commands.catalog` is the structured
runtime inventory for slash commands, not for CLI subcommands.

### 5.2 Configuration interfaces

| Interface | Type | Examples / notes |
| --- | --- | --- |
| Configuration files | YAML + dotenv | `$HERMES_HOME/config.yaml` (default `~/.hermes/config.yaml`) and `$HERMES_HOME/.env`; `cli-config.yaml.example` is the annotated reference (config version currently 59 per `/api/status`). Profiles live under `~/.hermes/profiles/<name>/`; `hermes -p <name>` selects one per invocation. Never read `.env` or secret values in an assessment. |
| `hermes config` | CLI | `show` (reads current config), `get KEY [--json]`, `path`, `env-path`, `check`, `edit`, `set KEY VALUE`, `unset KEY`, `migrate`; `hermes config check` reports missing/outdated keys. `hermes config path`/`env-path` are safe read-only path queries. |
| `hermes doctor` / `hermes setup` | CLI | `doctor` diagnoses (read-only by default; `--fix` mutates; `--live` performs bounded network probes); `setup` is the interactive wizard. |
| `hermes tools`, `hermes skills`, `hermes plugins`, `hermes mcp`, `hermes hooks`, `hermes memory`, `hermes approvals`, `hermes skin`, `hermes profile` | CLI managers | Mixed read/write; `list`/`show`/`status` are read-only; `enable`/`disable`/`install`/`remove`/`config`/`set` mutate files or services. |
| `hermes dump` | CLI | Setup summary for support/debugging; privacy-sensitive; not a configuration writer. |
| Config HTTP routes | HTTP | `GET /api/config/raw` and `GET /api/config` (session-token required), `GET /api/config/defaults` and `GET /api/config/schema` (public), `PUT /api/config`, `PUT /api/config/raw`, `GET/PUT/DELETE /api/env`, `POST /api/env/reveal` (all token-protected). |
| Plugin/skill/hook config | files/CLI/RPC | Plugins can register CLI subcommands, slash commands and hooks (`hermes_cli/plugins_*`); hooks are shell scripts declared in config and require explicit approval (`--accept-hooks`/`hooks_auto_accept`); treat all hook-related config as executable. |
| Environment | env vars | `HERMES_HOME`, `HERMES_PROFILE`/-p, `API_SERVER_KEY`, `HERMES_DASHBOARD_SESSION_TOKEN` (plain or `file:`), platform credentials and provider keys in `.env`. The assessment did not read any of these values. |

Configuration changes are explicitly out of scope for this assessment. Any future
adapter must not write `config.yaml`, `.env`, or profile files; it should invoke
only read-only queries or fixed, allowlisted CLI actions.

---

## 6. Command classification summary and safety notes

The class columns in the tables above classify every top-level CLI command (Section
2.3) and every built-in slash command (Section 2.5). This section gives the
operational index and the commands that must be excluded from an initial MenuMenu
adapter.

**Read-only surfaces suitable as first indicators:** `hermes --version`,
`hermes --help`, `hermes completion`, `hermes prompt-size --json`,
`hermes status` (human text), control-socket `identify`/`status`, public
`GET /api/health` and `GET /api/status`, `hermes gateway service-status --json`,
`hermes gateway tickets --probe`, `hermes config path`/`env-path`/`get --json`,
`hermes models`/`model` list views, `hermes tools list`, `hermes sessions stats`
(read-only aggregate; still reads local session DB), `hermes insights` (reads
transcripts), `hermes usage --json`, `hermes skills search/list/inspect`,
`hermes plugins list/search`, `hermes mcp list/get`, `hermes security audit`,
`hermes logs` (privacy-sensitive), and the read-only subcommands of mixed groups
(`* list`, `* status`, `* show`, `* stats`, `* check`, `* diagnose`, `* --dry-run`,
`* --preview`, `* --detect-only`).

**State-changing but reasonably scoped controls** (still not in the first
read-only slice): `hermes pause` / `hermes resume` (global emergency stop/lift;
affects cron, kanban dispatch and new gateway turns), `hermes title` equivalent
(slash), `hermes model`/`/model`, `hermes skin`/`/skin`, `hermes cron pause|resume`,
`hermes webhook` subscription CRUD, `hermes gateway start|stop`, `hermes
config set`, `hermes tools enable|disable`, `hermes skills install|update`,
`hermes plugins enable|disable`, `hermes memory off`, `hermes sessions rename|pin`,
`hermes send`.

**Interactive-only surfaces:** `hermes` (bare/chat), `hermes --tui`, `hermes setup`,
`hermes console`, `hermes acp` (server), `hermes dashboard`/`serve`/`webapp` (server
processes), `hermes desktop`/`gui`, `hermes mcp`, the `skills` hub, `hermes cron`
prompters, `hermes doctor --fix` prompts, and most `hermes <group>` commands with no
subcommand. These cannot be safely driven by a Tk callback without a TTY/async
design.

**Potentially destructive or security-sensitive — exclude from the initial
adapter:** `uninstall`, `update`, `import`, `backup` (writes and may restore),
`gateway stop|restart|uninstall|migrate*`, `egress *`, `migrate *`, `worktree
prune|restore|--emergency`, `checkpoints prune|clear`, `config set|unset|migrate|
edit`, `setup`, `login`/`logout`/`auth add|remove|reset|refresh|upgrade`, `secrets *`,
`vault *`, `pairing approve|revoke|clear-pending`, `skills uninstall|reset|trust`,
`plugins remove|uninstall|adopt|trust-update-url`, `curator purge|archive|restore`,
`memory reset`, `sessions delete|prune|archive|bulk-delete|import`, `cron
remove|delete|cancel`, `webhook remove`, `kanban gc|repair|archive`, `profile
delete|purge-identity|migrate-identity`, `hooks remove|revoke`, `doctor --fix`,
`verify` (executes a project recipe), `approvals *`, `debug share|delete`,
`sessions export --upload`, `browser export-signins`, `cloud *`, `computer-use
install`, `connector-transfer`, `tools disable`, `skills publish`.
On the slash side, exclude or gate `/yolo`, `/approvals`, `/rollback`,
`/backup ... restore|import`, `/quit --delete`, `/restart`, `/update`,
`/worktree ... prune`, `/pause`, `/approve`, `/deny`, `/new`/`/reset` and any
agent-turn command (`/retry`, `/bg`, `/btw`, `/review`, `/learn`, `/refine`,
`/queue`, `/steer`, `/goal`, `/loop`, `/moa`, `/prompt`).

**Caveats about "read-only":** any `hermes` CLI process performs normal startup
(config load, log/state touches, possible maintenance); "read-only" here means the
command's *intent* does not mutate user configuration or session content. The only
interfaces verified to be pure metadata reads are the control-socket `identify`/
`status` verbs and the public `GET /api/health` / `GET /api/status` routes. Agent
turns (`chat`, one-shot prompts, slash commands that submit prompts) can execute
arbitrary tools according to the Hermes toolset and approval configuration, so they
are never "read-only" even when the prompt looks harmless.

---

## 7. Existing MenuMenu adapter architecture and reusable components

| Component | Role | Reuse for Hermes |
| --- | --- | --- |
| `menumenu/adapter.py` | `Action`, `StateField`, `Catalog`, `Snapshot`, `Result`, `Adapter` protocol, `Application` registration metadata | Reuse unchanged: stable action IDs, labels, descriptions, categories, optional note/related_actions, catalog-level taxonomy. |
| `menumenu/runtime.py` | Resolves panel bindings against a live catalog+snapshot; disables unknown/unavailable actions; invokes through the adapter | Reuse unchanged; adapter must re-validate availability at invoke time, as the VS Code adapter does. |
| `menumenu/__main__.py` | Composition root; registers the built-in Simulator and the VS Code adapter in `applications` | Add `menumenu_hermes` as a sibling package and append one `Application("Hermes Agent", HermesAdapter(), help_text=...)` entry; no core changes. |
| `menumenu_vscode/adapter.py` | Reference local-IPC adapter: private Unix socket discovery, ownership/perm checks, per-request timeout, bounded response, target-change rejection, 0.5 s snapshot cache | Pattern directly reusable for the Hermes control socket: validate `~/.hermes` ownership/mode, read one JSON line, cap size, timeout, cache. Hermes adds one-fixed-argv subprocess calls. |
| `menumenu_vscode/extension/commands.json` + `menumenu_vscode/taxonomy.py` | Manifest of allowlisted actions plus editable task-oriented default taxonomy | Copy the shape: `menumenu_hermes/commands.json` (fixed action IDs and labels) and `menumenu_hermes/taxonomy.py`; the editable menu catalog then works without touching permissions. |
| `menumenu/model.py`, `menumenu/storage.py` | Immutable panel document, atomic JSON storage | Unchanged; panels bind `adapter_id: "hermes"` and control IDs to declared actions/state fields. |
| `menumenu/ui.py` | Tk workspace, personal panels, designer, 1 s polling loop; status bar shows `Result.message` | Adapter snapshots are polled every 1 s; `snapshot()` must be cheap/cached. `invoke()` is called synchronously on the Tk thread, so long subprocess calls would freeze the UI unless moved to a worker or bounded to a short timeout. |
| `menumenu/catalog_search.py`, `menumenu/taxonomy.py`, `menumenu/skins.py` | Adapter-neutral catalog search, taxonomy editing, skins | No Hermes-specific change needed; Hermes taxonomy is just another adapter default. |
| `tests/test_vscode.py` | Fake local bridge socket fixture, trust checks, protocol tests | Reuse the test approach with a temporary `HERMES_HOME`/fake gateway socket and a fake `hermes` executable; no real Hermes installation required in CI. |

Adapter-contract constraints that matter for Hermes:

- `invoke(action_id)` takes **no arguments**. A MenuMenu action cannot carry a
  prompt, a path, a command line, or user text. Arbitrary Hermes CLI invocations or
  slash-command arguments cannot be represented without extending the protocol or
  creating one fixed action per curated use.
- `Result` is only `(ok: bool, message: str)`; there is no progress, cancellation,
  request ID or async event channel. Long-running commands (doctor, prompt-size,
  agent turns, gateway operations) do not fit the current synchronous contract well.
- `Snapshot` is a connection flag, an enabled-action set and string field values,
  polled on every UI refresh (1 s). Values should be short strings; private
  transcripts/session contents must not be placed in state fields.
- `Panel.adapter_id` binds one adapter per panel; multiple personal panels of the
  same adapter share live state, different adapters can stay open side by side.
- MenuMenu's stated design rule is "No network listeners, arbitrary shell commands,
  or global input emulation." A Hermes adapter that spawns `hermes` must therefore
  be an allowlisted, fixed-argv process adapter (never a generic "run command"
  control), with the allowlist in code/JSON and independent enforcement at invoke
  time, exactly like the VS Code bridge's allowlist.
- `--show me` (reveal-in-native-UI) has no Hermes counterpart: Hermes is a CLI/TUI
  without a stable accessibility/command-reveal API. Defer it.

---

## 8. Recommended integration architecture and initial actions

### 8.1 Recommendation: Phase 1 — `menumenu_hermes` process + control-socket adapter

The simplest integration that fits the existing architecture is a new sibling
package, following the `menumenu_vscode` precedent:

```
menumenu_hermes/
  __init__.py
  adapter.py        # HermesAdapter: catalog(), snapshot(), invoke()
  commands.json     # curated, fixed action manifest (allowlist)
  taxonomy.py       # default task-oriented categories and placements
  README.md         # scope, limitations, manual trial steps
docs/assessments/HERMES-001*.md/json/tsv   # this assessment and appendices
tests/test_hermes.py                         # fake socket + fake binary tests
```

Registration: one new `Application("Hermes Agent", HermesAdapter(), help_text=...)`
entry in `menumenu/__main__.py`, with no changes to the model, runtime, storage,
designer, search or skins. The Simulator remains first and works without Hermes.

**State source (cheap, read-only, stdlib-only):**

1. Discover the Hermes binary: `HERMES_BIN` env override, else `shutil.which("hermes")`;
   verify `hermes --version` succeeds (cache the version). If not found, return a
   disconnected Snapshot; the catalog stays visible and actions are disabled — this
   preserves the MenuMenu rule that unavailable actions remain visible.
2. Discover the gateway control socket at `$HERMES_HOME/gateway.sock` (default
   `~/.hermes/gateway.sock`; optionally honor `gateway.sock.path`). Validate owner uid
   and no group/other permissions, as `menumenu_vscode.adapter.private_path` does.
3. Send one JSON line `{"protocol":1,"id":1,"verb":"identify"}` and one `status`
   request with a short timeout (e.g., 250-500 ms), cap the response (Hermes' own
   server caps at 512 KiB; cap at 64 KiB client-side), and cache for 1 s (the UI's
   poll interval). Never call mutating verbs from `snapshot()`; never request
   `session-ticket` just to paint status.
4. Derive indicator strings from `identify`/`status`: version (`code_version`),
   profile (`profile`), gateway state (`gateway_state` / `state`), active agent
   count (`active_agents`). On timeout/refused socket, report "Stopped" or
   "Unavailable" and disable gateway-dependent actions.
5. Do **not** auto-start a gateway from `snapshot()`; discovery must be
   non-invasive. Use `gateway attach` without `--start` only in an explicit action
   if the user asks for it.

**Action source (allowlisted fixed argv, no shell):**

- Each action maps to one constant argv tuple in `commands.json`/code, e.g.
  `["hermes", "prompt-size", "--json"]`. `invoke()` verifies `action_id` is in the
  allowlist and currently enabled, then runs `subprocess.run(argv, shell=False,
  capture_output=True, text=True, timeout=..., check=False, env=scrubbed)`.
- Do not pass user text, paths, options or six-argument composition into argv. Do
  not use `sh -c`. Do not inherit an environment containing unrelated secrets beyond
  what Hermes needs (`PATH`, `HOME`, `HERMES_HOME`, `XDG_*`, locale); filter if
  practical. Do not log stdout/stderr, because `hermes` output may contain paths,
  session IDs or user content.
- Bound stdout/stderr, strip ANSI, collapse whitespace and truncate the status-bar
  message (e.g., ≤ 120 chars). Prefer a summary over dumping raw output.
- Keep invoke timeouts short (≤ 2-3 s for the Tk thread) and guarantee a result;
  run longer read-only commands in a worker thread with a cached "pending" state
  only if a non-blocking extension is accepted. The current contract does not
  support cancellation/progress, so Phase 1 should avoid long commands.
- Re-check binary existence and target state at invoke time; if Hermes changed
  mid-call, return a clear failure message rather than retrying.

**Why not WS RPC in Phase 1:** the WebSocket transport needs a non-stdlib client
(`websockets`), ticket handling (a credential with a 30 s TTL), capability
negotiation, server→client request handling and async event management. That is a
second-phase project, not required for a useful first integration.

### 8.2 Recommended initial catalog

State fields (indicators, read-only):

| State field ID | Label | Source | Example values |
| --- | --- | --- | --- |
| `hermes_version` | Hermes version | `identify.code_version` (fallback: cached `hermes --version`) | `1.0.4`, `Unavailable` |
| `hermes_profile` | Profile | `identify.profile` | `default`, `Unavailable` |
| `hermes_gateway` | Gateway | `status.gateway_state` (or `identify.state`) | `Running`, `Stopped`, `Draining`, `Unavailable` |
| `hermes_active_agents` | Active agents | `status.active_agents` | `0`, `1`, `Unavailable` |

Initial actions (read-only, fast; catalog available even when disconnected):

| Action ID | Label | Backing call | Class | Enable rule / notes |
| --- | --- | --- | --- | --- |
| `hermes.refreshStatus` | Refresh gateway status | control socket `status` | R | Enabled when socket is reachable; message e.g. "Gateway running (1.0.4)". |
| `hermes.showVersion` | Check Hermes version | `hermes --version` | R | Enabled when binary exists; short message e.g. "Hermes 1.0.4". |
| `hermes.showPromptBudget` | Show prompt budget | `hermes prompt-size --json` | R | Offline; may take >1 s on a cold start — measure first; run only if acceptable within timeout, otherwise move to worker-thread phase. |
| `hermes.runDoctor` | Run setup check (read-only) | `hermes doctor` | R | No `--fix`, no `--live`; long/multi-line — summarize or defer until non-blocking invocation exists. |

Optional second tranche (state-changing, only with an explicit confirmation step or
clearly labelled, never auto-repeated):

| Action ID | Label | Backing call | Class | Enable rule |
| --- | --- | --- | --- | --- |
| `hermes.pause` | Pause Hermes (emergency stop) | `hermes pause` | S | Enabled only when `hermes_gateway` is running/ready and not already paused; pauses cron/kanban dispatch and new gateway turns. |
| `hermes.resume` | Resume Hermes | `hermes resume` | S | Enabled only when paused. |

Explicitly excluded from the initial catalog: `chat`/`-z` (LLM call, tools, cost and
long latency), `update`, `uninstall`, `config set/unset`, `gateway stop/restart`,
`sessions delete/export`, `backup/import`, `doctor --fix`, `verify`, `send`,
`auth`/`secrets`/`vault`, `webhook` mutations, and every slash command. The panel
should never show raw session titles, transcripts, prompts, tokens or secrets.

### 8.3 Phase 2 options (only if the user wants live-session interaction)

1. **Gateway WebSocket RPC via a bridge.** Reuse `hermes gateway attach --json` to
   get `url`/`protocols`/`ticket`, then speak JSON-RPC over `/api/ws`
   (`hermes-gateway-v1` with the one-use ticket subprotocol). A separate helper
   process running under Hermes' own Python environment can use the installed
   `hermes_cli.gateway_client.connect_gateway()` instead of reimplementing ticket
   minting and protocol negotiation in MenuMenu's stdlib-only environment. Tickets
   are short-lived credentials: never store, log, or place them in panel files.
   Before relying on a method, call `runtime.describe`, check `runtime_protocol`/
   `client_code_sha` and handle `-32601`/capability refusals; attach only as a
   viewer unless the user explicitly asks to submit input; if submitting, handle
   approval/clarify server requests.
2. **OpenAI-compatible API server platform.** If the user is willing to enable
   `platforms.api_server` with an `API_SERVER_KEY` and restart the gateway, an
   HTTP/JSON client (stdlib `urllib`) can call `/v1/chat/completions` or `/v1/runs`
   and use `X-Hermes-Session-Id` for continuity. This is more stable and simpler
   than the raw WS contract, but it is a real configuration change and its key is a
   credential that MenuMenu must not persist in panel JSON.
3. **Webhook triggers.** For event-driven "start a Hermes run from a button",
   configure a webhook route with an HMAC secret and POST a signed payload; the
   route renders a prompt template and starts a new run. This needs gateway/platform
   configuration and secret handling; not recommended for a read-only first step.

Any Phase 2 work should first extend/version the MenuMenu adapter protocol per
`docs/ARCHITECTURE.md` (asynchronous results, request IDs, timeouts, explicit local
authentication, no imported-layout execution) rather than smuggling async/arg
behaviour into the current synchronous `Adapter` interface.

### 8.4 Verification plan for an eventual implementation

- Unit tests with a temporary fake Unix socket server implementing the JSON-lines
  `identify`/`status` protocol and a fake `hermes` executable; assert the adapter
  sends only allowlisted verbs/argv, validates ownership/mode of the socket
  directory, rejects untrusted/symlinked sockets, caps response size, times out
  cleanly and returns a disabled snapshot when no Hermes is present.
- No real Hermes process, gateway, credential or network access in CI; skip socket
  tests when bind is restricted, matching `tests/test_vscode.py`.
- Manual trial on Linux: with Hermes running, verify `hermes_version`,
  `hermes_profile`, `hermes_gateway` update when the gateway stops/starts; verify
  actions are disabled while Hermes is absent and there is no shell interpretation
  of any output. Check that a stopped gateway does not get started by polling.
- If pause/resume is added: test that the action is unavailable unless the state
  proves the daemon is running; require a second explicit click/confirmation and
  never retry automatically.

---

## 9. Key limitations and open questions

- **No public external SDK.** The `/api/ws` JSON-RPC contract, the control-socket
  verbs and the method catalogue are internal, regenerated and version-coupled to
  Hermes releases. An integration should pin/verify `code_version`/`code_sha` and
  degrade gracefully after `hermes update`.
- **No argument or async support in MenuMenu's adapter contract.** This shapes the
  recommendation toward fixed, fast, read-only actions first.
- **No generic attach-to-stdin.** External interaction with an existing session is
  only possible through the gateway-hosted session model and its single-use-ticket
  WebSocket (or an enabled API-server/webhook platform). The control socket alone
  cannot do it.
- **Credentials and privacy.** Session tickets, dashboard session tokens,
  `API_SERVER_KEY`, webhook HMAC secrets, `.env` contents and session transcripts
  are sensitive. The proposed Phase 1 adapter reads none of them and displays no
  session content. Any Phase 2 implementation must define explicit credential
  handling and user consent; MenuMenu's current panel files are not a secret store.
- **UI-thread blocking.** `Runtime.invoke` is synchronous in the Tk UI; long CLI
  commands must not be wired directly into an action without a non-blocking design.
- **Optional interfaces are inactive now.** `platforms.api_server`, the webhook
  platform and ACP are not running on this install (`gateway_platforms: {}`, no
  8642/8644 listener, no ACP child). They would require configuration changes and
  a gateway restart, which are out of scope for this assessment.
- **Open decisions for the owner:** Is read-only status/action integration enough
  for the next milestone, or is live-session steering required? Is enabling the
  OpenAI-compatible API server acceptable as a deliberate configuration step? What
  confirmation UX (if any) is desired before exposing `pause`/`resume` as MenuMenu
  actions?

---

## Appendix A — Generated evidence files

- [`docs/assessments/HERMES-001_cli_inventory.json`](HERMES-001_cli_inventory.json)
  — all 528 argparse nodes (77 top-level commands, alias subparsers included), each
  with path, description, subcommands and every non-help option (flags, dest,
  metavar, arity, choices, required). 1,381 non-help option entries.
- [`docs/assessments/HERMES-001_slash_inventory.json`](HERMES-001_slash_inventory.json)
  — all 91 `COMMAND_REGISTRY` entries with aliases, category, arguments hint,
  subcommands, CLI/gateway flags, busy policy, desktop disposition and argument mode.
- [`docs/assessments/HERMES-001_gateway_rpc_methods.json`](HERMES-001_gateway_rpc_methods.json)
  — 291 distinct JSON-RPC method names from `tui_gateway/contracts/*.py`, grouped by
  namespace.
- [`docs/assessments/HERMES-001_http_routes.tsv`](HERMES-001_http_routes.tsv)
  — 365 distinct HTTP/WebSocket method+path declarations from
  `hermes_cli/web_routers/*.py` and `hermes_cli/web_server*.py`, with declaring file.

These files are documentation/inventory artifacts only; they contain no credentials,
session contents, configuration values or private data.

## Appendix B — Selected source references

| Topic | Location in installed Hermes |
| --- | --- |
| Version / update identity | `~/.hermes/hermes-agent/install-stamp.json`; `hermes_cli/version_info.py` |
| Top-level parser construction | `hermes_cli/_parser.py`; `hermes_cli/main.py:2995+` (`_build_cli_parser`) |
| Pre-argparse profile flag | `hermes_cli/_parser.py:1-14`; `hermes_cli/main.py` (`_apply_profile_override`) |
| Slash registry and retired names | `hermes_cli/commands.py:86` (`COMMAND_REGISTRY`), `:384` (`RETIRED_COMMANDS`) |
| Slash discovery / catalog | `tui_gateway/command_discovery.py:400-438, 514-560` |
| CLI completion | `hermes_cli/subcommands/completion.py`; `hermes_cli/commands_completion.py` |
| Control socket protocol | `gateway/control_socket.py:1-15, 26-40, 223-256, 398-446, 479-504` |
| Control verbs registered | `gateway/run_bootstrap.py:439-466`; `gateway/webapp_listener.py:562-563` |
| Session ticket / capabilities | `gateway/runtime_bootstrap.py:9-25, 38-80`; `gateway/control_socket.py:447-478` |
| Gateway WebSocket RPC | `tui_gateway/ws.py:866+`; `tui_gateway/AGENTS.md`; `ui-tui/CANONICAL_GATEWAY.md` |
| JSON-RPC contracts / OpenRPC | `tui_gateway/contracts/*.py`; `scripts/gen_gateway_contracts.py` |
| Gateway client / attach | `hermes_cli/gateway_client.py:44-60, 297-418`; `hermes_cli/gateway_runtime_attach.py`; `hermes_cli/gateway_runtime_cli.py:52-90` |
| Gateway-hosted CLI session | `hermes_cli/gateway_agent.py:1+`; `hermes_cli/gateway_chat.py`; `hermes_cli/main.py:1464` |
| Live session attach / rebind | `tui_gateway/session_lifecycle.py:953-982`; `tui_gateway/methods_session.py:1049-1068` |
| HTTP auth and public paths | `hermes_cli/web_server.py:234-235, 307-370, 474-500`; `hermes_cli/dashboard_auth/public_paths.py` |
| Token origin | `hermes_cli/web_server_session_token.py` |
| OpenAI-compatible API server | `gateway/platforms/api_server.py:1-6, 64-72, 172, 1003, 1516-1559` |
| Webhook ingress | `gateway/platforms/webhook.py:64-67, 248-342, 737+` |
| ACP stdio server | `acp_adapter/entry.py` |
| MenuMenu adapter contract | `menumenu/adapter.py`; `menumenu/runtime.py`; `docs/ARCHITECTURE.md` |
| MenuMenu VS Code reference adapter | `menumenu_vscode/adapter.py`; `menumenu_vscode/extension/commands.json`; `menumenu_vscode/taxonomy.py` |
| MenuMenu composition root | `menumenu/__main__.py`; `menumenu/ui.py:109-113, 949-996` |

End of assessment.
