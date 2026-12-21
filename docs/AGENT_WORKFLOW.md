# Agent workflow

## Operating model

- `C:\Users\ahmad\Desktop\quotaweave` is the single permanent project directory.
- Codex is the primary implementation agent and normally works directly in the main repository.
- OpenCode is an optional secondary reviewer or developer. By default, it reviews Codex's changes without editing the same files concurrently.
- Both agents normally use the single main repository sequentially. Do not keep a permanent OpenCode worktree.
- Use a temporary branch and worktree only when genuine parallel implementation is needed.
- ChatGPT coordinates architecture, task boundaries, and review decisions.

## Explicit task ownership

Before work starts, state the task owner, files or component scope, expected result, and verification. One agent owns implementation of a given scope at a time. The other agent may inspect and review it, then reports findings without editing those files until ownership is handed over.

For occasional parallel implementation, create a temporary branch/worktree from the current clean main baseline and assign non-overlapping scopes. Record the owner and scope for each worktree. If scopes overlap, work sequentially or agree on a shared interface first. Never have both agents edit the same checkout concurrently.

## Codex procedure

1. Read `AGENTS.md` and relevant architecture/decision docs.
2. Inspect `git status --short`; preserve and report existing user changes.
3. Inspect implementation and tests before editing. Describe compatibility impact for public contracts or storage/schema changes.
4. Keep changes within the assigned scope. Create one descriptive commit after an owner-approved milestone is fully verified; never rewrite history.
5. Run `scripts/health-check.ps1` or the equivalent project pytest and Ruff commands, then report exact results.

## OpenCode procedure

1. Start from `C:\Users\ahmad\Desktop\quotaweave` for normal review work.
2. Read `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, and task-specific docs.
3. For review-only tasks, do not edit files. Report findings with file/line references and suggested changes.
4. For implementation, receive explicit task ownership and scope first. Use the main repository sequentially unless a temporary worktree was agreed for parallel work.
5. Run pytest and Ruff for implementation changes and report the branch, files, checks, and limitations. Do not commit unless requested.

## Temporary worktree and merge procedure

1. Confirm the main repository is clean and based on the intended commit. Preserve user changes; do not stash, reset, or clean them as a shortcut.
2. Agree on a task branch name, temporary directory, owner, file scope, and interface boundaries. Create one worktree for that branch from `main`.
3. The assigned developer implements and verifies only the agreed scope. The reviewer inspects the diff and reports issues without changing it.
4. Before integration, inspect the full branch diff and status, run tests and Ruff, and resolve review findings with the branch owner.
5. Integrate the branch into `main` using the agreed merge or fast-forward procedure. Do not rewrite history unless explicitly requested. Re-run health checks on the resulting main tree.
6. Remove the temporary worktree only after its status is clean and integration is verified. Preserve the branch unless its owner explicitly requests branch deletion.

The `scripts/new-opencode-worktree.ps1` helper may create a temporary OpenCode branch/worktree. It refuses a dirty source tree, an existing target path, or an existing branch. Review its chosen path and branch before running it. No permanent secondary worktree is maintained.

## Interrupted-task recovery

1. Do not assume an interrupted tool call completed. Inspect `git status --short`, current branch, and `git worktree list`.
2. Read `docs/PROJECT_STATE.md` and the latest `docs/BUILD_LOG.md` entry.
3. Inspect partial files and diffs; preserve them until their origin and intent are clear.
4. Rerun the project health check before resuming implementation.
5. If ownership, branch, or worktree state is ambiguous, stop editing and report the observed state. Do not reset, clean, delete, cherry-pick, or overwrite as a recovery shortcut.
