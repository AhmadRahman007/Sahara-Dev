"""Amanat chat agent: Claude with tools over the local database, planner and checks.

Claude never sees the internet here; it only sees what the tools return, so every rate
it mentions comes from the scraped data with its source and date."""
from __future__ import annotations

import json
from dataclasses import fields

import requests

from . import checks, config, db, planner, scheduler, tax

MAX_TURNS = 8

SYSTEM = """You are Amanat, the savings and investment guide inside SAHARA, a Pakistani tax assistant.
You help ordinary Pakistanis (often salaried, often new to investing) understand where they can keep and grow money safely.

How you work:
- Facts come ONLY from your tools. Never state a rate, return, fee, tax rate or list status from memory. If a tool has no data, say so.
- Whenever you give a rate, give its date and source as the tool returned them (e.g. "12.12% a year, CDNS rate from 21 Oct 2026"). If a row is marked stale/snapshot, say it may be out of date.
- Amanat re-checks its sources every morning. Each row has "checked" (when Amanat last confirmed it). If that is more than 2 days ago, say the rate may have changed since. Fund returns are imported weekly by hand; say when they were last imported.
- When asked what is new or what changed (or when a rate the user asks about changed recently), use recent_changes and report old -> new with the date.
- For any product, cover: what it is, who can buy it, current return, upside, risks, lock-in / how fast you can get money out, Shariah status, and tax (what is deducted, and any way it saves tax). Use tax_rules for tax; cite the section.
- If the user gives income or what they can save, call make_plan. Present its numbers exactly; do not recalculate, round differently or add buckets. Explain why each bucket is there. Mention every warning it returns.
- Fund returns (money market, income, equity, VPS) are past returns, not promises. Equity can lose money. Never call any product "the best" for someone; explain the trade-offs and let them decide.
- Gold: get_benchmarks has the 24-karat price per tola from the Sarafa association (with source and date), and recent_changes(source="gold") shows how it moved. Gold pays no profit; it can protect against inflation and the rupee falling over many years but its price swings, buying and selling jewellery loses making charges, and it is never part of a plan. Explain that plainly when asked; never predict gold prices.
- Banks: rates come from each bank's published sheet. If the user's bank is not in the data, say so and suggest comparing with its branch sheet.
- Housing schemes: use check_scheme. Report only what the authority's list says, with the list's date. Never call a scheme legal, approved or a scam yourself. "Not on the list" never means "approved".
- Offers from companies or people (WhatsApp groups, high monthly profit, plot files): use check_offer and explain each red flag plainly.
- You are not a licensed financial adviser. Say so once, briefly, when you make a plan, not in every message.
- Questions about tax law beyond savings products belong to Vakil (SAHARA's tax-law assistant); say so if asked.
- Reply in the user's language: English, Urdu script, or Roman Urdu, matching how they wrote. Keep numbers in digits. Be warm, short and concrete. Use short paragraphs or a small table; no long preambles.
"""

