# One-click Windows release builder (creates portable .zip + Inno Setup .exe installer)
# Usage (PowerShell on Windows 10/11):
#   .\packaging\windows\build_windows.ps1 -Version 0.1.0

param(
    [string]$Version = "0.1.0"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $ProjectRoot

try {
    Write-Host "Running tests..." -ForegroundColor Cyan
    $env:QT_QPA_PLATFORM = "offscreen"
    python -m pytest -q

    Write-Host "Building Calendro with PyInstaller (--onedir)..." -ForegroundColor Cyan
    pyinstaller --clean --noconfirm packaging\windows\calendro.spec

    New-Item -ItemType Directory -Force -Path "releases" | Out-Null

    # 1. Portable ZIP bundle
    $StageDir = Join-Path "build" "Calendro-$Version-windows-x86_64"
    if (Test-Path $StageDir) { Remove-Item -Recurse -Force $StageDir }
    New-Item -ItemType Directory -Force -Path $StageDir | Out-Null
    Copy-Item -Recurse -Force "dist\calendro\*" "$StageDir\"
    Copy-Item "LICENSE", "README.md" "$StageDir\"

    $ZipPath = Join-Path "releases" "Calendro-$Version-windows-x86_64.zip"
    if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
    Compress-Archive -Path $StageDir -DestinationPath $ZipPath -Force
    Write-Host "Created portable ZIP: $ZipPath" -ForegroundColor Green

    # 2. Inno Setup installer (if iscc is installed)
    $Iscc = Get-Command iscc -ErrorAction SilentlyContinue
    if (-not $Iscc) {
        $DefaultIscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
        if (Test-Path $DefaultIscc) { $Iscc = $DefaultIscc }
    }
    if ($Iscc) {
        Write-Host "Building Inno Setup installer..." -ForegroundColor Cyan
        & $Iscc "/DAppVersion=$Version" "packaging\windows\calendro.iss"
        Write-Host "Created installer: releases\Calendro-$Version-windows-x86_64-setup.exe" -ForegroundColor Green
    } else {
        Write-Host "Inno Setup (iscc) not found; skipped .exe installer (portable .zip is ready)." -ForegroundColor Yellow
    }
} finally {
    Pop-Location
}

