# Builds JazAI-Setup-<version>.exe (one file) with PyInstaller. Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File tools\build_installer.ps1
# Output: ..\JazAI-Releases\JazAI-Setup-<version>.exe and .sha256
# The build itself happens in %LOCALAPPDATA%\JazAI-InstallerBuild, never in OneDrive: OneDrive locks files while a build
# writes them and may keep the parts only in the cloud. Parts that are missing or cannot be read are fetched again.
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $repo "VERSION") -Raw).Trim()
$local = $env:LOCALAPPDATA
if (-not $local) { $local = [System.IO.Path]::GetTempPath() }
$work = Join-Path $local "JazAI-InstallerBuild"
$parts = Join-Path $work "parts"
$dist = Join-Path $work "dist"
$out = Join-Path (Split-Path $repo -Parent) "JazAI-Releases"
New-Item -ItemType Directory -Force -Path $work, $out, $parts, $dist | Out-Null
$venv = Join-Path $work "venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { if ($env:JAZAI_PYTHON) { & $env:JAZAI_PYTHON -m venv $venv } else { py -3.14 -m venv $venv } }
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { Write-Host "Could not create the build environment in $venv." -ForegroundColor Red; exit 1 }
$python = Join-Path $venv "Scripts\python.exe"
& $python -m pip install --disable-pip-version-check --quiet "pyinstaller==6.19.0"
if ($LASTEXITCODE -ne 0) { Write-Host "Could not install PyInstaller." -ForegroundColor Red; exit 1 }
$setup = Join-Path $repo "setup"
$lock = Get-Content (Join-Path $setup "components.lock.json") -Raw | ConvertFrom-Json
if ($lock.app.version -ne $version) { Write-Host "The setup file would carry JazAI $($lock.app.version), not $version. Run: py tools\pin_release.py $version" -ForegroundColor Red; exit 1 }
$extra = @()
& $python (Join-Path $repo "tools\fetch_components.py") --all --out $parts --look-in $out
if ($LASTEXITCODE -ne 0) { Write-Host "Not every part of the setup file could be fetched (see above). Nothing was built." -ForegroundColor Red; exit 1 }
foreach ($name in @("ollama_cpu", "python", "python313", "app")) {
  $entry = $lock.$name
  if (-not ($entry -and $entry.sha256 -and $entry.file)) { continue }
  $file = Join-Path $parts $entry.file
  if ((Get-FileHash $file -Algorithm SHA256).Hash.ToLower() -ne $entry.sha256.ToLower()) { Write-Host "$file does not match the pinned checksum." -ForegroundColor Red; exit 1 }
  $extra += @("--add-data", "$file;.")
  Write-Host "Carrying $($entry.file)"
}
$vinfo = Join-Path $work "version-info.txt"
& $python (Join-Path $repo "tools\make_version_info.py") $version $vinfo
if ($LASTEXITCODE -ne 0) { Write-Host "Could not write the version information." -ForegroundColor Red; exit 1 }
$name = "JazAI-Setup-$version"
& $python -m PyInstaller --noconfirm --clean --onefile --console --name $name `
  --distpath $dist --workpath (Join-Path $work "build") --specpath (Join-Path $work "spec") `
  --version-file $vinfo `
  --add-data "$setup\JazAI-Setup.ps1;." --add-data "$setup\jazai_setup.py;." `
  --add-data "$setup\jazai_setup_gui.py;." --add-data "$setup\components.lock.json;." --add-data "$setup\TERMS.txt;." `
  @extra `
  (Join-Path $setup "installer_stub.py")
if ($LASTEXITCODE -ne 0) { Write-Host "The build failed." -ForegroundColor Red; exit 1 }
$built = Join-Path $dist "$name.exe"
$hash = (Get-FileHash $built -Algorithm SHA256).Hash.ToLower()
$exe = Join-Path $out "$name.exe"
Copy-Item $built $exe -Force
if ((Get-FileHash $exe -Algorithm SHA256).Hash.ToLower() -ne $hash) { Write-Host "The copy in $out is not whole. Use $built instead." -ForegroundColor Red; exit 1 }
[System.IO.File]::WriteAllText("$exe.sha256", "$hash  $name.exe`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Built $exe"
Write-Host "SHA-256 $hash"
Write-Host "Windows may warn about an unsigned program the first time it is run (SmartScreen)."
