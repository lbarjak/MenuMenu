# RELEASE-0.3.0-A — pre-release audit corrections

Follow-up to [RELEASE-0.3.0-AUDIT.md](RELEASE-0.3.0-AUDIT.md), reviewed commit
`cf5682dfec39c0e2cbd9e3de5165f0597a5ac9cf` (audit note `a775a7c`).

## Corrected findings

1. **Disabled skills preserved.** `_read_disabled_skills_text` now parses top-level
   `skills.disabled` conservatively: both YAML block-sequence indentation forms,
   simple flow lists and comments are accepted; nested sibling `disabled` keys are
   ignored; duplicate direct keys, duplicate top-level `skills` keys, tabs, flow
   mappings and malformed/ambiguous structure become unavailable (`Unknown`).
   `_apply_skill_toggle` re-reads the owning profile's list immediately before
   writing, refuses a concurrent edit as a conflict, writes through fixed
   `hermes -p <profile> config set skills.disabled`, reads the whole resulting set
   back and reports incomplete writes or unrelated-entry loss instead of success.
   Tests cover both YAML forms, nested/ambiguous/malformed inputs, concurrent edits
   and incomplete CLI writes using disposable fixtures.
2. **Named session identity.** `_session_title_exists` was replaced by
   `_session_title_status` returning `found`, `absent` or `unknown`. Matching
   mirrors Hermes v1.0.4 `resolve_session_by_title`: exact session id, exact title
   or `<name> #N` continuation (escaped LIKE); session names are normalized like
   Hermes stored titles. A genuinely new profile without `state.db` is `absent`;
   unreadable, locked, malformed or incompatible stores are `unknown`. Named launch
   is refused on `found`/`unknown` without invoking the terminal, unnamed launch
   remains available, and pending/live duplicate named launches are refused.
   Tests cover unreadable/locked/incompatible/missing stores, fresh profiles,
   duplicate names and concurrent requests.
3. **Saved project persistence.** `save_saved_forms` refuses the 101st valid
   definition explicitly without modifying existing stored entries, while edits at
   capacity persist. `FormDialog.save_definition` and `delete_definition` stage a
   copy and publish list/selector changes only after the persistence callback
   succeeds; failed writes leave the previous definitions and selector index
   intact. Tests cover capacity, retries and cancellation after failed create,
   edit and delete, and verify directories are never removed.
4. **Profile scope.** Resource scopes, overviews, choice details and notices show
   both the owning target profile and Hermes' sticky current profile when they
   differ. Resource toggles capture the target once and use it for revalidation,
   explicit `-p <profile>` CLI commands and read-back. Model configuration probes,
   model writes/rollback and scheduled-job actions now pass the owning profile
   explicitly instead of relying on implicit sticky CLI profile selection. Tests
   cover default, named and sticky profiles and verify no command targets the
   sticky profile for owning-root operations.

## Additional corrections

- Resume prefers a usable recorded session working directory for both the
  terminal and Hermes' own restore behavior; when unavailable it opens the home
  directory and reports that in the notice. Tests verify the effective terminal
  cwd and fallback notice.
- Fixture cleanup regression: the secondary adapter's background version worker
  could recreate `cli.jsonl` during temporary-directory cleanup (`Errno 39`).
  `HermesAdapter.wait_for_background_workers` joins every tracked background
  worker/launch thread (including model probe threads) until none remain alive;
  tests register it as cleanup before temporary-directory cleanup. No cleanup
  errors are masked and no sleep delays are used. The affected regression test
  was repeated five times successfully.
- MCP listing remains non-probing with separate configured/live state and
  privacy-safe output (existing regression tests continue to assert no URLs,
  arguments, environment values or command lines in values, choices or notices).

## Verification

- Full regression suite: 244 tests OK (`MENUMENU_REQUIRE_DISPLAY=1
  MENUMENU_REQUIRE_IPC=1`, Linux CI environment).
- Review evidence still pending: real XFCE launch/resume, clean install/upgrade,
  editor/VSIX smoke and final owner acceptance on the release checklist.
- Deferred as noted in the audit: release metadata version bump (0.3.0) at the
  release-candidate stage and a broad split of the Hermes adapter after
  correctness work; bounded gateway/VS Code probes remain documented limitations.
