<#
PowerShell helper to create a Python 3.11 virtualenv, install spaCy and download pt_core_news_sm.

Usage (PowerShell):
  .\scripts\setup_py311_venv.ps1

This script will:
 - check for `py -3.11`
 - create `.venv311` in the repo root
 - bootstrap pip if necessary
 - install `spacy` and download `pt_core_news_sm`

Run the script in a PowerShell prompt WITHOUT interrupting it.
#>

Set-StrictMode -Version Latest

function ExitWith([string]$msg, [int]$code = 1) {
    Write-Error $msg
    exit $code
}

Write-Host "Checking for Python 3.11 (py -3.11) ..."
$pyCheck = & py -3.11 --version 2>$null
if ($LASTEXITCODE -ne 0) {
    ExitWith "Python 3.11 not found via 'py -3.11'. Install Python 3.11 and ensure the py launcher is available."
}

$venvPath = Join-Path (Get-Location) ".venv311"
if (-Not (Test-Path $venvPath)) {
    Write-Host "Creating venv at $venvPath ..."
    & py -3.11 -m venv $venvPath
    if ($LASTEXITCODE -ne 0) { ExitWith "Failed to create venv." }
} else {
    Write-Host "Venv .venv311 already exists, skipping creation."
}

$pythonExe = Join-Path $venvPath "Scripts\python.exe"
if (-Not (Test-Path $pythonExe)) { ExitWith "python.exe not found in venv: $pythonExe" }

Write-Host "Bootstrapping pip (ensurepip) ..."
& $pythonExe -m ensurepip --upgrade
if ($LASTEXITCODE -ne 0) {
    ExitWith "ensurepip failed. Run the script again without interruption or ensure your Python installation allows ensurepip." 
}

Write-Host "Upgrading pip and installing spaCy..."
& $pythonExe -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { ExitWith "Failed to upgrade pip." }

& $pythonExe -m pip install spacy
if ($LASTEXITCODE -ne 0) { ExitWith "Failed to install spaCy." }

Write-Host "Downloading Portuguese model pt_core_news_sm ..."
& $pythonExe -m spacy download pt_core_news_sm
if ($LASTEXITCODE -ne 0) { ExitWith "Failed to download pt_core_news_sm." }

Write-Host "Done. Activate the environment with:`n  .\.venv311\Scripts\Activate.ps1` and restart the server to use spaCy (optional)."