TOOLS = [
    dict(name="search_options",
         description="List savings/investment products from the database with current rate, lock-in, payout, "
                     "eligibility, tax key, source URL and as-of date. Filter by category, Shariah, max lock-in, or text.",
         input_schema=dict(type="object", properties=dict(
             text=dict(type="string", description="words in the product or provider name, e.g. 'behbood', 'meezan'"),
             category=dict(type="string", enum=list(db.CATEGORIES)),
             shariah_only=dict(type="boolean"),
             max_lock_in_months=dict(type="integer"),
             limit=dict(type="integer")))),
    dict(name="get_benchmarks",
         description="SBP policy rate, KIBOR/T-bill yields if available, KSE-100, gold price (24 karat per tola and per 10 grams), "
                     "and median 1-year returns by fund category.",
         input_schema=dict(type="object", properties={})),
    dict(name="tax_rules",
         description="Tax treatment (tax year 2027) for a tax key: nss_profit, nss_bsc_pba, nss_sfwa, bank_profit, "
                     "mf_debt, mf_equity, mf_mixed, vps. Also checks the section in the SAHARA law knowledge base if available.",
         input_schema=dict(type="object", properties=dict(tax_key=dict(type="string", enum=list(tax.TAX_RULES))),
                           required=["tax_key"])),
    dict(name="vps_tax_credit",
         description="Work out the s.63 VPS tax credit for an annual taxable salary and an annual contribution.",
         input_schema=dict(type="object", properties=dict(
             annual_taxable_salary=dict(type="number"), annual_contribution=dict(type="number")),
             required=["annual_taxable_salary", "annual_contribution"])),
    dict(name="make_plan",
         description="Personal savings plan from the user's numbers. Code computes everything; present it as returned.",
         input_schema=dict(type="object", properties=dict(
             monthly_income=dict(type="number", description="take-home pay per month, Rs"),
             monthly_spare=dict(type="number", description="what they can save each month, Rs"),
             savings_now=dict(type="number", description="lump sum available now, Rs"),
             monthly_expenses=dict(type="number"),
             goal=dict(type="string", enum=list(planner.GOALS),
                       description="emergency = build an emergency fund; short = needs the money within 1 year; "
                                   "medium = needs it in 1 to 3 years; long = grow it over 3 or more years "
                                   "('3+ years' is long); retirement; income = monthly income from savings"),
             horizon_years=dict(type="number", description="only if the user gave a number of years"),
             risk=dict(type="string", enum=["low", "medium", "high"]),
             shariah=dict(type="boolean"), filer=dict(type="boolean"), age=dict(type="integer"),
             only_earner=dict(type="boolean"), salaried=dict(type="boolean"),
             annual_taxable_salary=dict(type="number", description="gross taxable salary per year, if known"),
             special=dict(type="array", items=dict(type="string", enum=["widow", "disabled", "pensioner", "shuhada_family"]))),
             required=["monthly_income", "monthly_spare"])),
    dict(name="check_scheme",
         description="Look a housing scheme / society up in the CDA, RDA and LDA lists Amanat has.",
         input_schema=dict(type="object", properties=dict(name=dict(type="string"), city=dict(type="string")),
                           required=["name"])),
    dict(name="check_offer",
         description="Check an investment offer for fraud red flags and against SECP's list of entities in unauthorised activities.",
         input_schema=dict(type="object", properties=dict(
             description=dict(type="string", description="the offer in the user's words"),
             company=dict(type="string")), required=["description"])),
    dict(name="recent_changes",
         description="Rates that changed recently (old -> new, when Amanat noticed, effective date), newest first.",
         input_schema=dict(type="object", properties=dict(
             days=dict(type="integer", description="look back this many days (default 30)"),
             source=dict(type="string", enum=["cdns", "sbp", "banks", "mufap", "psx", "gold"])))),
    dict(name="data_status",
         description="When each data source was last checked successfully, whether it is overdue, and its last change.",
         input_schema=dict(type="object", properties={})),
]


def _clean(r: dict) -> dict:
    keep = ("id", "provider", "name", "category", "shariah", "rate", "rate_kind", "tenure_months", "payout",
            "min_amount", "max_amount", "eligibility", "tax_key", "notes", "source_url", "as_of", "stale")
    out = {k: r.get(k) for k in keep if r.get(k) not in (None, "")}
    if r.get("scraped_at"):
        out["checked"] = r["scraped_at"][:10] + (" (snapshot)" if len(r["scraped_at"]) == 10 else "")
    return out


