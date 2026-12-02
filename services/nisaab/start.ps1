# Starts the Nisaab service on port 8003. AI suggestions (SAHARA's reader on Modal) switch on by themselves when
# frontend\.env.local has SAHARA_READER_URL and SAHARA_READER_TOKEN; check them with: python check_ai.py
Set-Location $PSScriptRoot
uvicorn app:app --port 8003
