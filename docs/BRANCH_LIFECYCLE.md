# Branch lifecycle policy

MenuMenu keeps its branch inventory small and auditable so completed work is removed only
after it is proven safe and unmerged work is never lost.

## Working rules

- Keep **one active branch per development task**. Name task branches for their owner and
  purpose, and base new work on the current `develop` unless the task says otherwise.
- Permanently preserve these branches:
  - `main`
  - `develop`
  - `inbox/t590`
- Do not delete, rewrite, or force-push the permanently preserved branches.

## Merged task branches

- Before removing a task branch, fetch all remotes and tags and verify its tip is an ancestor
  of `develop` or `main`.
- Check for uncommitted changes, extra worktrees, local-only commits, and open pull requests
  before cleanup.
- After integration is verified, delete the redundant merged branch both locally and
  remotely. Do not let merged task branches accumulate.

## Unmerged work and archival tags

- When a branch contains work not merged into `develop` or `main`, preserve its exact tip
  before deletion with an annotated tag named `archive/<original-branch-name>`.
- Push the explicit tag ref and independently verify that the remote tag's peeled commit
  (`refs/tags/archive/<branch>^{}`) equals the original branch tip before deleting the branch.
- Archive tags are permanent historical references and are never deleted or moved.
- Preserve all existing release tags (for example `v0.2.0`).

## Safe deletion and cleanup

- Protect against concurrent remote branch changes: re-read the remote tip immediately before
  deletion and delete with an expected-tip lease
  (`git push --force-with-lease=refs/heads/<branch>:<sha> origin :refs/heads/<branch>`).
- If the remote tip changed, stop, leave the branch intact, and report the difference instead
  of force-deleting or rewriting history.
- After removing branches, run `git fetch --prune --tags` to clean up obsolete local
  remote-tracking references, then verify the final local and remote inventories.
- Never rewrite shared history or merge an unreviewed/unapproved task branch as part of a
  cleanup operation. Cleanup may remove obsolete refs and add archival tags; application code
  changes belong in their own reviewed task branch.