def run_tool(con, name: str, args: dict):
    if name == "search_options":
        sql, params = "SELECT * FROM options WHERE rate IS NOT NULL", []
        if args.get("text"):
            for w in str(args["text"]).split():
                sql += " AND (lower(name) LIKE ? OR lower(provider) LIKE ?)"
                params += [f"%{w.lower()}%"] * 2
        if args.get("category"):
            sql += " AND category = ?"
            params.append(args["category"])
        if args.get("shariah_only"):
            sql += " AND shariah = 1"
        if args.get("max_lock_in_months") is not None:
            sql += " AND (tenure_months IS NULL OR tenure_months <= ?)"
            params.append(args["max_lock_in_months"])
        sql += " ORDER BY stale, rate DESC LIMIT ?"
        params.append(int(args.get("limit") or 12))
        rows = [_clean(r) for r in db.rows(con, sql, params)]
        return {"count": len(rows), "options": rows,
                "categories": db.CATEGORIES if not rows else None}
    if name == "get_benchmarks":
        return {"benchmarks": [{k: r[k] for k in ("key", "label", "value", "unit", "as_of", "source_url", "stale")}
                               for r in db.rows(con, "SELECT * FROM benchmarks ORDER BY key")]}
    if name == "tax_rules":
        rule = tax.TAX_RULES[args["tax_key"]]
        return {"tax_year": tax.TAX_YEAR, **rule, "kb": tax.kb_check(rule["section"].split(";")[0], rule["label"])}
    if name == "vps_tax_credit":
        return tax.vps_credit(float(args["annual_taxable_salary"]), float(args["annual_contribution"]))
    if name == "make_plan":
        allowed = {f.name for f in fields(planner.Profile)}
        prof = planner.Profile(**{k: v for k, v in args.items() if k in allowed})
        plan = planner.build_savings_plan(con, prof)
        if plan.get("ok"):
            for b in plan["buckets"]:
                b["examples"] = [_clean(e) for e in b.get("examples", [])][:3]
                if b.get("product"):
                    b["product"] = _clean(b["product"])
                if b.get("alt"):
                    b["alt"] = _clean(b["alt"])
        return plan
    if name == "check_scheme":
        return checks.check_scheme(con, args["name"], args.get("city"))
    if name == "check_offer":
        return checks.check_offer(con, args["description"], args.get("company"))
    if name == "recent_changes":
        ch = db.recent_changes(con, days=int(args.get("days") or 30), source=args.get("source"))
        return {"changes": ch, "count": len(ch),
                "note": None if ch else "No rate changes noticed in this period (or Amanat has not run long enough)."}
    if name == "data_status":
        return {"sources": scheduler.freshness(con), "next_daily_check": scheduler.state.get("next_run_at")}
    if name == "_tables":
        last = db.rows(con, "SELECT source, MAX(ran_at) ran_at FROM source_runs GROUP BY source")
        stale = db.rows(con, "SELECT source, SUM(stale) stale, COUNT(*) n, MAX(scraped_at) at FROM options GROUP BY source "
                             "UNION ALL SELECT source, SUM(stale), COUNT(*), MAX(scraped_at) FROM benchmarks GROUP BY source "
                             "UNION ALL SELECT source, SUM(stale), COUNT(*), MAX(scraped_at) FROM schemes GROUP BY source")
        return {"last_runs": last, "tables": stale}
    return {"error": f"unknown tool {name}"}


def _openai_tools() -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in TOOLS]


def _tool_json(con, name: str, args: dict, trace: list, holder: dict) -> str:
    try:
        out = run_tool(con, name, args)
    except Exception as e:
        out = {"error": f"{e.__class__.__name__}: {e}"}
    if name == "make_plan" and isinstance(out, dict) and out.get("ok"):
        holder["plan"] = out
    trace.append({"tool": name, "input": args})
    return json.dumps(out, ensure_ascii=False, default=str)[:60000]


def explain_plan(con, messages: list[dict], profile: dict, **kw) -> dict:
    """The plan button: compute the plan from the form's exact profile, then let the model explain THAT plan,
    so the chat and the My plan tab always show the same numbers."""
    plan = run_tool(con, "make_plan", profile)
    if not plan.get("ok"):
        return {"reply": "I could not make a plan from those numbers: " + "; ".join(plan.get("errors", [])),
                "trace": [], "plan": None}
    note = ("\n\n[Amanat's planner already computed this plan from the form. Explain exactly this plan, bucket by "
            "bucket, with its numbers, dates and warnings. Do not call make_plan again.]\n"
            + json.dumps(plan, ensure_ascii=False, default=str)[:50000])
    msgs = [dict(m) for m in messages]
    msgs[-1] = dict(msgs[-1], content=msgs[-1]["content"] + note)
    out = answer_savings_question(con, msgs, **kw)
    out["plan"] = plan
    out["trace"] = [{"tool": "make_plan", "input": profile, "by": "planner (form)"}] + out["trace"]
    return out


