# Build OLX-Trukker GUI as Windows EXE using PyInstaller
# Run from project root: .\scripts\build_exe.ps1

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

# Install pyinstaller if needed
uv add pyinstaller --link-mode=copy 2>$null

# Build
uv run pyinstaller --noconsole --onefile -n "olx_trukker" -m olx_scraper.gui

Write-Host "Build complete. EXE is in dist/olx_trukker.exe"
Write-Host "Note: Playwright browsers must be installed on target machine (run: uv run playwright install)"
