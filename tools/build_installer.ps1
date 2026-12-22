# Builds JazAI-Setup-<version>.exe (one file) with PyInstaller. Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File tools\build_installer.ps1
# Output: ..\JazAI-Releases\JazAI-Setup-<version>.exe and .sha256
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $repo "VERSION") -Raw).Trim()
$work = Join-Path (Split-Path $repo -Parent) "JazAI-Build"
$out = Join-Path (Split-Path $repo -Parent) "JazAI-Releases"
New-Item -ItemType Directory -Force -Path $work, $out | Out-Null
$venv = Join-Path $work "venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { if ($env:JAZAI_PYTHON) { & $env:JAZAI_PYTHON -m venv $venv } else { py -m venv $venv } }
$python = Join-Path $venv "Scripts\python.exe"
& $python -m pip install --disable-pip-version-check --quiet "pyinstaller==6.19.0"
if ($LASTEXITCODE -ne 0) { Write-Host "Could not install PyInstaller." -ForegroundColor Red; exit 1 }
$setup = Join-Path $repo "setup"
$lock = Get-Content (Join-Path $setup "components.lock.json") -Raw | ConvertFrom-Json
$extra = @()
if ($lock.ollama_cpu -and $lock.ollama_cpu.sha256) {
  $pack = Join-Path $out $lock.ollama_cpu.file
  if (-not (Test-Path $pack)) { Write-Host "Missing $pack. Run: py tools\build_ollama_cpu.py" -ForegroundColor Red; exit 1 }
  if ((Get-FileHash $pack -Algorithm SHA256).Hash.ToLower() -ne $lock.ollama_cpu.sha256.ToLower()) { Write-Host "$pack does not match the pinned checksum. Run: py tools\build_ollama_cpu.py" -ForegroundColor Red; exit 1 }
  $extra = @("--add-data", "$pack;.")
  Write-Host "Bundling the trimmed Ollama ($($lock.ollama_cpu.file))"
} else { Write-Host "No trimmed Ollama pinned; the installer will download the full Ollama when needed." -ForegroundColor Yellow }
foreach ($name in @("python", "python313", "app")) {
  $entry = $lock.$name
  if (-not ($entry -and $entry.sha256 -and $entry.file)) { continue }
  $file = Join-Path $out $entry.file
  if (-not (Test-Path $file)) { Write-Host "Not carrying $($entry.file) (not in $out); setup will download it. Run py tools\build_offline_pack.py to fetch it." -ForegroundColor Yellow; continue }
  if ((Get-FileHash $file -Algorithm SHA256).Hash.ToLower() -ne $entry.sha256.ToLower()) { Write-Host "$file does not match the pinned checksum." -ForegroundColor Red; exit 1 }
  $extra += @("--add-data", "$file;.")
  Write-Host "Carrying $($entry.file)"
}
$vinfo = Join-Path $work "version-info.txt"
& $python (Join-Path $repo "tools\make_version_info.py") $version $vinfo
if ($LASTEXITCODE -ne 0) { Write-Host "Could not write the version information." -ForegroundColor Red; exit 1 }
$name = "JazAI-Setup-$version"
& $python -m PyInstaller --noconfirm --clean --onefile --console --name $name `
  --distpath $out --workpath (Join-Path $work "build") --specpath (Join-Path $work "spec") `
  --version-file $vinfo `
  --add-data "$setup\JazAI-Setup.ps1;." --add-data "$setup\jazai_setup.py;." `
  --add-data "$setup\jazai_setup_gui.py;." --add-data "$setup\components.lock.json;." `
  @extra `
  (Join-Path $setup "installer_stub.py")
if ($LASTEXITCODE -ne 0) { Write-Host "The build failed." -ForegroundColor Red; exit 1 }
$exe = Join-Path $out "$name.exe"
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
[System.IO.File]::WriteAllText("$exe.sha256", "$hash  $name.exe`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Built $exe"
Write-Host "SHA-256 $hash"
Write-Host "Windows may warn about an unsigned program the first time it is run (SmartScreen)."
