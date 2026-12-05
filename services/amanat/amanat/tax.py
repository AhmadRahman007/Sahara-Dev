"""Tax treatment of each kind of saving, tax year 2027 (1 Jul 2026 - 30 Jun 2027),
Income Tax Ordinance 2001 as amended by the Finance Act 2026.

Every rule carries its section so Claude can cite it, and `kb_check()` looks the section
up in Laiba's SAHARA knowledge base (kb_api.py over HTTP) when it is running. Rules marked
needs_verification=True came from secondary sources and must be checked before relying
on them.

The salaried slab table is used only to estimate the VPS tax credit. When Laiba's KB
(kb_api.py) is running, its /calculate (slabs from sahara.db) is used instead."""
from __future__ import annotations


TAX_YEAR = "2027 (1 Jul 2026 - 30 Jun 2027)"

TAX_RULES: dict[str, dict] = {
    "nss_profit": dict(
        label="National Savings profit",
        section="s.151(1)(a), s.7B; Division IA, Part III, First Schedule",
        wht_filer=15.0, wht_nonfiler=30.0, final=True,
        summary=("CDNS deducts 15% tax from each profit payment if you are on the Active Taxpayers List (ATL), "
                 "30% if you are not. For individuals this is the final tax on profit on debt up to Rs 5 million "
                 "a year (above that, normal rates apply). For Muslims, CDNS also deducts 2.5% Zakat once a year "
                 "unless you submit a Zakat exemption declaration (CZ-50)."),
        needs_verification=False),
    "nss_bsc_pba": dict(
        label="Behbood Savings Certificate / Pensioners' Benefit Account profit",
        section="s.7B / Division IIIA, Part I, First Schedule; FBR Circular 06 of 2017",
        wht_filer=0.0, wht_nonfiler=0.0, final=False, est_rate=10.0,
        summary=("CDNS does not deduct withholding tax on Behbood and Pensioners' Benefit profit, and these "
                 "schemes are exempt from Zakat. The FBR's 2017 circular said this profit is still taxable at up "
                 "to 10% when you file. Amanat assumes 10% to be safe; ask Vakil for the current position."),
        needs_verification=True),
    "nss_sfwa": dict(
        label="Shuhada Family Welfare Account profit",
        section="s.151(1)(a) (exemption status to be confirmed)",
        wht_filer=15.0, wht_nonfiler=30.0, final=True,
        summary=("Amanat applies the normal National Savings rate (15% filer / 30% non-filer) because it could "
                 "not confirm whether this account has a special exemption. Ask Vakil or CDNS."),
        needs_verification=True),
    "bank_profit": dict(
        label="Bank deposit profit",
        section="s.151(1)(b), s.7B; Division IA, Part III, First Schedule",
        wht_filer=20.0, wht_nonfiler=40.0, final=True,
        summary=("Banks deduct 20% from profit on deposits if you are on the ATL, 40% if not. For individuals "
                 "this is final tax on profit up to Rs 5 million a year. Islamic bank profit is taxed the same way. "
                 "Banks also deduct 2.5% Zakat on savings accounts of Muslims on 1 Ramadan unless a CZ-50 "
                 "declaration is filed."),
        needs_verification=False),
    "mf_debt": dict(
        label="Money market / income fund returns",
        section="s.150 (dividends), s.37A (capital gains); Part I Division III and VII, First Schedule",
        wht_filer=25.0, wht_nonfiler=50.0, final=True, cgt_filer=15.0,
        summary=("If you take dividends (the 'daily dividend' / income plans), the fund deducts 25% (filer) or 50% "
                 "(non-filer) because most of a debt fund's income is profit on debt. If you hold growth units "
                 "and redeem them, the gain is taxed at 15% under s.37A. Amanat uses the 25% figure so the "
                 "estimate is on the safe side."),
        needs_verification=False),
    "mf_equity": dict(
        label="Equity fund returns",
        section="s.150 (dividends), s.37A (capital gains)",
        wht_filer=15.0, wht_nonfiler=30.0, final=True, cgt_filer=15.0,
        summary=("Dividends are taxed at 15% (filer) / 30% (non-filer). Gains on redemption are taxed at 15% "
                 "for individuals, whatever the holding period. Losses are not taxed."),
        needs_verification=False),
    "mf_mixed": dict(
        label="Balanced / asset-allocation fund returns",
        section="s.150, s.37A",
        wht_filer=25.0, wht_nonfiler=50.0, final=True, cgt_filer=15.0,
        summary=("Dividends are split: the part earned from shares is taxed at 15%, the part from debt at 25% "
                 "(filer rates). Redemption gains are taxed at 15%."),
        needs_verification=False),
    "vps": dict(
        label="Voluntary Pension Scheme (VPS)",
        section="s.63; Voluntary Pension System Rules 2005",
        wht_filer=0.0, wht_nonfiler=0.0, final=False,
        summary=("Contributions earn a tax CREDIT: your average tax rate x the lower of (what you put in) and "
                 "(20% of your taxable income). Growth inside the pension fund is not taxed while it stays there. "
                 "Money is meant to stay until retirement (60 or later); taking it out early is taxed. Moving "
                 "money from another pension scheme does not earn the credit."),
        needs_verification=False),
}

