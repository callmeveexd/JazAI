# Builds JazAI-Imager-<version>.exe (one file) with PyInstaller. Run from anywhere:
#   powershell -ExecutionPolicy Bypass -File tools\build_imager.ps1
# Output: ..\JazAI-Releases\JazAI-Imager-<version>.exe and .sha256
# The exe asks for administrator rights when it starts: Windows needs them to write a memory card.
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$version = [regex]::Match((Get-Content (Join-Path $repo "imager\jazai_imager\__init__.py") -Raw), 'VERSION = "([\d.]+)"').Groups[1].Value
if (-not $version) { Write-Host "No version found." -ForegroundColor Red; exit 1 }
$local = $env:LOCALAPPDATA
if (-not $local) { $local = [System.IO.Path]::GetTempPath() }
$work = Join-Path $local "JazAI-ImagerBuild"
$dist = Join-Path $work "dist"
$out = Join-Path (Split-Path $repo -Parent) "JazAI-Releases"
New-Item -ItemType Directory -Force -Path $work, $dist, $out | Out-Null

function New-Venv($name, $packages) {
  $venv = Join-Path $work $name
  $python = Join-Path $venv "Scripts\python.exe"
  if (-not (Test-Path $python)) { if ($env:JAZAI_PYTHON) { & $env:JAZAI_PYTHON -m venv $venv } else { py -3.14 -m venv $venv } }
  if (-not (Test-Path $python)) { Write-Host "Could not create the build environment in $venv." -ForegroundColor Red; exit 1 }
  & $python -m pip install --disable-pip-version-check --quiet @packages | Out-Host
  if ($LASTEXITCODE -ne 0) { Write-Host "Could not install: $packages" -ForegroundColor Red; exit 1 }
  return $python
}

# esptool is GPL: it becomes a program of its own, next to the Imager and not part of it.
$tool = New-Venv "venv-esptool" @("pyinstaller==6.19.0", "esptool==5.7.0")
$entry = Join-Path $work "esptool_entry.py"
[System.IO.File]::WriteAllText($entry, "import esptool`nesptool._main()`n", (New-Object System.Text.UTF8Encoding($false)))
& $tool -m PyInstaller --noconfirm --clean --onefile --console --name esptool --collect-all esptool --distpath $dist --workpath (Join-Path $work "build-esptool") --specpath $work $entry
if ($LASTEXITCODE -ne 0) { Write-Host "Building esptool failed." -ForegroundColor Red; exit 1 }
& (Join-Path $dist "esptool.exe") version
if ($LASTEXITCODE -ne 0) { Write-Host "The esptool that was built does not start." -ForegroundColor Red; exit 1 }

$python = New-Venv "venv-imager" @("pyinstaller==6.19.0", "PySide6-Essentials==6.12.1", "requests==2.34.2", "pyserial==3.5", "pillow")
# The parts of Raz and JazAI that go on a card, without leftovers of Python runs.
$carry = Join-Path $work "carry"
if (Test-Path $carry) { Remove-Item $carry -Recurse -Force }
foreach ($part in "raz", "src\app\core") {
  $to = Join-Path $carry $part
  New-Item -ItemType Directory -Force -Path (Split-Path $to -Parent) | Out-Null
  Copy-Item (Join-Path $repo $part) $to -Recurse
}
Get-ChildItem $carry -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
$name = "JazAI-Imager-$version"
& $python -m PyInstaller --noconfirm --clean --onefile --windowed --uac-admin --name $name `
  --distpath $dist --workpath (Join-Path $work "build") --specpath $work `
  --icon (Join-Path $repo "src\app\branding\app-icon.png") `
  --paths (Join-Path $repo "imager") --paths (Join-Path $repo "raz") --paths (Join-Path $repo "src") `
  --hidden-import serial.tools.list_ports --hidden-import app.core.windows_zones `
  --add-data "$carry\raz;raz" --add-data "$carry\src;src" `
  --add-binary "$(Join-Path $dist 'esptool.exe');." --add-data "$(Join-Path $repo 'imager\ESPTOOL-LICENSE.txt');." `
  (Join-Path $repo "imager\jazai_imager\__main__.py")
if ($LASTEXITCODE -ne 0) { Write-Host "The build failed." -ForegroundColor Red; exit 1 }
$built = Join-Path $dist "$name.exe"
$exe = Join-Path $out "$name.exe"
Copy-Item $built $exe -Force
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
[System.IO.File]::WriteAllText("$exe.sha256", "$hash  $name.exe`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Built $exe"
Write-Host "SHA-256 $hash"
