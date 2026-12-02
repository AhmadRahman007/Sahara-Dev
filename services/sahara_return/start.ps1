# Starts Sahara's return service (tax year 2026: form checks, calculator, wealth check, IRIS plan) on port 8004.
Set-Location $PSScriptRoot
uvicorn app:app --port 8004
