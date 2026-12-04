# Builds dist\TicketWatch\TicketWatch.exe and the installer dist\TicketWatch-Setup-<version>.exe.
# Needs: .venv with the app installed, PyInstaller in it, and Inno Setup 6.
#   .venv\Scripts\pip install -e . pyinstaller
#   winget install JRSoftware.InnoSetup
# Run from anywhere: powershell -ExecutionPolicy Bypass -File packaging\build.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"

$version = (& $py -c "import ticketwatch; print(ticketwatch.__version__)").Trim()
Write-Host "TicketWatch $version"

New-Item -ItemType Directory -Force build | Out-Null
& $py -m ticketwatch.icon build\icon.ico build\icon.png
if ($LASTEXITCODE) { throw "icon failed" }

& $py -m PyInstaller packaging\ticketwatch.spec --noconfirm --clean --distpath dist --workpath build\pyinstaller
if ($LASTEXITCODE) { throw "PyInstaller failed" }

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found: winget install JRSoftware.InnoSetup" }
& $iscc /Qp "/DAppVersion=$version" packaging\installer.iss
if ($LASTEXITCODE) { throw "Inno Setup failed" }

Get-Item "dist\TicketWatch-Setup-$version.exe" | Select-Object FullName, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
