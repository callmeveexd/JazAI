# JazAI Setup launcher. Installs Python first if needed, then runs jazai_setup.py.
# Examples:
#   .\JazAI-Setup.ps1                         (menu)
#   .\JazAI-Setup.ps1 install -DryRun         (show what would happen, change nothing)
#   .\JazAI-Setup.ps1 install -OfflineDir "C:\Users\Vee\OneDrive\Desktop\JazAI-Installer-Development\installer\offline\installers"
param(
  [string]$Action = "menu",
  [string]$OfflineDir = "",
  [switch]$Yes, [switch]$DryRun, [switch]$WithNode, [switch]$RemoveData, [switch]$NoVoice,
  [string]$File = ""
)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$lock = Get-Content (Join-Path $here "components.lock.json") -Raw | ConvertFrom-Json

function Find-Python {
  foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python314\python.exe", "$env:ProgramFiles\Python314\python.exe")) {
    if (Test-Path $c) { return $c }
  }
  try { $p = (& py -3.14 -c "import sys;print(sys.executable)" 2>$null); if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() } } catch {}
  return $null
}

$python = Find-Python
if (-not $python) {
  $entry = $lock.python
  Write-Host "Python $($entry.version) is not installed."
  if ($DryRun) { Write-Host "[dry run] would download and install Python $($entry.version)"; $python = "python" }
  else {
    if (-not $Yes) { if ((Read-Host "Download and install Python $($entry.version) for your user account? [Y/n]") -match '^(n|no)$') { return } }
    $installer = $null
    $found = $null
    if ($OfflineDir -and (Test-Path $OfflineDir)) { $found = Get-ChildItem $OfflineDir -Recurse -Filter $entry.file -File -ErrorAction SilentlyContinue | Select-Object -First 1 }
    if (-not $found -and (Test-Path (Join-Path $here $entry.file))) { $found = Get-Item (Join-Path $here $entry.file) }   # carried inside the setup program
    if ($found) { $installer = $found.FullName }
    else {
      $installer = Join-Path $env:TEMP $entry.file
      Write-Host "Downloading $($entry.url) ..."
      Invoke-WebRequest -Uri $entry.url -OutFile $installer -UseBasicParsing
    }
    $actual = (Get-FileHash $installer -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $entry.sha256.ToLower()) { Write-Host "The Python installer does not match its pinned checksum. Stopping." -ForegroundColor Red; exit 1 }
    Start-Process $installer -ArgumentList "/quiet","InstallAllUsers=0","PrependPath=1","Include_test=0" -Wait
    $python = Find-Python
    if (-not $python) { Write-Host "Python was installed but could not be found. Close this window, open a new PowerShell and run this again." -ForegroundColor Yellow; exit 1 }
  }
}

$arguments = @((Join-Path $here "jazai_setup.py"), $Action)
if ($Yes) { $arguments += "--yes" }
if ($DryRun) { $arguments += "--dry-run" }
if ($WithNode) { $arguments += "--with-node" }
if ($NoVoice) { $arguments += "--no-voice" }
if ($RemoveData) { $arguments += "--remove-data" }
if ($File) { $arguments += @("--file", $File) }
if ($OfflineDir) { $arguments += @("--offline-dir", $OfflineDir) }
& $python @arguments
exit $LASTEXITCODE
