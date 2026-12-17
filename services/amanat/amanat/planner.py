"""Personal savings plan: deterministic rules, no AI.

Given what someone earns and can spare, it splits the monthly amount into buckets,
picks real products from the database for each bucket, and works out the expected
profit after tax, the VPS tax credit and what a non-filer loses. Claude explains this
output and must not change its numbers.

The rules are deliberately simple and conventional (emergency fund first, match lock-in
to when the money is needed, keep stock exposure small unless the person accepts ups and
downs). It is guidance for comparing options, not licensed investment advice."""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

from . import db, tax

GOALS = {
    "emergency": "Build an emergency fund",
    "short": "Need the money within a year",
    "medium": "Need the money in 1-3 years",
    "long": "Grow money over 3+ years",
    "retirement": "Save for retirement",
    "income": "Monthly income from savings",
}


@dataclass
class Profile:
    monthly_income: float                 # take-home pay, Rs
    monthly_spare: float                  # what they can put aside each month, Rs
    savings_now: float = 0.0              # lump sum available today
    monthly_expenses: float | None = None  # defaults to income - spare
    goal: str = "long"
    horizon_years: float | None = None
    risk: str = "medium"                  # low | medium | high
    shariah: bool = False
    filer: bool = True
    age: int = 30
    only_earner: bool = False
    salaried: bool = True
    annual_taxable_salary: float | None = None  # gross taxable salary; estimated if missing
    special: list[str] = field(default_factory=list)  # widow | disabled | pensioner | shuhada_family

    def validate(self) -> list[str]:
        errs = []
        if self.monthly_income <= 0:
            errs.append("monthly_income must be more than 0")
        if self.monthly_spare < 0:
            errs.append("monthly_spare cannot be negative")
        if self.monthly_spare > self.monthly_income:
            errs.append("monthly_spare is more than monthly_income")
        if self.goal not in GOALS:
            errs.append(f"goal must be one of {', '.join(GOALS)}")
        if self.risk not in ("low", "medium", "high"):
            errs.append("risk must be low, medium or high")
        if not (16 <= self.age <= 100):
            errs.append("age must be between 16 and 100")
        return errs


# ---------- product lookup ----------

def _fresh_first(rows):
    return sorted(rows, key=lambda r: (r["stale"], -(r["rate"] or -99)))


def get_option(con, oid: str) -> dict | None:
    r = db.rows(con, "SELECT * FROM options WHERE id = ?", (oid,))
    return r[0] if r else None


def category_examples(con, category: str, shariah: bool, n: int = 3) -> list[dict]:
    sql = "SELECT * FROM options WHERE category = ? AND rate IS NOT NULL"
    params = [category]
    if shariah:
        sql += " AND shariah = 1"
    rows = _fresh_first(db.rows(con, sql, params))
    fresh = [r for r in rows if not r["stale"]]
    return (fresh or rows)[:n]


def benchmark(con, key: str) -> dict | None:
    r = db.rows(con, "SELECT * FROM benchmarks WHERE key = ? ORDER BY stale, scraped_at DESC", (key,))
    return r[0] if r else None


def category_rate(con, category: str, shariah: bool) -> tuple[float | None, str]:
    """Typical (median) 1-year return for a fund category, and where it came from."""
    import statistics
    rows = db.rows(con, "SELECT rate, shariah, stale FROM options WHERE category = ? AND rate IS NOT NULL "
                        "AND source = 'mufap'", (category,))
    fresh = [r for r in rows if not r["stale"]]
    pool = [r["rate"] for r in (fresh or []) if (r["shariah"] or not shariah)]
    if len(pool) >= 5:
        return round(statistics.median(pool), 2), f"median of {len(pool)} funds (MUFAP)"
    b = benchmark(con, f"median_{category}")
    if b:
        return b["value"], b["label"] + f" as of {b['as_of']}" + (" (snapshot)" if b["stale"] else "")
    if pool or rows:
        vals = pool or [r["rate"] for r in rows]
        return round(statistics.median(vals), 2), f"median of {len(vals)} listed funds (top funds only; biased high)"
    return None, "no data"


# ---------- maths ----------