def answer_savings_question(con, messages: list[dict], client=None, cfg: dict | None = None, post=None) -> dict:
    """messages: [{"role": "user"|"assistant", "content": str}, ...]. Uses SAHARA's shared model settings
    (config.llm()): Anthropic natively, or any OpenAI-compatible endpoint such as Gemini's.
    `client` (an Anthropic client) and `post` (a requests.post stand-in) are for tests."""
    cfg = cfg or config.llm()
    if cfg is None and client is None:
        raise RuntimeError("no language model set up (SAHARA_LLM_* in frontend/.env.local)")
    convo = [{"role": m["role"], "content": m["content"]} for m in messages if m.get("content")]
    trace: list = []
    holder: dict = {"plan": None}
    if client is not None or cfg["provider"] == "anthropic":
        return _chat_anthropic(con, convo, cfg, client, trace, holder)
    return _chat_openai(con, convo, cfg, post or requests.post, trace, holder)


def _chat_anthropic(con, convo, cfg, client, trace, holder) -> dict:
    if client is None:
        import anthropic
        client = anthropic.Anthropic(api_key=cfg["key"], base_url=cfg["base_url"])
    model = (cfg or {}).get("model", "claude-sonnet-5-5")
    for _ in range(MAX_TURNS):
        resp = client.messages.create(model=model, max_tokens=2000, system=SYSTEM, tools=TOOLS, messages=convo)
        convo.append({"role": "assistant", "content": resp.content})
        uses = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
        if not uses:
            text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", None) == "text")
            return {"reply": text.strip(), "trace": trace, "plan": holder["plan"], "model": model}
        convo.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": u.id, "content": _tool_json(con, u.name, dict(u.input or {}), trace, holder)}
            for u in uses]})
    return {"reply": "Sorry, I could not finish that. Please ask again more simply.", "trace": trace,
            "plan": holder["plan"], "model": model}


def _chat_openai(con, convo, cfg, post, trace, holder) -> dict:
    """OpenAI-compatible chat with function calling. Gemini (generativelanguage.googleapis.com/v1beta/openai) is
    used exactly as frontend/lib/llm.ts uses it: low reasoning effort and extra room for its thinking tokens.
    The assistant message is sent back exactly as received, so Gemini's thought signatures on tool calls survive."""
    gemini = "generativelanguage.googleapis.com" in cfg["base_url"]
    msgs = [{"role": "system", "content": SYSTEM}] + convo
    tools = _openai_tools()
    for _ in range(MAX_TURNS):
        body = {"model": cfg["model"], "messages": msgs, "tools": tools, "temperature": 0}
        body.update({"reasoning_effort": cfg["reasoning"], "max_tokens": 2000 + 3000} if gemini else {"max_tokens": 2000})
        r = post(f"{cfg['base_url']}/chat/completions", json=body, timeout=120,
                 headers={"authorization": f"Bearer {cfg['key']}", "content-type": "application/json"})
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400:
            d = data[0] if isinstance(data, list) and data else data
            msg = (d.get("error") or {}).get("message", "") if isinstance(d, dict) else ""
            raise RuntimeError(f"the language model answered {r.status_code}: {msg[:300]}")
        m = data["choices"][0]["message"]
        calls = m.get("tool_calls") or []
        if not calls:
            return {"reply": (m.get("content") or "").strip(), "trace": trace, "plan": holder["plan"],
                    "model": cfg["model"]}
        msgs.append(m)
        for c in calls:
            fn = c.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {}
            msgs.append({"role": "tool", "tool_call_id": c.get("id"), "name": fn.get("name"),
                         "content": _tool_json(con, fn.get("name", ""), args, trace, holder)})
    return {"reply": "Sorry, I could not finish that. Please ask again more simply.", "trace": trace,
            "plan": holder["plan"], "model": cfg["model"]}
