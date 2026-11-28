# One-time setup for Windows PowerShell.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -c "import sys; sys.exit(sys.version_info < (3, 11))"
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or newer is required." }
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
# Reports any compiled module this computer refuses to load, and which fallback is used.
Push-Location backend
.venv\Scripts\python.exe -m app.check
$checkFailed = $LASTEXITCODE -ne 0
Pop-Location
if ($checkFailed) { throw "The backend cannot run yet. See the messages above." }
Set-Location frontend
npm ci
if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
npm run build
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
Write-Host "Setup complete. Add one or more AI keys to backend\.env, then run .\start.ps1"