def effective_rate(o: dict, months: int) -> tuple[float, str | None]:
    """Rate for the holding period. Defence Savings pays its headline rate only after 10
    years; for shorter holds use the cumulative schedule."""
    import json
    if o.get("schedule"):
        sched = json.loads(o["schedule"])
        years = max(1, min(len(sched), months // 12))
        cum = sched[years - 1]
        r = round(((1 + cum / 100) ** (1 / years) - 1) * 100, 2)
        return r, f"{cum:g}% total after {years} year{'s' if years > 1 else ''}, about {r}% a year"
    return o["rate"], None


def fv_monthly(monthly: float, annual_rate_pct: float, months: int) -> float:
    i = annual_rate_pct / 100 / 12
    if i == 0:
        return monthly * months
    return monthly * ((1 + i) ** months - 1) / i


def fv_lump(amount: float, annual_rate_pct: float, months: int) -> float:
    return amount * (1 + annual_rate_pct / 100 / 12) ** months


def roundr(x: float) -> int:
    return int(round(x / 100.0) * 100) if x >= 1000 else int(round(x))


# ---------- the plan ----------

def _nss_pick(con, p: Profile, horizon: str, months: int = 60) -> dict | None:
    """Best National Savings product for the horizon, respecting Shariah and eligibility."""
    eligible_bsc = p.age >= 60 or any(s in p.special for s in ("widow", "disabled"))
    if p.shariah:
        ids = {"short": ["cdns:sita-12m", "cdns:sisa"], "medium": ["cdns:sita-36m", "cdns:sita-12m"],
               "long": ["cdns:sita-60m", "cdns:sita-36m"], "income": ["cdns:sita-60m", "cdns:sisa"]}[horizon]
    else:
        ids = {"short": ["cdns:stsc-12m", "cdns:stsc-6m", "cdns:stsc-3m"],
               "medium": (["cdns:bsc"] if eligible_bsc else []) + ["cdns:ssc", "cdns:stsc-12m"],
               "long": (["cdns:bsc"] if eligible_bsc else []) +
                       (["cdns:pba"] if "pensioner" in p.special else []) +
                       (["cdns:sfwa"] if "shuhada_family" in p.special else []) + ["cdns:dsc", "cdns:ric", "cdns:ssc"],
               "income": (["cdns:bsc"] if eligible_bsc else []) +
                         (["cdns:pba"] if "pensioner" in p.special else []) + ["cdns:ric"]}[horizon]
    found = [o for o in (get_option(con, i) for i in ids) if o]
    if horizon in ("long", "medium") and found:
        # only products that fit inside the horizon (DSC can be cashed early, at its schedule rate)
        # Behbood / Pensioners' / Shuhada can be cashed early for a small service charge (1% in year 1
        # falling to nil after 4 years), so they fit any horizon
        early_ok = ("cdns:bsc", "cdns:pba", "cdns:sfwa")
        fits = [o for o in found if o.get("schedule") or o["id"] in early_ok or (o["tenure_months"] or 0) <= months]
        found = sorted(fits or found, key=lambda o: -effective_rate(o, months)[0])
    return found[0] if found else None


def _liquid_pick(con, p: Profile) -> dict:
    """Instant-access home for the emergency fund: money market fund vs NSS savings account."""
    mm_rate, mm_src = category_rate(con, "mf_money_market", p.shariah)
    acct = get_option(con, "cdns:sisa" if p.shariah else "cdns:sa")
    return dict(mm_rate=mm_rate, mm_src=mm_src, account=acct,
                mm_examples=category_examples(con, "mf_money_market", p.shariah))


def _horizon_key(p: Profile) -> str:
    if p.goal in ("emergency", "short", "medium", "long", "income"):
        if p.goal == "long" and p.horizon_years is not None and p.horizon_years < 3:
            return "medium" if p.horizon_years >= 1 else "short"
        return "long" if p.goal == "emergency" else p.goal
    return "long"  # retirement


def build_savings_plan(con, p: Profile) -> dict:
    errs = p.validate()
    if errs:
        return {"ok": False, "errors": errs}
    warnings, facts = [], []
    hk = _horizon_key(p)
    months = int(round((p.horizon_years or {"short": 1, "medium": 2, "long": 5, "income": 5}.get(hk, 5)) * 12))
    months = max(3, min(months, 120))

    expenses = p.monthly_expenses if p.monthly_expenses is not None else max(p.monthly_income - p.monthly_spare, 0)
    ef_months = 6 if (p.only_earner or p.risk == "low") else 3
    ef_target = expenses * ef_months
    ef_gap = max(0.0, ef_target - p.savings_now)
    lump_left = max(0.0, p.savings_now - ef_target)

    spare = p.monthly_spare
    buckets: list[dict] = []

    # 1) emergency fund
    if ef_gap > 0 and spare > 0:
        ef_monthly = min(spare, max(math.ceil(ef_gap / 12), 0.5 * spare))
        if p.goal == "emergency":
            ef_monthly = spare
        fill_months = math.ceil(ef_gap / ef_monthly) if ef_monthly else None
    else:
        ef_monthly, fill_months = 0.0, 0
    liquid = _liquid_pick(con, p)
    if ef_monthly or p.savings_now:
        buckets.append(dict(
            key="emergency", title="Emergency fund (instant access)",
            monthly=ef_monthly, lump=min(p.savings_now, ef_target),
            target=ef_target, months_to_fill=fill_months, ef_months=ef_months,
            why=(f"{ef_months} months of expenses (Rs {roundr(expenses):,}/month) kept where you can withdraw "
                 f"in a day or two, so an emergency never forces you to break a locked investment."),
            vehicle="money market fund" + (" (Shariah)" if p.shariah else "") + " or "
                    + (liquid["account"]["name"] if liquid["account"] else "a savings account"),
            rate=liquid["mm_rate"], rate_source=liquid["mm_src"], tax_key="mf_debt",
            examples=liquid["mm_examples"], alt=liquid["account"]))

    remaining = max(0.0, spare - ef_monthly)

    # 2) VPS for tax saving (salaried filers who pay tax and can lock money till 60)
    taxable = p.annual_taxable_salary
    taxable_estimated = False
    if taxable is None and p.salaried:
        # rough gross-up of take-home; flagged as an estimate
        taxable, taxable_estimated = p.monthly_income * 12 * 1.08, True
    vps = None
    if p.salaried and p.filer and taxable and remaining > 0 and p.age <= 55:
        share = {"retirement": 0.6, "long": 0.25}.get(p.goal, 0.0)
        cap_monthly = 0.20 * taxable / 12
        vps_monthly = min(remaining * share, cap_monthly)
        if vps_monthly >= 500:
            cr = tax.vps_credit(taxable, vps_monthly * 12)
            if cr["credit"] > 0:
                vps_cat = "vps_money_market" if p.risk == "low" else ("vps_equity" if p.risk == "high" and p.age < 45 else "vps_debt")
                vrate, vsrc = category_rate(con, vps_cat, p.shariah)
                vps = dict(key="vps", title="Voluntary Pension Scheme (tax credit)", monthly=vps_monthly,
                           why=(f"Every rupee here up to 20% of your taxable salary earns back your average tax rate "
                                f"({cr['avg_rate']}%) as a tax credit under s.63, about Rs {roundr(cr['credit']):,} "
                                f"a year at this amount. The money is locked until retirement."),
                           vehicle=f"VPS {vps_cat.replace('vps_', '').replace('_', ' ')} sub-fund"
                                   + (" (Shariah)" if p.shariah else ""),
                           rate=vrate, rate_source=vsrc, tax_key="vps", credit=cr,
                           examples=category_examples(con, vps_cat, p.shariah))
                buckets.append(vps)
                remaining -= vps_monthly
    elif p.salaried and not p.filer:
        warnings.append("The VPS tax credit needs you to file a return; as a non-filer you cannot use it.")

    # 3) goal bucket(s)
    eq_share = {"low": 0.0, "medium": 0.20, "high": 0.40}[p.risk] if hk == "long" else (
        0.10 if (hk == "medium" and p.risk == "high") else 0.0)
    if p.age >= 60:
        eq_share = min(eq_share, 0.10)
    nss = _nss_pick(con, p, hk if hk in ("short", "medium", "long", "income") else "long", months)
    splits: list[tuple[str, float]] = []
    if hk == "short":
        splits = [("nss", 0.6), ("mf_money_market", 0.4)]
    elif hk == "medium":
        splits = [("nss", 0.5), ("mf_income", 0.25), ("mf_money_market", 0.25 - eq_share), ("mf_equity", eq_share)]
    elif hk == "income":
        splits = [("nss", 0.7), ("mf_income", 0.3)]
    else:  # long / retirement
        rest = 1 - eq_share
        splits = [("nss", round(rest * 0.6, 2)), ("mf_income", round(rest * 0.4, 2)), ("mf_equity", eq_share)]
    splits = [(k, s) for k, s in splits if s > 0.001]

    later_pool = max(0.0, spare - (vps["monthly"] if vps else 0.0))  # after the emergency fund is full
    for k, s in splits:
        amt_m = remaining * s
        amt_later = later_pool * s
        amt_l = lump_left * s
        if amt_m < 1 and amt_l < 1 and amt_later < 1:
            continue
        if k == "nss":
            if not nss:
                continue
            eff, eff_note = effective_rate(nss, months)
            buckets.append(dict(key="nss", title=nss["name"], monthly=amt_m, monthly_later=amt_later, lump=amt_l, product=nss,
                                why=_nss_why(nss, hk), vehicle=nss["name"], rate=eff,
                                rate_source=f"{nss['provider']}, rate from {nss['as_of']}"
                                            + (f"; held {months // 12} years: {eff_note}" if eff_note else "")
                                            + (" (snapshot)" if nss["stale"] else ""),
                                tax_key=nss["tax_key"], examples=[]))
        else:
            r, src = category_rate(con, k, p.shariah)
            title = {"mf_money_market": "Money market fund", "mf_income": "Income fund",
                     "mf_equity": "Equity (stock) fund"}[k] + (" (Shariah)" if p.shariah else "")
            why = {"mf_money_market": "Low risk, can be cashed in within 1-2 working days, returns follow the policy rate.",
                   "mf_income": "Slightly higher return than money market over a year or more; small ups and downs.",
                   "mf_equity": "Owns shares through a professional manager. Can grow most over 5+ years but can also "
                                "fall a lot in a bad year; only money you will not need soon."}[k]
            buckets.append(dict(key=k, title=title, monthly=amt_m, monthly_later=amt_later, lump=amt_l, why=why, vehicle=title, rate=r,
                                rate_source=src, tax_key={"mf_equity": "mf_equity"}.get(k, "mf_debt"),
                                examples=category_examples(con, k, p.shariah)))

    # 4) projections. Phase 1: while the emergency fund fills; phase 2: the rest of the horizon,
    # when the emergency-fund money moves to the other buckets.
    m1 = min(fill_months or 0, months) if ef_monthly else 0
    m2 = months - m1
    for b in buckets:
        if b["key"] == "emergency":
            b["monthly_later"] = 0
        elif b["key"] == "vps":
            b["monthly_later"] = b["monthly"]
        elif not ef_monthly:
            b["monthly_later"] = b["monthly"]
    # Round each bucket to Rs 100, then give the rounding difference to the largest bucket, so the parts always add
    # up exactly to what the user saves each month (and to the savings they have now).
    for b in buckets:
        b["monthly"] = roundr(b.get("monthly", 0))
        b["monthly_later"] = roundr(b.get("monthly_later", b["monthly"]))
        b["lump"] = roundr(b.get("lump", 0) or 0)
    for field, target in (("monthly", spare if buckets else 0),
                          ("monthly_later", spare if m2 else None),
                          ("lump", p.savings_now)):
        if target is None or not buckets:
            continue
        diff = round(target) - sum(b[field] for b in buckets)
        if diff and abs(diff) <= 100 * len(buckets):
            biggest = max(buckets, key=lambda b: b[field])
            if biggest[field] + diff >= 0:
                biggest[field] += diff
    total_contrib = total_profit_after = 0.0
    for b in buckets:
        t_rate = tax.rate_for(b["tax_key"], p.filer) if b["tax_key"] != "vps" else 0.0
        b["tax_rate"] = t_rate
        b["tax_rule"] = tax.TAX_RULES[b["tax_key"]]["section"]
        contrib = b["monthly"] * m1 + b["monthly_later"] * m2 + b["lump"]
        b["contributed"] = roundr(contrib)
        total_contrib += contrib
        if b["key"] == "mf_equity" or (b["key"] == "vps" and "equity" in b["vehicle"]) or b["rate"] is None:
            b["projection"] = None
            b["projection_note"] = ("No projection: share prices can rise or fall, and last year's return "
                                    f"({b['rate']}%) says little about the next." if b["rate"] is not None
                                    else "No rate data available.")
            continue
        r = b["rate"]
        grow = (1 + r / 100 / 12) ** m2
        value = fv_monthly(b["monthly"], r, m1) * grow + fv_monthly(b["monthly_later"], r, m2) + fv_lump(b["lump"], r, months)
        gross = value - contrib
        after = gross * (1 - t_rate / 100)
        b["projection"] = dict(months=months, profit_before_tax=roundr(gross), tax=roundr(gross - after),
                               profit_after_tax=roundr(after), value_after_tax=roundr(contrib + after))
        if b["key"] in ("nss",):
            b["projection_note"] = "Uses today's rate; National Savings rates are revised every few weeks."
        else:
            b["projection_note"] = "Fund returns are not fixed; this uses last year's typical return."
        total_profit_after += after

    # drop buckets that never receive money within the horizon (e.g. emergency fund takes it all)
    dropped = [b["title"] for b in buckets if b["key"] != "emergency" and b["contributed"] == 0]
    buckets = [b for b in buckets if b["key"] == "emergency" or b["contributed"] > 0]
    if dropped:
        warnings.append("Within this time frame all of your monthly saving goes to the emergency fund; after it is "
                        "full, the money would go to: " + ", ".join(dropped) + ".")

    # 5) filer vs non-filer
    nonfiler_loss = 0.0
    for b in buckets:
        if b.get("projection") and b["tax_key"] in tax.TAX_RULES and b["tax_key"] != "vps":
            r = tax.TAX_RULES[b["tax_key"]]
            diff = r["wht_nonfiler"] - r["wht_filer"]
            nonfiler_loss += b["projection"]["profit_before_tax"] * diff / 100
    if not p.filer and nonfiler_loss > 0:
        warnings.append(f"As a non-filer you lose about Rs {roundr(nonfiler_loss):,} more to tax on this plan over "
                        f"{months} months than a filer would. Filing a return (even a nil return) puts you on the ATL.")

    # 6) warnings
    if p.monthly_spare > 0 and p.monthly_spare / p.monthly_income < 0.05:
        warnings.append("You are saving less than 5% of income; even a small automatic transfer each payday helps.")
    if any(b.get("product", {}).get("id") == "cdns:dsc" for b in buckets):
        warnings.append("Defence Savings Certificates pay their best rate only if held 10 years; the plan uses the "
                        "lower rate for your holding period.")
    if any(b.get("product", {}).get("id") in ("cdns:ric", "cdns:bsc", "cdns:pba", "cdns:sfwa", "cdns:sita-60m") for b in buckets):
        warnings.append("This certificate pays profit out every month; the projection assumes you reinvest it.")
    if any(b.get("product", {}).get("id") in ("cdns:bsc", "cdns:pba", "cdns:sfwa") for b in buckets) and months < 48:
        warnings.append("Cashing in Behbood / Pensioners' / Shuhada certificates before 4 years costs a service "
                        "charge (1% of the amount in year 1, falling to 0.25% in year 4).")
    if any(b["key"] == "vps" for b in buckets):
        warnings.append("VPS money is meant for retirement; withdrawing before then is taxed.")
    if any(b["key"] == "mf_equity" and b["lump"] >= 100000 for b in buckets):
        warnings.append("Move a large lump sum into the equity fund in parts over several months rather than all at once.")
    if any(b["key"] == "mf_equity" for b in buckets):
        warnings.append("Equity funds had a weak year (see the 1-year figures); only put money here you can leave "
                        "for 5+ years.")
    stale = [b["title"] for b in buckets if (b.get("product") or {}).get("stale")]
    if stale:
        warnings.append("Some rates are from the saved snapshot, not today's scrape: " + ", ".join(stale) + ".")
    if taxable_estimated and vps:
        warnings.append("Your taxable salary was estimated from take-home pay; enter your gross salary for an exact "
                        "tax credit.")
    if p.special and "pensioner" in p.special and not any((b.get("product") or {}).get("id") == "cdns:pba" for b in buckets):
        warnings.append("Pensioners' Benefit Account is only for government / armed forces pensioners.")

    policy = benchmark(con, "policy_rate")
    return dict(
        ok=True, profile=asdict(p), horizon_months=months, horizon=hk, goal=GOALS[p.goal],
        emergency=dict(target=roundr(ef_target), months_of_expenses=ef_months, gap=roundr(ef_gap),
                       monthly_expenses=roundr(expenses)),
        buckets=buckets,
        phases=dict(months_until_emergency_fund_full=m1 if ef_monthly else 0, months_after=m2),
        totals=dict(monthly=roundr(sum(b["monthly"] for b in buckets)), contributed=roundr(total_contrib),
                    profit_after_tax_fixed_parts=roundr(total_profit_after)),
        vps_credit=(vps or {}).get("credit"),
        nonfiler_extra_tax=roundr(nonfiler_loss),
        policy_rate=policy["value"] if policy else None,
        warnings=warnings,
        disclaimer=("Amanat compares options using published rates. It is not a licensed financial adviser; "
                    "rates change and fund returns are not guaranteed."),
        slabs_source=tax.SLABS_SOURCE,
    )


def _nss_why(o: dict, hk: str) -> str:
    base = f"Government-backed (no risk of losing capital), {o['rate']}% a year"
    if o.get("payout"):
        base += f", profit paid {o['payout']}"
    if o["id"] == "cdns:dsc":
        return base + ". Best if you can leave it for many years."
    if o["id"] in ("cdns:bsc", "cdns:pba", "cdns:sfwa"):
        return base + f". Only for: {o.get('eligibility')}."
    if hk == "short":
        return base + ". Matures when you need the money."
    return base + "."
