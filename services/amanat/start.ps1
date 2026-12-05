# Starts Amanat (savings and investment guide) on port 8005. The chat uses the same model as Vakil
# (SAHARA_LLM_* in frontend\.env.local). Refresh the rates first with: python refresh.py
Set-Location $PSScriptRoot
uvicorn app:app --port 8005
