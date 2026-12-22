Write-Host ("[{0}] SCRIPT STARTED - QuotaWeave release remediation verification" -f (Get-Date -Format o))

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $repoRoot

$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$failures = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]
$runId = [Guid]::NewGuid().ToString("N")
$gatewayBaseTemp = Join-Path $repoRoot (".venv\pytest-gateway-{0}" -f $runId)
$fullBaseTemp = Join-Path $repoRoot (".venv\pytest-full-{0}" -f $runId)
$script:lastVerificationPassed = $false

function Write-ProgressLine {
    param([string]$Message)
    Write-Host ("[{0}] {1}" -f (Get-Date -Format o), $Message)
}

function Invoke-Verification {
    param(
        [string]$Name,
        [scriptblock]$Action
    )

    Write-ProgressLine ("START: {0}" -f $Name)
    $script:lastVerificationPassed = $false
    try {
        $global:LASTEXITCODE = 0
        & $Action
        if ($LASTEXITCODE -ne 0) {
            throw ("Process exited with code {0}" -f $LASTEXITCODE)
        }
        $script:lastVerificationPassed = $true
        Write-ProgressLine ("PASS: {0}" -f $Name)
    }
    catch {
        $message = $_.Exception.Message
        $script:failures.Add(("{0} - {1}" -f $Name, $message))
        Write-ProgressLine ("FAIL: {0} - {1}" -f $Name, $message)
    }
}

Write-ProgressLine ("Repository: {0}" -f $repoRoot)
Write-ProgressLine ("PowerShell: {0}; OS: {1}" -f $PSVersionTable.PSVersion, [Environment]::OSVersion.VersionString)
Write-ProgressLine ("Expected project interpreter: {0}" -f $python)

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $failures.Add("Environment - expected .venv Python was not found")
    Write-ProgressLine "FAIL: expected .venv Python was not found"
}
else {
    Invoke-Verification "Python and optional gateway environment" {
        & $python -c 'import sys; from importlib.metadata import version; import httpx, pytest, pytest_asyncio; v=version("httpx"); p=tuple(int(x) for x in v.split(".")[:2]); assert p[0] == 0 and p[1] >= 27; print("Python:", sys.version.split()[0]); print("Interpreter:", sys.executable); print("httpx:", v); print("pytest:", version("pytest")); print("pytest-asyncio:", version("pytest-asyncio"))'
    }

    if ($script:lastVerificationPassed) {
        Invoke-Verification "Gateway async regression tests" {
            & $python -m pytest -q --basetemp $gatewayBaseTemp tests/test_gateway.py
        }

        Invoke-Verification "Complete test suite" {
            & $python -m pytest -q --basetemp $fullBaseTemp
        }
    }
    else {
        Write-ProgressLine "SKIP: tests were not started because the environment check failed"
    }

    Invoke-Verification "Ruff" {
        & $python -m ruff check .
    }

    Invoke-Verification "pip dependency consistency" {
        & $python -m pip check
    }

    Invoke-Verification "Git whitespace check" {
        git diff --check
    }
}

$pytestTemp = Join-Path $repoRoot ".pytest-remediation-release"
if (Test-Path -LiteralPath $pytestTemp) {
    Write-ProgressLine "Checking whether existing pytest temp data is safe to remove"
    $canProveUnused = $false
    try {
        $processMatches = @(
            Get-CimInstance Win32_Process -ErrorAction Stop |
                Where-Object { $_.CommandLine -and $_.CommandLine.Contains($pytestTemp) }
        )
        $tempOwner = (Get-Acl -LiteralPath $pytestTemp -ErrorAction Stop).Owner
        $currentOwner = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
        $ownershipConfirmed = $tempOwner -ieq $currentOwner
        $openFilesCommand = Get-Command openfiles.exe -ErrorAction Stop
        $openFilesOutput = @(& $openFilesCommand.Source /query /fo csv /nh 2>&1)
        $openFilesText = $openFilesOutput -join [Environment]::NewLine
        $trackingUnavailable = $openFilesText -match "maintain objects list.*needs|Access is denied"
        $referencedByOpenHandle = $openFilesText.IndexOf(
            $pytestTemp, [System.StringComparison]::OrdinalIgnoreCase
        ) -ge 0
        $canProveUnused = ($processMatches.Count -eq 0) -and
            $ownershipConfirmed -and (-not $trackingUnavailable) -and
            (-not $referencedByOpenHandle)

        if ($processMatches.Count -gt 0) {
            $warnings.Add("Existing pytest temp directory is referenced by a running process; left untouched")
        }
        elseif ($trackingUnavailable) {
            $warnings.Add("Windows open-file tracking cannot prove the pytest temp directory is unused; left untouched")
        }
        elseif ($referencedByOpenHandle) {
            $warnings.Add("An open handle references the pytest temp directory; left untouched")
        }
        elseif (-not $ownershipConfirmed) {
            $warnings.Add("Current process ownership of the pytest temp directory is not confirmed; left untouched")
        }
    }
    catch {
        $warnings.Add("Could not inspect pytest temp usage; left untouched")
    }

    if ($canProveUnused) {
        try {
            $resolvedTemp = (Resolve-Path -LiteralPath $pytestTemp -ErrorAction Stop).Path
            $requiredPrefix = $repoRoot.TrimEnd('\') + '\'
            if (-not $resolvedTemp.StartsWith($requiredPrefix, [System.StringComparison]::OrdinalIgnoreCase) -or
                (Split-Path -Leaf $resolvedTemp) -ne ".pytest-remediation-release") {
                throw "resolved pytest temp path did not match the expected workspace target"
            }
            Remove-Item -LiteralPath $resolvedTemp -Recurse -Force -ErrorAction Stop
            Write-ProgressLine "PASS: removed verified unused generated pytest temp directory"
        }
        catch {
            $warnings.Add("Could not remove the verified unused pytest temp directory")
        }
    }
}
else {
    Write-ProgressLine "PASS: no old pytest temp directory exists"
}

foreach ($warning in $warnings) {
    Write-ProgressLine ("WARN: {0}" -f $warning)
}

if ($failures.Count -gt 0) {
    Write-ProgressLine ("RESULT: FAIL ({0} check(s))" -f $failures.Count)
    foreach ($failure in $failures) {
        Write-Host (" - {0}" -f $failure)
    }
    exit 1
}

Write-ProgressLine "RESULT: PASS - gateway, full suite, Ruff, pip check, and diff check verified"
exit 0
