# Resets EduGreet to a clean state (fresh database, no questions, gaps or attempts).
# Close the "EduGreet backend" window first, run this, then run start-edugreet.ps1 again.
$backend = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "backend"
Push-Location $backend
& ".\.venv\Scripts\python.exe" -m scripts.seed --reset
Pop-Location
