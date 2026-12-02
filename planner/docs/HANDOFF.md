# SAHARA tax planner: handoff (25 Nov 2026)

Paste this into a new chat to continue.

## Who and what
- **Ahmed Rehman**, BS AI final year, COMSATS Islamabad.
- **FYP:** SAHARA Tax AI, a Pakistani tax assistant for **salaried people and small business owners only (no freelancers)**.
- **Final evaluation:** about **7 December 2026**.
- **How Ahmed likes to work:**
  - short answers when we're only discussing;
  - build only on "go";
  - one simple step at a time, because long multi-step messages confuse him;
  - be honest about results.

## Repo and branches
- **GitHub:** `AhmadRahman007/Sahara-Dev`.
- **Working branch:** `Ahmed-Rehman-Rebuild`, the clean rebuild with login/signup, the three-assistant home, the document reader, and now `planner/`.
- **On Ahmed's laptop:** `D:\sahara-tax-ai`, with two remotes: `origin` = Laiba's repo, `dev` = Sahara-Dev. Push the rebuild branch to `dev`.
- **Other branches:**
  - `Ahmed-Rehman-Prototype`: the old app plus the IRIS extension v1.0.0. Unpushed; Ahmed said no to pushing it.
  - `laiba-kb`: Laiba's work only.
  - **Never push to `Final60Percent` or `main`. Never force-push. Ask before every push.**
- **Laptop leftovers:** untracked `DRAG/` and `training/retriever/` are leftovers; don't delete them. The Final60Percent local changes are stashed (`stash@{0}`).
- **Not yet on GitHub (25 Nov):**
  - the planner commits (`a60e995`, `f111384` and the one adding this file);
  - uncommitted edits to `training/documents/score.py` and `eval_real.py` (a field can list several right answers).

## The three assistants (product)
- **Sahara:** tax questions, explains why, document upload dashboard, Urdu/English voice. A monthly sales-tax mode for business via WhatsApp, with the draft sent to the IRIS extension.
- **Nisaab:** bank statements, balancing the wealth statement; sends results to Sahara.
- **Vakil:** reads any uploaded document, answers tax law questions, tax-saving strategies. **The planner lives here.**

## Decisions so far
1. **IRIS autofill extension:** done as proof of concept; leave it for now.
2. **Document extraction:**
   - Our DistilBERT field tagger scored 89% on synthetic tests but **27% on 18 real documents**, mainly because a third of the values were lost by Tesseract OCR and the real layouts differ from ours.
   - **Decision:** use a pretrained, self-hosted AI model for extraction. Proposed: **Qwen3-VL-8B** (4B as fallback), reading the page image and returning our fields as JSON.
   - The app flow, the `/fields` server and `eval_real.py` stay.
   - Not started yet. Details in the project doc `claude/m1-decision-2026-11-24.md`.
3. **The model trained from scratch: the RL tax planner (this work).**

## The planner: what it is
A standalone module in Vakil. It doesn't depend on Sahara, Nisaab or document reading.

- **Input:** the user enters a profile: salaried or sole proprietor, income, cash, VPS so far, a planned donation, Zakat dates, one PSX share lot, one open plot, upcoming big expenses, ATL status.
- **Output:** a 5-year plan of monthly decisions, tax saved compared with doing nothing, cash left, and the law section behind each action.

**Three parts:**
1. **Calculator** (done): exact tax for one tax year with line-by-line law references. **The source of truth**: every figure shown to the user comes from it, never from the neural network.
2. **PPO agent, trained from scratch (the engine):**
   - monthly decisions over 5 years (60 steps);
   - continuous amounts;
   - random income, share and plot price paths, and random expense shocks.
   - At this size exhaustive search is impossible, which is why RL is justified.
   - Every action it proposes is validated and priced by the calculator. If an action is invalid, fall back to the best simple rule.
3. **Exact solver (validation only):** on small cut-down versions (few steps, coarse choices, small scenario trees, solved by enumeration or backward induction) it gives the true optimum, to prove PPO learns real strategy.

**The 5 decisions:**
1. VPS contribution (s.63)
2. Zakat payment timing (s.60, only between dates the user approves; never delays an obligation)
3. Donation timing (s.61, one approved non-associate recipient, fixed total, deadline)
4. PSX share sale timing (s.37A, one ATL lot)
5. Open plot sale timing (s.37(1A), bought by 30 Jun 2024, ATL)

Health insurance is excluded (s.62A was omitted in 2022).

