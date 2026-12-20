param(
    [string]$WorktreePath = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'quotaweave-opencode'),
    [string]$Branch = 'opencode/phase3'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Target = [System.IO.Path]::GetFullPath($WorktreePath)
$ExpectedParent = (Split-Path -Parent $RepoRoot)
if ((Split-Path -Parent $Target) -ne $ExpectedParent) {
    throw "Worktree must be a sibling of the repository under $ExpectedParent"
}

if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot '.git'))) {
    throw "Repository metadata was not found under $RepoRoot"
}
if (Test-Path -LiteralPath $Target) {
    throw "Worktree target already exists; refusing to overwrite: $Target"
}

Push-Location $RepoRoot
try {
    $Root = (& git rev-parse --show-toplevel).Trim()
    if ($LASTEXITCODE -ne 0 -or $Root -ne $RepoRoot) {
        throw "Script root is not the Git repository root: $RepoRoot"
    }

    $Changes = @(& git status --porcelain)
    if ($LASTEXITCODE -ne 0) { throw 'Unable to inspect Git status' }
    if ($Changes.Count -gt 0) {
        throw 'Source worktree is dirty. Preserve and integrate its changes into a clean base before creating the OpenCode worktree.'
    }

    $ShowRefOutput = @(& git show-ref --verify --quiet "refs/heads/$Branch" 2>&1)
    $ShowRefExitCode = $LASTEXITCODE
    if ($ShowRefExitCode -eq 0) {
        throw "Branch already exists; refusing to reuse it: $Branch"
    }
    if ($ShowRefExitCode -ne 1) {
        $GitDetail = $ShowRefOutput -join [Environment]::NewLine
        throw "git show-ref failed with exit code $ShowRefExitCode. $GitDetail"
    }

    & git worktree add -b $Branch $Target main
    if ($LASTEXITCODE -ne 0) { throw "git worktree add failed ($LASTEXITCODE)" }

    Write-Host "OpenCode worktree created: $Target"
    Write-Host "Branch: $Branch"
    Write-Host 'Run OpenCode from that directory after reviewing its status.'
}
finally {
    Pop-Location
}
