# Starts Thagi Report for development on Windows, on ports that avoid 3000, 5173, 8000 and 8001.
#   Backend (FastAPI):  http://127.0.0.1:8010
#   Frontend (React):   http://127.0.0.1:5180   <- open this one
# Usage (PowerShell, from this folder):  powershell -ExecutionPolicy Bypass -File .\run-dev.ps1
param([int]$ApiPort = 8010, [int]$WebPort = 5180)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

$backend = @"
cd '$root\backend'
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install -q -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port $ApiPort --reload
"@
$frontend = @"
cd '$root\frontend'
if (-not (Test-Path node_modules)) { npm install }
`$env:API_URL = 'http://127.0.0.1:$ApiPort'
npx vite --host 127.0.0.1 --port $WebPort --strictPort
"@

Start-Process powershell -ArgumentList '-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', $backend
Start-Process powershell -ArgumentList '-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', $frontend
# First run installs packages, which can take a few minutes: wait until the app answers.
Write-Host "Waiting for the app to start (first run can take a few minutes)..."
for ($i = 0; $i -lt 300; $i++) {
  try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$WebPort" | Out-Null; break } catch { Start-Sleep -Seconds 2 }
}
Start-Process "http://127.0.0.1:$WebPort"
Write-Host "Backend:  http://127.0.0.1:$ApiPort/api/health"
Write-Host "App:      http://127.0.0.1:$WebPort    Chat: http://127.0.0.1:$WebPort/chat    Keypad: http://127.0.0.1:$WebPort/phone"
