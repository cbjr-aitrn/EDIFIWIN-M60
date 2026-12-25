# Optional standalone EXE build script using PyInstaller
# Run in PowerShell: .\build_exe.ps1

$ErrorActionPreference = "Stop"
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPy)) {
    throw "Virtual environment not found at $venvPy"
}

Write-Host "Installing PyInstaller in venv..." -ForegroundColor Cyan
& $venvPy -m pip install pyinstaller

Write-Host "Building EdifierM60Control.exe..." -ForegroundColor Cyan
& $venvPy -m PyInstaller `
    --noconfirm `
    --windowed `
    --onefile `
    --name "EdifierM60Control" `
    --hidden-import "bleak.backends.winrt" `
    --hidden-import "qasync" `
    --hidden-import "pycaw" `
    --hidden-import "comtypes" `
    (Join-Path $PSScriptRoot "run.py")

Write-Host "Build complete! Output: dist\EdifierM60Control.exe" -ForegroundColor Green
