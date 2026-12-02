# Build Bytos Helper for Windows.
# Produces dist\BytosHelper and dist\BytosHelperService (onedir layouts).
# If Inno Setup's ISCC is on PATH, also produces dist\BytosHelper-Setup-0.1.0.exe.
#
#   powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

$Python = $null
foreach ($candidate in @("py -3.12", "py -3.11", "py -3", "python")) {
    try {
        & cmd /c "$candidate --version" | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $Python = $candidate
            break
        }
    } catch {
        continue
    }
}
if (-not $Python) {
    throw "Python 3.11 or newer is required."
}

Write-Host "Using $Python"
if (Test-Path ".venv") {
    Write-Host "Reusing .venv"
} else {
    & cmd /c "$Python -m venv .venv"
}
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -e ".[desktop,dev]" pyinstaller

New-Item -ItemType Directory -Force -Path "dist" | Out-Null

# onedir keeps Qt libraries in separate files, which matches how PySide6 is licensed (LGPL).
& $VenvPython -m PyInstaller --noconfirm --clean --windowed --name BytosHelper --onedir `
    --paths src `
    --collect-submodules bytoshelper `
    --hidden-import PySide6.QtCore `
    --hidden-import PySide6.QtGui `
    --hidden-import PySide6.QtWidgets `
    packaging\run_client.py

& $VenvPython -m PyInstaller --noconfirm --clean --console --name BytosHelperService --onedir `
    --paths src `
    --collect-submodules bytoshelper `
    --collect-submodules uvicorn `
    packaging\run_backend.py

Copy-Item .env.example "dist\BytosHelperService\.env.example" -Force
Write-Host "Built dist\BytosHelper\BytosHelper.exe"
Write-Host "Built dist\BytosHelperService\BytosHelperService.exe"

$Iscc = Get-Command ISCC -ErrorAction SilentlyContinue
if ($Iscc) {
    & $Iscc.Source "packaging\bytoshelper.iss"
    Write-Host "Built dist\BytosHelper-Setup-0.1.0.exe"
} else {
    Write-Host "Inno Setup (ISCC) was not found. The exe folders in dist\ are ready to zip."
}
