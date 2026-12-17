"""Amanat: SAHARA's savings and investment guide (the service behind /dashboard/amanat).

    uvicorn app:app --port 8005

The chat uses the same language model as Vakil (SAHARA_LLM_* in frontend/.env.local, today Gemini).
The plan, today's rates, the scheme check and the offer check work without it."""
from __future__ import annotations

import os
import threading
from dataclasses import fields

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from amanat import DATA, agent, checks, config, db, planner, scheduler

SOURCE = config.load()
cfg = config.llm()
print(f"Amanat: language model {'%s (%s)' % (cfg['model'], cfg['provider']) if cfg else 'not set'}"
      f"{' from ' + SOURCE if SOURCE else ''}; law KB at {config.kb_url()}")

@asynccontextmanager
async def lifespan(_app):
    job = None
    if scheduler.enabled():
        job = scheduler.Scheduler()
        job.start()
        print(f"Amanat: daily re-check at {job.hour:02d}:00; stale sources refresh a few seconds after start")
    yield
    if job:
        job.stop()


app = FastAPI(title="Amanat", docs_url=None, redoc_url=None, lifespan=lifespan)
ORIGINS = os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["POST", "GET"], allow_headers=["Content-Type", "X-Filename"])
_lock = threading.Lock()


def con():
    c = db.connect()
    db.load_seed(c, DATA / "seed.json")
    return c


class ChatIn(BaseModel):
    messages: list[dict]
    profile: dict | None = None   # sent by "Make my plan": the plan is computed here, the model only explains it


class OfferIn(BaseModel):
    description: str
    company: str | None = None


@app.get("/")
def index():
    return {"service": "amanat", "page": "open SAHARA and choose Amanat", "status": "/api/status"}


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
            if body.profile:
                return agent.explain_plan(c, msgs, body.profile)
            return agent.answer_savings_question(c, msgs)
        except Exception as e:  # surface API errors to the page instead of a blank 500
            raise HTTPException(502, f"{e.__class__.__name__}: {e}")


@app.post("/api/plan")
def create_savings_plan(profile: dict):
    allowed = {f.name for f in fields(planner.Profile)}
    try:
        p = planner.Profile(**{k: v for k, v in profile.items() if k in allowed})
    except TypeError as e:
        raise HTTPException(400, str(e))
    out = planner.build_savings_plan(con(), p)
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
    out = agent.run_tool(c, "_tables", {})
    out["sources"] = scheduler.freshness(c)
    out["changes"] = db.recent_changes(c, days=60, limit=30)
    from amanat.scrapers import banks as bank_scraper
    out["banks"] = []
    for b in bank_scraper.BANKS:
        n, stale, last = c.execute("SELECT COUNT(*), COALESCE(SUM(stale), 0), MAX(scraped_at) FROM options "
                                   "WHERE id LIKE ?", (f"bank_{b['key']}:%",)).fetchone()
        out["banks"].append({"key": b["key"], "provider": b["provider"], "products": n, "stale": stale,
                             "checked": last})
    st = scheduler.state
    out["refresh"] = {"running": st["running"], "last_report": st["last_report"], "last_run_at": st["last_run_at"],
                      "next_run_at": st["next_run_at"], "trigger": st["trigger"], "auto": scheduler.enabled()}
    m = config.llm()
    out["chat_enabled"] = m is not None
    out["model"] = m["model"] if m else None
    return out


@app.get("/api/changes")
def changes(days: int = 30, source: str | None = None):
    return {"changes": db.recent_changes(con(), days=days, source=source)}


@app.post("/api/refresh")
def refresh(source: str | None = None):
    if scheduler.state["running"]:
        return {"started": False, "message": "a refresh is already running"}
    names = [source] if source else list(scheduler.SCHEDULE)
    threading.Thread(target=scheduler.run, args=(names, "button"), daemon=True).start()
    return {"started": True, "sources": names}


@app.post("/api/mufap-import")
async def mufap_import(request: Request):
    """Weekly MUFAP import: the page saved from the browser, sent as the request body."""
    body = await request.body()
    if len(body) < 1000:
        raise HTTPException(400, "Empty file. Save the MUFAP performance page (Ctrl+S) and choose that file.")
    if len(body) > 30_000_000:
        raise HTTPException(400, "File too large.")
    name = request.headers.get("x-filename", "mufap.html")
    suffix = Path(name).suffix.lower() if Path(name).suffix.lower() in (".html", ".htm", ".xlsx", ".csv") else ".html"
    tmp = DATA / f"mufap_upload{suffix}"
    tmp.write_bytes(body)
    try:
        report = scheduler.run(["mufap"], "mufap import", mufap_file=str(tmp))
    finally:
        tmp.unlink(missing_ok=True)
    if report is None:
        raise HTTPException(409, "A refresh is running; try again in a minute.")
    r = report[0]
    if not r["ok"]:
        raise HTTPException(400, "; ".join(r["notes"])[:400])
    return {"ok": True, "funds": r["fresh"]}


@app.post("/api/bank-import")
async def bank_import(request: Request, bank: str):
    """A bank that blocks scripts (HBL): its PKR rate sheet saved from the browser (PDF or page), as the body.
    Only that bank's rows change."""
    from amanat.scrapers import banks as bank_scraper
    if bank not in {b["key"] for b in bank_scraper.BANKS}:
        raise HTTPException(400, f"Unknown bank '{bank}'.")
    body = await request.body()
    if len(body) < 1000:
        raise HTTPException(400, "Empty file. Download the bank's rate sheet PDF and choose that file.")
    if len(body) > 30_000_000:
        raise HTTPException(400, "File too large.")
    tmp = DATA / f"bank_upload_{bank}{'.pdf' if body[:4] == b'%PDF' else '.html'}"
    tmp.write_bytes(body)
    try:
        report = scheduler.run(["banks"], f"{bank} import", bank_file=(bank, str(tmp)))
    finally:
        tmp.unlink(missing_ok=True)
    if report is None:
        raise HTTPException(409, "A refresh is running; try again in a minute.")
    r = report[0]
    if not r["ok"]:
        raise HTTPException(400, "; ".join(r["notes"])[:400])
    return {"ok": True, "products": r["fresh"]}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("AMANAT_PORT", 8005)))