# Salaried slabs, tax year 2027, as reported after the Finance Act 2026 (no surcharge on
# salaried individuals). Replace with the SAHARA calculator when available.
SALARY_SLABS_TY2027 = [
    (600_000, 0.00, 0),
    (1_200_000, 0.01, 0),
    (2_200_000, 0.11, 6_000),
    (3_200_000, 0.20, 116_000),
    (4_100_000, 0.25, 316_000),
    (5_600_000, 0.29, 541_000),
    (7_000_000, 0.32, 976_000),
    (float("inf"), 0.35, 1_424_000),
]
SLABS_SOURCE = ("Tax credit uses SAHARA's KB calculator when it is running; otherwise built-in TY2027 slabs "
                "as reported after the Finance Act 2026.")


def _builtin_salary_tax(taxable: float) -> float:
    lower = 0
    for upper, rate, fixed in SALARY_SLABS_TY2027:
        if taxable <= upper:
            return round(fixed + (taxable - lower) * rate if rate else 0.0, 2)
        lower = upper
    return 0.0


def _kb_calculate(taxable_annual: float) -> dict | None:
    """SAHARA's own TY2027 calculator: Laiba's KB (kb_api.py) POST /calculate, slabs read from sahara.db."""
    import requests
    from . import config
    try:
        r = requests.post(f"{config.kb_url()}/calculate", timeout=5,
                          json={"tax_year": 2027, "taxable_income": float(taxable_annual), "taxpayer": "salaried"})
        if r.status_code == 200:
            return r.json()
    except requests.RequestException:
        pass
    return None


def salary_tax(taxable_annual: float) -> tuple[float, str]:
    """Returns (tax, which calculator was used). Uses SAHARA's KB calculator when kb_api is running."""
    out = _kb_calculate(taxable_annual)
    if out and out.get("total") is not None:
        src = (out.get("sources") or {}).get("slab", "")
        return float(out["total"]), "SAHARA law KB calculator (sahara.db, TY2027 salaried slabs" + (f", {src}" if src else "") + ")"
    return _builtin_salary_tax(taxable_annual), "Amanat built-in TY2027 slabs (KB not running)"


def vps_credit(taxable_annual: float, contribution_annual: float) -> dict:
    """s.63: credit = (tax / taxable income) x min(contribution, 20% of taxable income)."""
    tax, calc = salary_tax(taxable_annual)
    if taxable_annual <= 0 or tax <= 0:
        return dict(credit=0.0, avg_rate=0.0, eligible_amount=0.0, cap=0.0, tax=tax, calculator=calc,
                    note="No tax payable on this income, so the VPS credit is zero.")
    avg = tax / taxable_annual
    cap = 0.20 * taxable_annual
    eligible = min(contribution_annual, cap)
    return dict(credit=round(avg * eligible, 0), avg_rate=round(avg * 100, 2), eligible_amount=round(eligible, 0),
                cap=round(cap, 0), tax=round(tax, 0), calculator=calc, note=None)


def rate_for(tax_key: str, filer: bool) -> float:
    r = TAX_RULES[tax_key]
    if "est_rate" in r:
        return r["est_rate"]
    return r["wht_filer"] if filer else r["wht_nonfiler"]


def kb_check(section: str, query: str | None = None) -> dict:
    """Look the section up in Laiba's KB (GET /retrieve, read-only). Returns the top provisions it finds."""
    import requests
    from . import config
    q = query or section
    try:
        r = requests.get(f"{config.kb_url()}/retrieve", params={"q": q, "k": 3, "tax_year": 2027}, timeout=8)
        if r.status_code != 200:
            return dict(found=False, reason=f"KB answered {r.status_code}")
        j = r.json()
        hits = [dict(prov_id=h.get("prov_id"), heading=h.get("heading"), snippet=(h.get("snippet") or "")[:400],
                     needs_verification=h.get("needs_verification"), amendments=h.get("amendments"))
                for h in j.get("hits", [])]
        return dict(found=bool(hits), grounded=j.get("grounded"), tax_year=j.get("tax_year"), provisions=hits)
    except requests.RequestException:
        return dict(found=False, reason=f"SAHARA law KB is not running at {config.kb_url()} (start kb_api.py).")
