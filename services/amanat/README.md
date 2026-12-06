# Amanat — savings and investment guide (standalone SAHARA agent)

Amanat brings in Pakistan's published savings rates by itself, explains every option in plain words (what it pays, upside, risks, lock-in, Shariah status, tax), and builds a **personal plan** from what someone earns and can spare. All the numbers come from code. The language model only explains them.

It's SAHARA's fourth assistant: the page is `/dashboard/amanat` in the app (Home → Amanat), and this folder is its
service on port 8005, which the page calls directly (`NEXT_PUBLIC_AMANAT_URL`, like Nisaab). The service also
serves a bare page at http://localhost:8005 for testing without the app. It doesn't change Sahara, Nisaab, Vakil or
the extension, and only reads Laiba's KB over HTTP.

## Run it (Windows)

Amanat lives in `services/amanat` and runs on port **8005**. It uses the **same settings as the rest of SAHARA**,
read from `frontend/.env.local`:
- `SAHARA_LLM_*`: the language model Vakil uses (today Gemini). The chat turns on by itself when these are set.
- `SAHARA_KB_URL`: Laiba's law KB. When `kb_api.py` is running (start-all does that), Amanat uses its TY2027
  calculator for the VPS tax credit and checks tax sections against it.

```powershell
pip install -r services\amanat\requirements.txt
cd services\amanat
python refresh.py --save-raw     # first real scrape (raw copies go to data\raw for fixing parsers)
uvicorn app:app --port 8005      # or .\start.ps1, or start-all.ps1 from the repo root
```
Open the app and choose **Amanat** (or http://localhost:8005 for the bare test page). Without a model set, the plan, today's rates, the scheme check and the offer check
still work; only the chat is off.

## Automatic daily re-check

While Amanat runs, it keeps its data current by itself (`amanat/scheduler.py`):

| Source | How often | How |
|---|---|---|
| National Savings, SBP, banks, PSX, gold | every day at 07:00 | automatic |
| CDA / RDA / LDA housing lists | weekly | automatic (RDA and LDA need Playwright, below) |
| MUFAP (funds, VPS) | weekly | **by hand**: Data sources tab → choose the saved MUFAP page → Import |
| HBL | when HBL publishes a new sheet (quarterly) | **by hand**: download its rate sheet PDF → Data sources tab → Banks covered → Import |
| SECP | – | refuses scripts; not loaded |

- At startup it refreshes any source that's out of date. A source that fails is retried every 3 hours until it succeeds.
- Each refresh compares new rates with the previous live ones and records changes (`rate_changes` table). The chat
  can report them ("what changed?"), and the Data sources tab lists them.
- The chat always gives a rate's date. If a source hasn't been confirmed in more than 2 days, it says the rate may
  have changed since.
- Settings: `AMANAT_REFRESH_HOUR=7` (local time) and `AMANAT_AUTO_REFRESH=0` (to switch it off). "Check all sources now" on
  the Data sources tab, or `python refresh.py`, runs a refresh by hand.

**MUFAP refuses automated requests (HTTP 403)**, and Amanat doesn't try to get around that. Instead, import the
page you open yourself:
1. Open https://www.mufap.com.pk/Industry/IndustryStatDaily?tab=1 in your browser.
2. Press Ctrl+S and save it (`Webpage, Complete`).
3. Run `python refresh.py mufap --mufap-file "C:\Users\<you>\Downloads\<saved page>.html"`.

If no funds are found, select the table, paste it into Excel, save as `.xlsx` and pass that file instead. Until
then, Amanat keeps the 3–4 Dec snapshot, marked as such.

When a site refuses scripts (401/403/429), `refresh.py` prints `[SKIP]` and leaves that source's data as it is
(your MUFAP import is not marked old). National Savings' file API answers 401, so Amanat reads its ordinary
public pages and follows their links to the rate files instead.

Certificates: some `.gov.pk` sites (e.g. savings.gov.pk) send an incomplete certificate chain. With `truststore`
installed (it is in requirements), requests use Windows' certificate store, which completes the chain; certificates
are still verified.

Banks read automatically from their own published sheets: Meezan, Bank AL Habib (and its Islamic sheet),
HabibMetro, ABL Islamic, UBL, MCB, NBP, Bank Alfalah, JS Bank, Soneri and Bank of Khyber. HBL blocks scripts:
import its sheet by hand (Data sources tab, or `python refresh.py banks --bank-file hbl=Rate_Sheet.pdf`). Only
that bank changes, and a refused bank's rows are never marked old by the daily check.

Gold: the 24-karat price per tola from the Sarafa association (gold.pk, then UrduPoint), kept as a market figure.
It is shown on Today's rates and the chat can explain it, but gold is never put in a plan.

Optional:
- RDA and LDA (lda.gop.pk/illegal-schemes) are JavaScript apps. To read them: `pip install playwright` then
  `python -m playwright install chromium`. `$env:AMANAT_LDA_URL` overrides LDA's page.

## What's where

| Part | File | Notes |
|---|---|---|
| Scrapers | `amanat/scrapers/` | `cdns` (National Savings, via its WordPress media API), `sbp` (policy rate, corridor, KIBOR / T-bill / CPI if shown), `mufap` (every fund and VPS sub-fund, plus category medians), `banks` (13 banks; one sheet each, see above), `psx` (KSE-100), `gold` (Sarafa price per tola), `property` (CDA; RDA and LDA with Playwright), `secp` (unauthorised-entities list) |
| Refresh | `refresh.py` | A failed source keeps its last good rows, marked **stale**. A report prints per source. |
| Snapshot | `data/seed.json` (built by `tools/build_seed.py`) | Rates Claude collected on 6 Dec 2026, so the app works before the first scrape. Always shown as "snapshot". |
| Tax rules | `amanat/tax.py` | TY2027: s.151 (NSS 15/30, banks 20/40), s.150/37A (funds), s.63 VPS credit, Behbood/Pensioners'. Each rule carries its section. |
| Planner | `amanat/planner.py` | Rules below. Deterministic. |
| Checks | `amanat/checks.py` | Housing scheme vs authority lists; offer vs fraud red flags and SECP's list. |
| Agent | `amanat/agent.py`, `amanat/config.py` | Vakil's model (Gemini via the OpenAI-compatible endpoint, or Claude) with 8 tools. Facts come only from tools. It presents plan numbers exactly as returned. |
| Server + test page | `app.py`, `web/index.html` (the app's page is `frontend/app/dashboard/amanat`) | SAHARA look. Tabs: Ask Amanat, My plan, Today's rates, Data sources (with a Refresh button). |
| Scheduler | `amanat/scheduler.py` | Daily 07:00 re-check, startup catch-up, 3-hour retries, freshness per source. |
| Tests | `tests/test_amanat.py` | 47 tests: parsers on sample pages, tax maths, planner, checks, agent loop (Claude and Gemini paths), shared config, refresh fallback. `python -m pytest -q` |

## Personal plan rules

1. **Emergency fund first:** 3 months of expenses, or 6 if the person is the only earner or picks low risk. Until it's full, at least half the monthly amount goes to instant-access options (money market fund or NSS savings account). After that, that money moves to the other buckets.
2. **VPS tax credit:** for salaried filers aged 55 or under who pay tax and whose goal is retirement (60% of the rest) or long-term (25%), capped at 20% of taxable salary. Credit = average tax rate × the contribution (s.63).
3. **Goal / horizon:** under 1 year → short-term certificates + money market. 1–3 years → Special Savings or a 1-year certificate (whichever fits the horizon and pays more) + income and money market funds. 3+ years → the best NSS product *for that holding period* + income fund + equity (0 / 20 / 40% for low / medium / high risk; capped at 10% for age 60+). Defence Savings uses its year-by-year schedule, so a 5-year plan doesn't get the 10-year rate.
4. **Shariah only** → Sarwa Islamic schemes, Shariah funds, Islamic banks. **Age 60+, widow, disability** → Behbood. **Govt pensioner** → Pensioners' Benefit.
5. **Projections** use today's rate for National Savings and last year's typical return for funds. There's no projection for equity. Tax is taken off at the filer or non-filer rate. Non-filers see how much more they lose.

## Viva points
- **No invented numbers:** every rate has a source URL and date, stale data is labelled, and the plan is computed by code, which the model can't change.
- **Robust scraping:** keyword anchors instead of CSS selectors, sanity ranges, row-level "keep last good, mark stale", and `--save-raw` for debugging.
- **Safety:** scheme check reports only what the authority's own list says, and "not listed ≠ approved". Offer check flags guaranteed / monthly-percent / referral / crypto pitches, and points to SECP.
- **Limits:** rates change every few weeks, fund returns are past returns, and this isn't licensed financial advice.
