# JazAI Setup launcher. Installs Python first if needed, then runs jazai_setup.py.
# Examples:
#   .\JazAI-Setup.ps1                         (menu)
#   .\JazAI-Setup.ps1 install -DryRun         (show what would happen, change nothing)
#   .\JazAI-Setup.ps1 install -OfflineDir "C:\Users\Vee\OneDrive\Desktop\JazAI-Installer-Development\installer\offline\installers"
param(
  [string]$Action = "menu",
  [string]$OfflineDir = "",
  [switch]$Yes, [switch]$DryRun, [switch]$WithNode, [switch]$RemoveData, [switch]$NoVoice, [switch]$AcceptTerms,
  [string]$File = ""
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Windows PowerShell 5.1 downloads many times slower while it draws the bar
$Action = $Action.ToLower()                # jazai_setup.py knows the actions in lower case only
# A folder given with a trailing \ and a space in it would otherwise swallow the arguments that follow it.
if ($OfflineDir.Length -gt 3) { $OfflineDir = $OfflineDir.TrimEnd('\') }
$here = $PSScriptRoot
$lock = Get-Content (Join-Path $here "components.lock.json") -Raw | ConvertFrom-Json

function Find-Python {
  foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python314\python.exe", "$env:ProgramFiles\Python314\python.exe")) {
    if (Test-Path $c) { return $c }
  }
  try { $p = (& py -3.14 -c "import sys;print(sys.executable)" 2>$null); if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() } } catch {}
  return $null
}

# Terms of use come first: nothing is downloaded or installed until they are accepted. -Yes does not accept them; -AcceptTerms does.
$termsAccepted = $false
# From the menu, Python is only installed for someone who is about to install, so the terms come before that too.
if (($Action -in @("install", "repair", "update") -or ($Action -eq "menu" -and -not (Find-Python))) -and -not $DryRun) {
  $termsFile = Join-Path $here "TERMS.txt"
  if (-not (Test-Path $termsFile)) { Write-Host "TERMS.txt is missing from this setup, so it cannot continue." -ForegroundColor Red; exit 1 }
  $termsText = Get-Content $termsFile -Raw
  $termsVersion = 0
  if ($termsText -match 'Terms version:\s*(\d+)') { $termsVersion = [int]$Matches[1] }
  $record = Join-Path $env:LOCALAPPDATA "JazAI\config\terms-accepted.json"
  if (Test-Path $record) { try { if ([int]((Get-Content $record -Raw | ConvertFrom-Json).terms_version) -ge $termsVersion) { $termsAccepted = $true } } catch {} }
  if (-not $termsAccepted -and $AcceptTerms) { $termsAccepted = $true }
  if (-not $termsAccepted) {
    Write-Host $termsText
    $typed = Read-Host "Type AGREE to accept these terms, or press Enter to cancel"
    if ("$typed".Trim().ToUpper() -ne "AGREE") { Write-Host "You need to agree to the terms of use to install or update JazAI. Nothing was changed."; exit 1 }
    $termsAccepted = $true
  }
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
      try { Invoke-WebRequest -Uri $entry.url -OutFile $installer -UseBasicParsing }
      catch { Write-Host "Could not download Python: $($_.Exception.Message)" -ForegroundColor Red; Write-Host "Check your internet connection and run this again, or use an offline folder (-OfflineDir)."; exit 1 }
    }
    $actual = (Get-FileHash $installer -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $entry.sha256.ToLower()) { Write-Host "The Python installer does not match its pinned checksum. Stopping." -ForegroundColor Red; exit 1 }
    $proc = Start-Process $installer -ArgumentList "/quiet","InstallAllUsers=0","PrependPath=1","Include_test=0" -Wait -PassThru
    if ($proc.ExitCode -ne 0 -and $proc.ExitCode -ne 3010) { Write-Host "The Python installer stopped with code $($proc.ExitCode). Close this window, open a new PowerShell and run this again." -ForegroundColor Yellow; exit 1 }
    $python = Find-Python
    if (-not $python) { Write-Host "Python was installed but could not be found. Close this window, open a new PowerShell and run this again." -ForegroundColor Yellow; exit 1 }
  }
}

$arguments = @((Join-Path $here "jazai_setup.py"), $Action)
if ($Yes) { $arguments += "--yes" }
if ($termsAccepted) { $arguments += "--accept-terms" }
if ($DryRun) { $arguments += "--dry-run" }
if ($WithNode) { $arguments += "--with-node" }
if ($NoVoice) { $arguments += "--no-voice" }
if ($RemoveData) { $arguments += "--remove-data" }
if ($File) { $arguments += @("--file", $File) }
if ($OfflineDir) { $arguments += @("--offline-dir", $OfflineDir) }
& $python @arguments
exit $LASTEXITCODE
