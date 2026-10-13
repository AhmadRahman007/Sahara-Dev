# Starts the old DRAG agent server (law Q&A). Ollama must be running for search embeddings
# (nomic-embed-text). No answer model is built in any more; questions return the closest sections.
cd DRAG\agents
$env:OLLAMA_URL = "http://localhost:11434"
uvicorn server:app --host 127.0.0.1 --port 8000
