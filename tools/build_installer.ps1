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
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { py -m venv $venv }
$python = Join-Path $venv "Scripts\python.exe"
& $python -m pip install --disable-pip-version-check --quiet "pyinstaller==6.19.0"
if ($LASTEXITCODE -ne 0) { Write-Host "Could not install PyInstaller." -ForegroundColor Red; exit 1 }
$setup = Join-Path $repo "setup"
$name = "JazAI-Setup-$version"
& $python -m PyInstaller --noconfirm --clean --onefile --console --name $name `
  --distpath $out --workpath (Join-Path $work "build") --specpath (Join-Path $work "spec") `
  --add-data "$setup\JazAI-Setup.ps1;." --add-data "$setup\jazai_setup.py;." `
  --add-data "$setup\jazai_setup_gui.py;." --add-data "$setup\components.lock.json;." `
  (Join-Path $setup "installer_stub.py")
if ($LASTEXITCODE -ne 0) { Write-Host "The build failed." -ForegroundColor Red; exit 1 }
$exe = Join-Path $out "$name.exe"
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
[System.IO.File]::WriteAllText("$exe.sha256", "$hash  $name.exe`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Built $exe"
Write-Host "SHA-256 $hash"
Write-Host "Windows may warn about an unsigned program the first time it is run (SmartScreen)."
