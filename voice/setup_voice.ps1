<#
 Sets up JazAI voice (speaking and hearing) on this computer.
 Creates a separate Python 3.13 (or 3.12) environment because the speech library does not
 support Python 3.14 yet, then downloads the speech models (about 400 MB, checked against
 pinned checksums). Nothing outside %LOCALAPPDATA%\JazAI\voice is changed.
 Use -InstallPython to let it install Python 3.13 with winget if none is found.
#>
param([switch]$InstallPython)
$ErrorActionPreference = "Stop"

$root = Join-Path $env:LOCALAPPDATA "JazAI\voice"
$venv = Join-Path $root "venv"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Find-Python {
    foreach ($v in "3.13", "3.12") {
        try {
            $exe = & py "-$v" -c "import sys;print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
        } catch { }
    }
    return $null
}

$python = Find-Python
if (-not $python -and $InstallPython) {
    Write-Host "Installing Python 3.13 with winget..."
    winget install --id Python.Python.3.13 -e --accept-package-agreements --accept-source-agreements
    $python = Find-Python
}
if (-not $python) {
    Write-Host "Python 3.13 or 3.12 was not found. Run this again with -InstallPython, or install Python 3.13 yourself."
    exit 1
}
Write-Host "Using $python"

New-Item -ItemType Directory -Force -Path $root | Out-Null
# An environment that was interrupted halfway has no pip yet; making it again repairs it.
if (-not ((Test-Path (Join-Path $venv "Scripts\python.exe")) -and (Test-Path (Join-Path $venv "Lib\site-packages\pip")))) {
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { Write-Host "Making the voice environment failed."; exit 1 }
}
$venvPython = Join-Path $venv "Scripts\python.exe"

& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -r (Join-Path $here "requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "Installing the speech packages failed."; exit 1 }

& $venvPython (Join-Path $here "jazai_voice_helper.py") --setup
if ($LASTEXITCODE -ne 0) { Write-Host "Downloading the speech models failed."; exit 1 }

Write-Host ""
Write-Host "Voice is ready. Open JazAI and use the Hold to talk button."
