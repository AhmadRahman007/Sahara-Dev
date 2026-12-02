# Starts Vakil's planner service (TY2027 calculator + the trained PPO planner) on port 8002.
Set-Location $PSScriptRoot
uvicorn app:app --port 8002
