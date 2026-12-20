# Agent workflow

## Roles

- **Codex** is the primary autonomous implementation agent and owns this primary working tree.
- **OpenCode + LiteLLM** is the secondary engineering/review agent. It must use the OpenCode worktree and branch. Provider configuration and credentials are managed outside this repository; never put keys in prompts, scripts, logs, or files.
- **ChatGPT** coordinates architecture, task boundaries, and review decisions.

## Codex procedure

1. Read `AGENTS.md` and the relevant architecture/decision docs.
2. Inspect `git status --short`; report and preserve existing changes.
3. Inspect implementation and tests before editing; describe design impact for public contracts or storage/schema changes.
4. Keep edits inside the authorized task. Do not create commits or rewrite history unless separately requested.
5. Run the health check and report exact results and any failure.

## OpenCode procedure

1. Start only in `C:\Users\ahmad\Desktop\quotaweave-opencode` on branch `opencode/<task>` after the owner has created a clean base.
2. Read `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, and the task-specific docs.
3. Inspect branch/worktree status before editing. Do not access Codex's primary worktree for modifications.
4. Make a focused change, add relevant tests, and run pytest and Ruff with the worktree's project environment.
5. Report branch, changed files, checks, and limitations. Do not commit unless explicitly asked.

## Worktree isolation

Use one branch per agent/task and one worktree per branch. Codex stays in the primary checkout; OpenCode works in a sibling checkout. Never check out the same branch in two worktrees. The setup script refuses dirty source state, an existing target directory, or an existing branch. This prevents silently excluding the current uncommitted Phase 2A/2B work. Once the owner has made a clean shared base available, initialize with:

```powershell
Set-Location C:\Users\ahmad\Desktop\quotaweave
.\scripts\new-opencode-worktree.ps1
Set-Location C:\Users\ahmad\Desktop\quotaweave-opencode
opencode
```

Review changes from the OpenCode branch before integration. Run the health check in the primary tree after integration.

## Interrupted-task recovery

1. Do not assume an interrupted tool call completed. Inspect `git status --short`, the current branch, and worktree list.
2. Read `docs/PROJECT_STATE.md` and the latest `docs/BUILD_LOG.md` entry.
3. Inspect partial files and diffs; preserve them until their origin and intent are clear.
4. Rerun the project health check before resuming implementation.
5. If worktree or branch state is ambiguous, stop editing and report the observed state. Do not reset, clean, delete, cherry-pick, or overwrite as a recovery shortcut.
