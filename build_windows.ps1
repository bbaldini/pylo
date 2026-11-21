# Crea TurniMedicinaD.exe (un solo file, da copiare su qualsiasi PC Windows 10/11).
# Uso: powershell -ExecutionPolicy Bypass -File build_windows.ps1
param([string]$Src = $PSScriptRoot)
$ErrorActionPreference = "Stop"
$base  = Join-Path $env:LOCALAPPDATA "TurniMedicinaA-build"
$build = Join-Path $base "build"
Remove-Item -Recurse -Force (Join-Path $build "src") -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path (Join-Path $build "src") | Out-Null
Copy-Item (Join-Path $Src "app\*") (Join-Path $build "src") -Recurse -Force
Set-Location $build
if (-not (Test-Path ".venv\Scripts\python.exe")) { py -3 -m venv .venv }
& .venv\Scripts\python.exe -m pip install -q --upgrade pip
& .venv\Scripts\python.exe -m pip install -q -r (Join-Path $Src "requirements.txt") pyinstaller
$dist = Join-Path $base "dist"
& .venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name TurniMedicinaD `
    --icon (Join-Path $build "src\static\icon.ico") --paths "src" --add-data "src\static;static" `
    --hidden-import server --hidden-import core --hidden-import service --hidden-import chat --hidden-import excel_io `
    --collect-submodules anthropic --collect-submodules webview `
    --distpath $dist --workpath (Join-Path $build "work") --specpath $build "src\main.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller non è riuscito (codice $LASTEXITCODE)" }
Write-Host "OK: $(Join-Path $dist 'TurniMedicinaD.exe')  $((Get-Item (Join-Path $dist 'TurniMedicinaD.exe')).LastWriteTime)"
