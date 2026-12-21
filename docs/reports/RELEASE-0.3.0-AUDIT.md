# MenuMenu v0.3.0 pre-release review

Reviewed commit `cf5682dfec39c0e2cbd9e3de5165f0597a5ac9cf` on 2026-12-21. Keep the release on hold until the write-path and session checks below pass. No live Hermes settings, jobs or sessions were changed during the review.

## Reproduced findings

1. **Block release — preserve disabled skills.** In `menumenu_hermes/resources.py`, `_read_disabled_skills_text` returns success and an empty set for the first valid YAML form below. It returns both names for the second. It also picks up a nested `disabled` key ahead of the actual direct child of `skills`. The two examples represent identical data, as checked with an independent YAML reader.

   ```yaml
   skills:
     disabled:
     - alpha
     - beta
   ```

   ```yaml
   skills:
     disabled:
       - alpha
       - beta
   ```

   `_apply_skill_toggle` replaces the entire list but checks only the selected entry afterward. With the first form, disabling gamma could remove alpha and beta. Preserve all unrelated entries. Prefer an authoritative typed read scoped to the target profile, or refuse ambiguous input. Check for changes immediately before writing, verify the entire resulting set and report conflicts. Test both YAML forms, nested keys, malformed and ambiguous inputs, concurrent edits and an incomplete CLI write. Use disposable fixtures only.

2. **Block release — named session identity.** With an existing malformed state.db, `_session_title_exists` returned False. Read failures and absent titles have the same outcome. The named launch path uses `-c ... --create-if-missing`, so absence must be established before launching. Return distinct found, absent and unknown results. Refuse named launch on unknown and keep unnamed launch available. Test unreadable, locked and incompatible stores, a genuinely new profile, duplicate names and concurrent requests. Verify actual CLI title matching in an isolated profile before claiming uniqueness.

3. **Project persistence.** Saving 101 valid definitions with `save_saved_forms` succeeded but reloading returned 100. At capacity refuse an additional definition explicitly and preserve existing entries. Allow edits at capacity. A simulated OSError in `FormDialog.delete_definition` left the in-memory list missing the first entry while the selector still pointed at its old index. Both save and delete mutate the list before persistence succeeds. Stage changes and publish them only after a successful write. Test retry and cancellation after failed create, edit and delete. Never remove project directories.

4. **Profile scope.** With a live named profile work and sticky active_profile=work under the root home, profile discovery returned work and the resource target returned default. These scopes can legitimately differ. Show both explicitly when they differ and verify the same target across confirmation, execution and read-back. Test default, named and sticky profiles. Check model and scheduled-job commands that currently rely on implicit CLI profile selection. No wrong-profile write was attempted.

## Desktop and architecture follow-up

- Resume currently passes the home directory to the terminal. Verify the effective working directory after resume in a disposable project. Show or request the intended directory if Hermes does not restore it.
- Gateway discovery and VS Code socket probes can still run on the Tk thread. Measure responsiveness with slow or unavailable endpoints, including two VS Code windows. Verify stale targets are refused. Keep application-specific handling out of the core. Defer a broad split of the 5,908-line Hermes adapter until after correctness work.
- MCP listing intentionally avoids live probing. Keep live state distinct from configuration and avoid exposing command lines, environment data and URLs in notices.
- The CLI version, README milestone, changelog and bridge package still identify 0.2.0. Update release metadata at the release-candidate stage and explicitly decide the bridge version. No release tag yet.

## Evidence and limits

- [GitHub Linux run 50886975282](https://github.com/lbarjak/MenuMenu/actions/runs/50886975282) passed 235 tests including 16 VS Code tests, with virtual display and IPC required. VSIX build and verification passed. Compared with v0.2.0, only documentation changed under menumenu_vscode. Shared UI behavior still requires desktop testing.
- Independently ran the simulator in a fresh Python 3.12 virtual environment without pip and syntax-checked the bridge JavaScript with Node. The v0.2.0 storage writer produced a light-skin preference and demo panel that the candidate could load after adding a saved project. This is a limited compatibility check.
- The separate review sandbox prohibited local socket creation and lacked a usable display. Its full run recorded 101 passes, 78 skips and 56 errors (55 socket permission errors and one display error). Use the Linux CI run for GUI and IPC coverage.
- Pending real XFCE launch and resume, editor and VSIX smoke tests, clean Linux install and upgrade with existing user data, and final owner review. Use the [release checklist](../RELEASE_0.3.0.md).
