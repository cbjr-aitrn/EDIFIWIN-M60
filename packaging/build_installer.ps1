# Repeatable Windows 11 Installer build script for Edifier M60 Control
# Usage: .\packaging\build_installer.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"
$Spec = Join-Path $PSScriptRoot "EdifierM60Control.spec"
$Iss = Join-Path $PSScriptRoot "installer.iss"
$DistExe = Join-Path $Root "dist\EdifierM60Control\EdifierM60Control.exe"
$ReleaseDir = Join-Path $Root "release"
$InstallerExe = Join-Path $ReleaseDir "EdifierM60Control-Setup-v1.0.0.exe"

if (-not (Test-Path $VenvPy)) {
    throw "Virtual environment not found at $VenvPy"
}

Write-Host "=== 1/5 Running automated test suite ===" -ForegroundColor Cyan
$env:QT_QPA_PLATFORM = "offscreen"
& $VenvPy -m pytest -v
if ($LASTEXITCODE -ne 0) { throw "Tests failed." }

Write-Host "=== 2/5 Generating multi-resolution app icon ===" -ForegroundColor Cyan
& $VenvPy (Join-Path $PSScriptRoot "generate_icon.py")
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed." }

Write-Host "=== 3/5 Building PyInstaller --onedir bundle ===" -ForegroundColor Cyan
Push-Location $Root
try {
    & $VenvPy -m PyInstaller --noconfirm --clean $Spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
} finally {
    Pop-Location
}

Write-Host "=== 4/5 Running frozen executable self-check ===" -ForegroundColor Cyan
& $DistExe --self-check
if ($LASTEXITCODE -ne 0) { throw "Frozen self-check failed." }

$DistSizeMB = [math]::Round(((Get-ChildItem (Join-Path $Root "dist\EdifierM60Control") -Recurse | Measure-Object -Property Length -Sum).Sum / 1MB), 1)
Write-Host "Uncompressed bundle size: $DistSizeMB MB" -ForegroundColor Green

Write-Host "=== 5/5 Compiling Inno Setup 6 installer ===" -ForegroundColor Cyan
$IsccCandidates = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
    $Cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($Cmd) { $Iscc = $Cmd.Source }
}
if (-not $Iscc) {
    throw "Inno Setup 6 compiler (ISCC.exe) not found. Install via: winget install JRSoftware.InnoSetup"
}

& $Iscc $Iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed." }

if (-not (Test-Path $InstallerExe)) {
    throw "Expected installer not found at $InstallerExe"
}

$Hash = (Get-FileHash -Algorithm SHA256 $InstallerExe).Hash
$InstallerSizeMB = [math]::Round(((Get-Item $InstallerExe).Length / 1MB), 2)
$ShaFile = Join-Path $ReleaseDir "SHA256SUMS.txt"
"$Hash  $(Split-Path -Leaf $InstallerExe)" | Set-Content -Path $ShaFile -Encoding ASCII

Write-Host ""
Write-Host "BUILD SUCCEEDED!" -ForegroundColor Green
Write-Host "Installer : $InstallerExe ($InstallerSizeMB MB)" -ForegroundColor Green
Write-Host "SHA-256   : $Hash" -ForegroundColor Green
Write-Host "Checksums : $ShaFile" -ForegroundColor Green
