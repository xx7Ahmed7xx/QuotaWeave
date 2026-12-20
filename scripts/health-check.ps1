Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Project virtual environment Python not found: $Python"
}

Push-Location $RepoRoot
try {
    Write-Host 'Python version:'
    & $Python --version
    if ($LASTEXITCODE -ne 0) { throw "Python version check failed ($LASTEXITCODE)" }

    Write-Host 'Running pytest:'
    & $Python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "pytest failed ($LASTEXITCODE)" }

    Write-Host 'Running Ruff:'
    & $Python -m ruff check .
    if ($LASTEXITCODE -ne 0) { throw "Ruff failed ($LASTEXITCODE)" }

    Write-Host 'Git status:'
    & git status --short
    if ($LASTEXITCODE -ne 0) { throw "git status failed ($LASTEXITCODE)" }
}
finally {
    Pop-Location
}
