"""Amanat: SAHARA's savings and investment guide (standalone service and page).

    uvicorn app:app --port 8005          # then open http://localhost:8005

The chat uses the same language model as Vakil (SAHARA_LLM_* in frontend/.env.local, today Gemini).
The plan, today's rates, the scheme check and the offer check work without it."""
from __future__ import annotations

import os
import threading
from dataclasses import fields

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from amanat import DATA, ROOT, agent, checks, config, db, planner

SOURCE = config.load()
cfg = config.llm()
print(f"Amanat: language model {'%s (%s)' % (cfg['model'], cfg['provider']) if cfg else 'not set'}"
      f"{' from ' + SOURCE if SOURCE else ''}; law KB at {config.kb_url()}")

app = FastAPI(title="Amanat", docs_url=None, redoc_url=None)
ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["POST", "GET"], allow_headers=["Content-Type"])
_lock = threading.Lock()
_refreshing = {"running": False, "report": None}


def con():
    c = db.connect()
    db.load_seed(c, DATA / "seed.json")
    return c


class ChatIn(BaseModel):
    messages: list[dict]


class OfferIn(BaseModel):
    description: str
    company: str | None = None


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.post("/api/chat")
def chat(body: ChatIn):
    if config.llm() is None:
        raise HTTPException(503, "No language model set up: add SAHARA_LLM_* to frontend/.env.local (same as Vakil).")
    msgs = [m for m in body.messages if m.get("role") in ("user", "assistant")][-20:]
    if not msgs or msgs[-1]["role"] != "user":
        raise HTTPException(400, "last message must be from the user")
    with _lock:
        c = con()
        try:
            return agent.chat(c, msgs)
        except Exception as e:  # surface API errors to the page instead of a blank 500
            raise HTTPException(502, f"{e.__class__.__name__}: {e}")


@app.post("/api/plan")
def plan(profile: dict):
    allowed = {f.name for f in fields(planner.Profile)}
    try:
        p = planner.Profile(**{k: v for k, v in profile.items() if k in allowed})
    except TypeError as e:
        raise HTTPException(400, str(e))
    out = planner.make_plan(con(), p)
    if not out.get("ok"):
        return JSONResponse(out, status_code=400)
    return out


@app.get("/api/options")
def options(category: str | None = None, shariah: bool = False, q: str | None = None, limit: int = 50):
    return agent.run_tool(con(), "search_options", dict(category=category, shariah_only=shariah, text=q, limit=limit))


@app.get("/api/benchmarks")
def benchmarks():
    return agent.run_tool(con(), "get_benchmarks", {})


@app.get("/api/scheme")
def scheme(name: str, city: str | None = None):
    return checks.check_scheme(con(), name, city)


@app.post("/api/offer")
def offer(body: OfferIn):
    return checks.check_offer(con(), body.description, body.company)


@app.get("/api/status")
def status():
    c = con()
    out = agent.run_tool(c, "data_status", {})
    out["refresh"] = {"running": _refreshing["running"], "last_report": _refreshing["report"]}
    c = config.llm()
    out["chat_enabled"] = c is not None
    out["model"] = c["model"] if c else None
    return out


@app.post("/api/refresh")
def refresh():
    if _refreshing["running"]:
        return {"started": False, "message": "already running"}

    def job():
        import refresh as r
        _refreshing["running"] = True
        try:
            _refreshing["report"] = r.run(quiet=True)
        finally:
            _refreshing["running"] = False

    threading.Thread(target=job, daemon=True).start()
    return {"started": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("AMANAT_PORT", 8005)))
