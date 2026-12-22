# Changelog

## 0.3.0 — release candidate (unpublished)

Release candidate; not a production release and not yet published. See the
[draft release notes](docs/RELEASE_NOTES_0.3.0.md) for user-facing details and the
[release verification reports](docs/reports/) for audit evidence.

- Independent multi-application control panel: Visual Studio Code and Hermes Agent are equal,
  optional integrations; MenuMenu and its Simulator work with neither application installed.
- Hermes Agent integration with live gateway/activity, usage/context, sessions, profiles,
  scheduled jobs, Skills/Tools/MCP catalogs, explicit confirmed configuration/job/resource
  actions, and new/resume session forms with saved project definitions.
- Responsive background status probes and bounded background command execution; cached status
  values with version gating and clean shutdown/no retry on uncertain outcomes.
- VS Code command target identity is captured in snapshots; stale, ambiguous
  or replaced bridge windows are rejected and never redirected, with recovery after restart.
- Domain-scoped Hermes favorite choices and safe non-guessing legacy migration; unavailable,
  loading, malformed or truncated inventories defer migration instead of appearing empty.
  Legacy favorites, existing panels, layouts, saved forms, visual preferences and customized
  catalogs are preserved on upgrade.
- Serialized atomic preference writes, malformed/oversized preference protection, stricter
  profile model parsing, secret-shaped error/job redaction, and minimized display of private
  session/profile/configuration data.
- Aligned desktop and VS Code bridge release-candidate version 0.3.0; existing published 0.2.0
  bridge remains protocol-compatible. Fresh Midnight/Daylight screenshots and expanded
  installation, upgrade and troubleshooting documentation.
- Automated Linux graphical and local IPC regression coverage expanded from the 0.2.0 baseline
  to 309 tests in the release candidate.

The panel document schema version 1 and VS Code bridge protocol version 1 are unchanged. The
release remains a release candidate; tagging, publication and production support are not part
of this changelog entry.

## 0.2.0 — 2026-12-19

Tested desktop prototype milestone; not a production release.

- Native workspace with independent, closable tabs and support for multiple personal panels.
- Editable, multi-level, task-oriented command catalog. A canonical action can appear in more than one category without expanding adapter permissions.
- Live command search by label, category path and canonical action ID.
- Experimental VS Code local bridge with 17 built-in commands, a bridge-start action and 13 curated SSH-related commands.
- Centralized Midnight and Daylight visual skins with live switching and persisted selection.
- Responsive README with stacked actual application screenshots.
- Automated Linux graphical and local IPC test coverage; milestone baseline contains 116 tests.

The panel document schema and bridge protocol version are unchanged. Automatic extension discovery, user-editable skins and additional external application integrations remain out of scope.

## 0.1.0

Initial independent desktop proof of concept with the simulator, panel runtime and visual layout editor.
