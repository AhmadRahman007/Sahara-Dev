# Starts everything SAHARA runs locally, each in its own window. Run from the repo root:  .\start-all.ps1
# Needs once: the Python packages (see README), `npm install` in frontend, and sahara.db in DRAG\sqlite_build.
$root = $PSScriptRoot
function Start-Part($title, $dir, $cmd) {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='$title'; Set-Location '$root\$dir'; $cmd"
}
Start-Part 'SAHARA law KB :8010'      'DRAG\sqlite_build'      'python kb_api.py --port 8010'
Start-Part 'Vakil planner :8002'      'services\planner'       'uvicorn app:app --port 8002'
Start-Part 'Nisaab :8003'             'services\nisaab'        'uvicorn app:app --port 8003'
Start-Part 'Sahara return :8004'      'services\sahara_return' 'uvicorn app:app --port 8004'
Start-Part 'Amanat :8005'             'services\amanat'        'uvicorn app:app --port 8005'
Start-Part 'SAHARA web :3000'         'frontend'               'npm run dev'
Write-Host 'Started. Open http://localhost:3000 once the web window says Ready. Amanat: http://localhost:8005'
Write-Host 'The document reader runs on Modal; it wakes by itself when Sahara opens (2-3 minutes the first time).'
