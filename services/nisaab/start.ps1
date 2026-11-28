# Starts the Nisaab service on port 8003. If services\nisaab\reader.env exists, its NISAAB_AI_URL and
# NISAAB_AI_TOKEN switch on AI suggestions from SAHARA's Qwen reader on Modal. reader.env is never committed.
$envFile = Join-Path $PSScriptRoot 'reader.env'
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.+?)\s*$') { Set-Item -Path "env:$($matches[1])" -Value $matches[2] }
    }
    Write-Host "AI suggestions: on ($env:NISAAB_AI_URL)"
} else {
    Write-Host "AI suggestions: off (create services\nisaab\reader.env from reader.env.example to switch them on)"
}
Set-Location $PSScriptRoot
uvicorn app:app --port 8003
