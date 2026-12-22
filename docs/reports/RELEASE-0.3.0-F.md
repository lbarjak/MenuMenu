# RELEASE-0.3.0-F — Final publication

Owner approval for MenuMenu 0.3.0 was explicitly granted and recorded before final publication. This phase finalized public documentation, tagged and published the release, verified the public downloads and cleaned up safely merged development branches. The release remains an experimental desktop prototype, not production-ready software.

## 1. Integration and pre-publication checks

- Fetched all remote branches and tags from `origin`.
- `main` and `develop` were verified to have identical content before finalization: both resolved to tree `b2f7b2bc75ad8249ad79840687b96f18ddd6131f` (PRs #11 and #12 integrated; `main` merge commit `8655921b4917a0161e2d255e18e6a356b064dca7`, `develop` head `0ed84eccbcf2a97a712ba7efecbdd03976ec4b92`). Final `main` CI before publication passed (run `51035147002`, conclusion `success`).
- Finalized documentation changes were prepared on a temporary release branch based on the integrated `main`, passed through a reviewed pull request, and merged to `main` with GitHub Actions checks green. The final annotated tag `v0.3.0` targets the verified final `main` commit; the same final content is synchronized on `develop` without force-pushing either permanent branch.

## 2. Finalized public documentation

- Removed release-candidate and draft/unpublished wording from current public user documentation while preserving historical phase reports and historical 0.2.0 references.
- Updated `README.md`:
  - Preserved the compact logo, slogan, opening statement, **Complexity is optional** design principle and the **Quick access** section with all start/install steps.
  - Replaced the temporary GitHub Actions artifact link with the permanent GitHub Release download links:
    - `https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix`
    - `https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix.sha256`
  - Updated the build-from-source anchor to `docs/INSTALL.md#build-the-vsix-from-source` and changed release-candidate wording to published-release wording without claiming production readiness.
- Updated `CHANGELOG.md` to a dated `0.3.0 — 2026-12-22` published-release entry and linked the final release notes.
- Finalized `docs/RELEASE_NOTES_0.3.0.md` as published release notes with GitHub Release download links and experimental-prototype status.
- Finalized `docs/INSTALL.md` (release title/status, verified automated installation, GitHub Release VSIX download instructions, bridge compatibility wording and final verification scope).
- Updated `docs/ARCHITECTURE.md`, `menumenu_vscode/README.md` and `menumenu_hermes/README.md` to remove release-candidate wording and point to the permanent release.
- Updated `docs/RELEASE_0.3.0.md` checklist with final verification/publication and branch-lifecycle disposition.
- Validated all local documentation links and image paths; no broken local targets.

## 3. Final version and artifact

- Desktop version: `menumenu/__init__.py` `__version__ = "0.3.0"`.
- VS Code bridge version: `menumenu_vscode/extension/package.json` `"version": "0.3.0"`.
- Final artifact built from the finalized release tree with `scripts/package_vscode_bridge.sh`:
  - File: `dist/menumenu-bridge-0.3.0.vsix`
  - SHA-256: `931ba4e300d68e6efeb1b575b15df4af4956ac83e4d6b7295bf447e0cde659a1`
  - SHA-256 file verified with `sha256sum -c`; embedded manifest version verified as `0.3.0`; archive/source/runtime verification passed.
- Local full regression suite: `MENUMENU_REQUIRE_DISPLAY=1 MENUMENU_REQUIRE_IPC=1 DISPLAY=:0 python3 -m unittest discover -s tests -v` — **309 tests OK**.

## 4. Tag, GitHub Release and public verification

- Annotated tag `v0.3.0` created on the verified final `main` commit and pushed to `origin`; remote peeled tag commit verified against the final `main` SHA.
- GitHub Release `v0.3.0` published with the finalized release notes, `menumenu-bridge-0.3.0.vsix` and `menumenu-bridge-0.3.0.vsix.sha256` attached.
- Public release page: `https://github.com/lbarjak/MenuMenu/releases/tag/v0.3.0`
- Public download URLs:
  - `https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix`
  - `https://github.com/lbarjak/MenuMenu/releases/download/v0.3.0/menumenu-bridge-0.3.0.vsix.sha256`
- Public download links and the downloaded VSIX checksum were verified after publication against the built artifact and the published SHA-256 checksum; the final verification results are recorded in the publication handoff.

## 5. Branch cleanup and preservation

- Followed [the branch lifecycle](../BRANCH_LIFECYCLE.md): verified merged tips were ancestors of `main`/`develop`, checked for open pull requests, worktrees and uncommitted changes, re-read remote tips immediately before deletion and removed redundant merged branches with expected-tip leases.
- Removed safely merged development branches: `docs/optional-complexity`, `task/hermes-008a-session-actions`, `task/hermes-009-skills-tools-mcp` and the temporary final-documentation release branch after its PR merged.
- Preserved permanently required branches `main`, `develop` and `inbox/t590`, all release tags (`v0.2.0`, `v0.3.0`) and all existing `archive/*` tags. No permanent branch was force-pushed or rewritten.
- Final `git fetch --prune --tags` and local/remote inventory checks were performed; the local checkout was synchronized to `main` at the final release commit and MenuMenu was relaunched for owner review.

## 6. Limitations

- 0.3.0 is an experimental desktop prototype release, not production-ready.
- The verified installation environment was an isolated clean virtual environment on an existing X11 Linux host, not a bare clean OS image; Wayland-specific behavior, other distributions and non-x86 platforms remain untested.
- The VS Code bridge remains a curated local extension package attached to the GitHub Release; it is not published to the VS Code Marketplace or automatically discovering extension commands.
