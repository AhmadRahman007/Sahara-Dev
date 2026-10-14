"""
server.py  (put in DRAG/agents/)

Local FastAPI service the Next.js app calls. Bound to 127.0.0.1 so nothing leaves the machine.
Request bodies are never logged (they contain financial figures).
The answer model is Gemini when GEMINI_API_KEY is set (gemini_llm.py); otherwise none (base_agent.py).

Run:   uvicorn server:app --host 127.0.0.1 --port 8000
Check: http://127.0.0.1:8000/health      Docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from base_agent import LLM_MODEL, AgentError
from gemini_llm import make_gemini_llm
from orchestrator import Orchestrator
from schemas import ChatRequest, ChatResponse


def create_app(orchestrator=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if orchestrator is not None:
            app.state.orch = orchestrator
        else:
            orch = Orchestrator(llm=make_gemini_llm())     # Gemini if GEMINI_API_KEY is set, else no model
            orch.warm_up()                  # fails fast if chroma_db is missing
            app.state.orch = orch
        yield

    app = FastAPI(title="Sahara tax agents", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health():
        llm = getattr(app.state.orch, "_llm", None)
        return {"status": "ok", "model": getattr(llm, "model_name", LLM_MODEL)}

    @app.post("/chat", response_model=ChatResponse)
    def chat(req: ChatRequest):             # sync def: FastAPI runs it in a thread, so a slow search or model cannot block the server
        try:
            return app.state.orch.answer(req)
        except AgentError as e:
            raise HTTPException(status_code=503, detail=str(e))

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("SAHARA_PORT", "8000")))
