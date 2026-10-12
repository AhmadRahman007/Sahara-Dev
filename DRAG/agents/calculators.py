"""
calculators.py  (put in DRAG/agents/)

Deterministic tax arithmetic. The LLM never does the maths: it only explains these results.

Slab tables are validated on import: every row's fixed amount must equal the tax
accumulated through the previous rows. That catches OCR digit errors in any table.

Scope right now: slab tax on ANNUAL TAXABLE INCOME for individuals/AOPs.
Not modelled yet: surcharge, tax credits/rebates, deductions, companies, special regimes.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

GENERAL_CAVEAT = "Slab tax only: surcharge, tax credits, rebates and deductions are not applied."

# An individual is taxed on the salaried table when salary is at least this share of
# taxable income. CONFIRM the exact wording in the Ordinance definition of "salaried
# individual": the CSV note says "more than 75%". Flip SALARIED_SHARE_INCLUSIVE if needed.
SALARIED_SHARE_THRESHOLD = Decimal("0.75")
SALARIED_SHARE_INCLUSIVE = True


def _d(x) -> Decimal:
    return Decimal(str(x))


def _rupees(x: Decimal) -> int:
    return int(x.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Slab:
    above: int            # row applies when taxable income EXCEEDS this amount
    fixed: int            # fixed rupee amount for this row
    rate_pct: float       # % of the amount exceeding `above`


@dataclass(frozen=True)
class SlabTable:
    name: str
    effective_tax_year: int
    slabs: tuple[Slab, ...]          # first row must be Slab(0, 0, 0): "does not exceed first threshold"
    source: dict
    needs_verification: bool = False
    assumptions: tuple[str, ...] = ()    # surfaced to the user as warnings
    caveats: tuple[str, ...] = ()        # known things this table does not model

    def validate(self) -> list[str]:
        problems: list[str] = []
        s = self.slabs
        if not s or s[0].above != 0 or s[0].fixed != 0:
            problems.append("first row must be above=0, fixed=0")
            return problems
        for prev, cur in zip(s, s[1:]):
            if cur.above <= prev.above:
                problems.append(f"thresholds not increasing at {cur.above:,}")
                continue
            expected = _rupees(_d(prev.fixed) + (_d(cur.above) - _d(prev.above)) * _d(prev.rate_pct) / 100)
            if expected != cur.fixed:
                problems.append(
                    f"row above Rs. {cur.above:,}: fixed amount is {cur.fixed:,} but previous rows imply {expected:,}"
                )
        return problems


def compute_slab_tax(taxable_income, table: SlabTable) -> dict:
    income = _d(taxable_income)
    if income < 0:
        raise ValueError("taxable income cannot be negative")

    slab = table.slabs[0]
    for s in table.slabs[1:]:
        if income > s.above:          # "exceeds" means strictly greater
            slab = s
    first = slab is table.slabs[0]

    excess = Decimal(0) if first else income - _d(slab.above)
    tax = _rupees(_d(slab.fixed) + excess * _d(slab.rate_pct) / 100)

    steps = [f"Taxable income: Rs. {income:,.0f}"]
    if first:
        steps.append(f"Income does not exceed Rs. {table.slabs[1].above:,}, so tax is Rs. 0")
    else:
        steps.append(f"Band: taxable income exceeds Rs. {slab.above:,}")
        steps.append(
            f"Tax = Rs. {slab.fixed:,} + {slab.rate_pct:g}% of Rs. {excess:,.0f} = Rs. {tax:,}"
        )

    return {
        "table_name": table.name,
        "taxable_income": int(income),
        "annual_tax": tax,
        "monthly_tax": _rupees(_d(tax) / 12),
        "effective_rate_pct": round(float(_d(tax) / income * 100), 2) if income > 0 else 0.0,
        "marginal_rate_pct": slab.rate_pct,
        "band_above": slab.above,
        "steps": steps,
        "source": table.source,
        "needs_verification": table.needs_verification,
        "assumptions": list(table.assumptions),
        "caveats": [GENERAL_CAVEAT, *table.caveats],
    }


# ----------------------------------------------------------------------------
# Registered tables (match processed/tables/first_schedule_*.csv; reconciled on import)
# ----------------------------------------------------------------------------
SALARIED_FA2026 = SlabTable(
    name="Salaried individuals (First Schedule, Part I, Division I, clause 2, as substituted by Finance Act 2026)",
    effective_tax_year=2027,
    slabs=(
        Slab(0, 0, 0),
        Slab(600_000, 0, 1),
        Slab(1_200_000, 6_000, 11),
        Slab(2_200_000, 116_000, 20),
        Slab(3_200_000, 316_000, 25),
        Slab(4_100_000, 541_000, 29),
        Slab(5_600_000, 976_000, 32),
        Slab(7_000_000, 1_424_000, 35),
    ),
    source={
        "chunk_id": "finance_act:5(44)(a):66",
        "source_document": "Finance Act 2026",
        "section_id": "5(44)(a)",
        "table_file": "processed/tables/first_schedule_salaried.csv",
    },
    assumptions=(
        "Treated as applying from tax year 2027, assuming the Act takes effect on 1 July 2026. "
        "Not yet confirmed against the Act's commencement clause.",
    ),
)
SALARIED_FA2025 = SlabTable(
    name="Salaried individuals (First Schedule, Part I, Division I, clause 2, Finance Act 2025)",
    effective_tax_year=2026,
    slabs=(
        Slab(0, 0, 0),
        Slab(600_000, 0, 1),
        Slab(1_200_000, 6_000, 11),
        Slab(2_200_000, 116_000, 23),
        Slab(3_200_000, 346_000, 30),
        Slab(4_100_000, 616_000, 35),
    ),
    source={"source_document": "Income Tax Ordinance 2001, First Schedule (Finance Act 2025)"},
    caveats=("Surcharge of 9% on taxable income above Rs. 10 million is not modelled.",),
)

NONSALARIED_FA2025 = SlabTable(
    name="Non-salaried individuals and AOPs (First Schedule, Part I, Division I, Finance Act 2025, still in force)",
    effective_tax_year=2026,
    slabs=(
        Slab(0, 0, 0),
        Slab(600_000, 0, 15),
        Slab(1_200_000, 90_000, 20),
        Slab(1_600_000, 170_000, 30),
        Slab(3_200_000, 650_000, 40),
        Slab(5_600_000, 1_610_000, 45),
    ),
    source={
        "source_document": "Income Tax Ordinance 2001, First Schedule (Finance Act 2025)",
        "table_file": "processed/tables/first_schedule_non_salaried_aop.csv",
    },
    assumptions=(
        "Treated as in force from tax year 2026 (Finance Act 2025) and unchanged by Finance Act 2026.",
    ),
    caveats=("In the top band, professional firms pay 40% instead of 45%. Not modelled.",),
)

TABLES: dict[str, list[SlabTable]] = {
    "salaried": [SALARIED_FA2025, SALARIED_FA2026],
    "non_salaried_aop": [NONSALARIED_FA2025],
}


def _check_registry() -> None:
    for cat, tables in TABLES.items():
        for t in tables:
            problems = t.validate()
            if problems:
                raise ValueError(f"slab table '{t.name}' ({cat}) failed validation: {problems}")


_check_registry()


def get_table(category: str, tax_year: int) -> SlabTable | None:
    eligible = [t for t in TABLES.get(category, []) if t.effective_tax_year <= tax_year]
    return max(eligible, key=lambda t: t.effective_tax_year) if eligible else None


def _tax_with(category: str, income, tax_year: int) -> dict:
    table = get_table(category, tax_year)
    if table is None:
        return {"ok": False, "category": category,
                "warning": f"No {category.replace('_', '-')} slab table is loaded for tax year {tax_year}."}
    out = compute_slab_tax(income, table)
    out["ok"] = True
    out["category"] = category
    return out


def salaried_tax(annual_taxable_income, tax_year: int) -> dict:
    return _tax_with("salaried", annual_taxable_income, tax_year)


def non_salaried_tax(annual_taxable_income, tax_year: int) -> dict:
    return _tax_with("non_salaried_aop", annual_taxable_income, tax_year)


def is_salaried_individual(salary_income, total_taxable_income) -> tuple[bool, Decimal]:
    """Returns (is_salaried, salary_share). Salary share is 1 when there is no taxable income."""
    total, sal = _d(total_taxable_income), _d(salary_income)
    if total <= 0:
        return True, Decimal(1)
    share = sal / total
    ok = share >= SALARIED_SHARE_THRESHOLD if SALARIED_SHARE_INCLUSIVE else share > SALARIED_SHARE_THRESHOLD
    return ok, share


def individual_tax(total_taxable_income, salary_income, tax_year: int) -> dict:
    """Picks the salaried or non-salaried table from the salary share, then computes tax."""
    if _d(total_taxable_income) < 0 or _d(salary_income) < 0:
        raise ValueError("incomes cannot be negative")
    salaried, share = is_salaried_individual(salary_income, total_taxable_income)
    category = "salaried" if salaried else "non_salaried_aop"
    out = _tax_with(category, total_taxable_income, tax_year)
    out["salary_share_pct"] = round(float(share * 100), 1)
    if out["ok"]:
        word = "at least" if SALARIED_SHARE_INCLUSIVE else "more than"
        pct = f"{float(SALARIED_SHARE_THRESHOLD * 100):g}"
        reason = (f"Salary is {out['salary_share_pct']}% of taxable income, "
                  + (f"{word} {pct}%, so the salaried table applies"
                     if salaried else
                     f"below {pct}%, so the non-salaried table applies"))
        out["steps"].insert(0, reason)
    return out
