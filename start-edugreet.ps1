# Starts all three parts of EduGreet in separate windows:
#   1. Mock IQSF / Empirica API  -> http://127.0.0.1:8001
#   2. EduGreet backend (FastAPI) -> http://127.0.0.1:8000  (API docs at /docs)
#   3. Website and portals (React) -> http://localhost:5173
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

# Fills the database on the first run only; does nothing if it already has data.
Push-Location $backend
& ".\.venv\Scripts\python.exe" -m scripts.seed
Pop-Location

Start-Process powershell -WorkingDirectory $backend -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='Mock IQSF API'; .\.venv\Scripts\python.exe -m uvicorn mock_iqsf.app:app --port 8001"
Start-Process powershell -WorkingDirectory $backend -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='EduGreet backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"
Start-Process powershell -WorkingDirectory $frontend -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='EduGreet frontend'; npm run dev"

Start-Sleep -Seconds 4
Start-Process "http://localhost:5173"
