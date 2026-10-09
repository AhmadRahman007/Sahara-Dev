cd DRAG\agents
$env:OLLAMA_URL = "http://localhost:11434"
$env:SAHARA_LLM = "gemma3:12b"
uvicorn server:app --host 127.0.0.1 --port 8000