**Law changes:**
- Only this year's actions use enacted law. Future years are labelled "projected, assuming unchanged law", and the plan is redone each year (receding horizon).
- Each law version is a data file (`rules/TY<year>.json`).
- Train with **domain randomisation** of tax parameters (rates and caps visible in the agent's input) so rate changes don't need retraining. Test on past laws it never saw (e.g. TY2026, where salary 3.2m gives 346,000 instead of TY2027's 316,000).

**Evaluation (lessons from the extraction failure):**
- **Baselines:** do nothing; greedy "max every deduction"; a rule of thumb fixed before testing; the exact optimum on small cases.
- **Three frozen test sets:**
  - an untouched set from the same distribution as training;
  - a shifted set from a separate specification (other income ranges, near slab edges, tight cash);
  - 6–8 realistic profiles written by a person before seeing outputs.
- **5 seeds:** mean ± SD, a paired bootstrap 95% CI against the strongest baseline, and report every run.
- **Pass bars, set before training:**
  - zero invalid actions;
  - no more cash shortfalls than the best baseline;
  - saving at least Rs 5,000 per profile over the horizon versus the best baseline;
  - regret under 5% of the exact optimum where it can be computed.
- **Audit decisions directly:** two otherwise identical profiles, one with a school fee due, must get different advice.
- **The known risk:** PPO may beat a good simple rule only by a little. Run a pilot early. If its edge is small, make the scenarios harder and more realistic (uncertainty, tight cash, two assets near thresholds); don't tune until a number looks good.

## Files (branch `Ahmed-Rehman-Rebuild`)
```
planner/
  README.md
  conftest.py
  rules/TY2027.json            the law as data: slabs, caps, CGT schedules, s.236C 2.75%
  sahara_planner/calculator.py compute_year(YearInput) -> YearResult with lines + refs; raises Unsupported(reason)
  tests/test_calculator.py     40 tests: 24 hand-worked cases + slab edges + refusals (all pass)
  docs/rules_sheet.md          every rule, its source, ✅/⚠️ status
  docs/HANDOFF.md              this file
```
Run the tests: `python -m pytest planner/tests` from the repo root.

**Calculator details:**
- `YearInput(tax_year, kind="salaried"|"business", income, zakat, vps, donation, shares=AssetSale, plot=AssetSale)`
- `AssetSale(acquired, sold, gain, consideration, atl, kind="shares"|"open_plot")`
- **Order of calculation:**
  1. taxable = income − Zakat;
  2. A = slab tax;
  3. credits = (A/B) × min(VPS, 20% B) and (A/B) × min(donation, 30% B), capped at A;
  4. shares and plot are separate blocks: gain × rate by holding band;
  5. plot advance tax of 2.75% of the sale price is adjustable, so `payable_at_filing = total − advance` (negative = refund).
- **It refuses:** freelancers; non-salaried income above Rs 10m (surcharge); non-ATL sellers; shares bought before July 2022; losses; houses and flats; a plot bought and sold in the same tax year; a sale outside the tax year; a missing rules file.

**Verified TY2027 rules** (1 Jul 2026 – 30 Jun 2027, Finance Act 2026; checked against KPMG, PwC, the NCCPL notice and FBR summaries, not the Gazette text):
- **Salaried:**

  | Taxable income | Tax |
  |---|---|
  | up to 600k | 0 |
  | 600k – 1.2m | 1% |
  | 1.2m – 2.2m | 6,000 + 11% |
  | 2.2m – 3.2m | 116,000 + 20% |
  | 3.2m – 4.1m | 316,000 + 25% |
  | 4.1m – 5.6m | 541,000 + 29% |
  | 5.6m – 7m | 976,000 + 32% |
  | above 7m | 1,424,000 + 35% |

  No salaried surcharge.
- **Business (unchanged):**

  | Taxable income | Tax |
  |---|---|
  | up to 600k | 0 |
  | 600k – 1.2m | 15% |
  | 1.2m – 1.6m | 90,000 + 20% |
  | 1.6m – 3.2m | 170,000 + 30% |
  | 3.2m – 5.6m | 650,000 + 40% |
  | above 5.6m | 1,610,000 + 45% |

- **Shares bought 1 Jul 2022 – 30 Jun 2024:** 15 / 12.5 / 10 / 7.5 / 5 / 2.5 / 0% for "up to 1 year", ">1 to 2", ... ">6 years". Exactly n years falls in band n. **Bought from 1 Jul 2024:** a flat 15% (ATL).
- **Open plot bought up to 30 Jun 2024:** the same 15 → 0% schedule (0 after 6 years). **From 1 Jul 2024:** a flat 15%.
- **Still open:** s.60 Zakat (assumed unchanged); s.4(3) credit cap; day counting for shares (trade date vs settlement); checking against the Gazette text.

## Next steps, in order
1. **Simulation environment** (`planner/sahara_planner/sim.py`, Gymnasium): monthly steps over 5 tax years.
   - **State:** month, cash, income so far this year, VPS paid this year, donation remaining and its deadline, Zakat window, share lot (held, months held, price), plot (held, months held, price), upcoming known expenses, the tax parameters.
   - **Actions:** VPS amount, pay donation instalment, pay Zakat now or wait, sell shares now or wait, sell plot now or wait. Use masked or discretised actions; mask anything unaffordable or invalid.
   - **Cash ledger:** salary or business income monthly; tax settled at year end via the calculator; sale proceeds; advance tax at a plot sale; locked VPS money.
   - **Reward:** tax saved minus a penalty for cash shortfalls. Keep raw tax, penalty and end cash as separate outputs.
   - **Profile generator** for salaried and sole-proprietor profiles, plus random shocks.
2. **Baselines** plus the **exact solver** on small versions; hand-check one 3-year case and one infeasible case.
3. **PPO pilot** (MaskablePPO from sb3-contrib, small MLP, CPU). Check its reward recomputed independently, and its action traces.
4. **Domain randomisation of tax parameters;** test on TY2026.
5. **5 seeds,** frozen test sets, paired comparisons and report.
6. **FastAPI `services/planner`** with `POST /plan` (port 8002), returning yearly decisions, tax breakdowns, cash, refs, rule version, projection flags and unsupported reasons. Then a "Plan my taxes" page under Vakil in the Next.js app.
7. **Demo:** a person with an old share lot, a plot near its 6-year mark and a big bill. Change the bill and show the plan change, with the full ledger and the comparison against the exact optimum.

## Standing rules
- Don't commit secrets or `.env` files; remove personal data from fixtures.
- Real third-party documents (`test_real.jsonl`) stay out of git and are for evaluation only.
- The extension never clicks Save, Submit, Start Return Filling or Pay.
- Next.js 16 in `frontend/` is not the Next.js you know: read `node_modules/next/dist/docs` before writing Next code.
