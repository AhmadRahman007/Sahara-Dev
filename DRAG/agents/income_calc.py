"""
income_calc.py  (put in DRAG/agents/)

Shared tax estimate for individual-type taxpayers (salaried, freelancer, sole proprietor, AOP).
Total taxable income = salary + business income + other income. The salary share then decides
which slab table applies (see calculators.individual_tax), so a mixed filer is handled the
same way whichever specialist gets the question.
"""
from __future__ import annotations

from calculators import individual_tax
from schemas import ChatRequest


def estimate_individual_tax(
    req: ChatRequest,
    tax_year: int,
    *,
    require_salary: bool = False,
    extra_caveats: tuple[str, ...] = (),
) -> tuple[list[dict], list[str]]:
    sc = req.salary_context
    amount = sc.amount if sc is not None else None
    has_salary = amount is not None
    if require_salary and not has_salary:
        return [], []

    if sc is not None and amount is not None and sc.basis == "net":
        return [], [
            "The salary on file is net pay (after deductions). Tax must be computed on gross "
            "salary, so no calculation was done. Please provide your gross salary."
        ]

    warnings: list[str] = []
    annual_salary = 0.0
    if sc is not None and amount is not None:
        annual_salary = amount * 12 if sc.period == "monthly" else amount
        if sc.period == "monthly":
            warnings.append(
                f"Annualised as 12 x the monthly gross salary of Rs. {amount:,.0f}. "
                "Bonuses or mid-year changes are not included."
            )

    biz, other = req.business_income_annual, req.other_income_annual
    total = annual_salary + biz + other
    if total <= 0:
        return [], ["No income figures were provided, so no tax estimate was made. "
                    "Add your annual income to get one."]

    r = individual_tax(total, annual_salary, tax_year)
    if not r["ok"]:
        return [], [r["warning"]]

    if has_salary and biz + other == 0:
        warnings.append("Assumed no taxable income other than salary.")
    if biz > 0:
        warnings.append("Business income is treated as taxable profit after allowable expenses, not as turnover.")

    r["label"] = "Estimated annual income tax"
    r["inputs"] = {
        "annual_salary": round(annual_salary),
        "business_income_annual": round(biz),
        "other_income_annual": round(other),
        "tax_year": tax_year,
    }
    r["summary"] = (
        f"Annual taxable income Rs. {total:,.0f}. Annual tax Rs. {r['annual_tax']:,} "
        f"(about Rs. {r['monthly_tax']:,} per month). Effective rate {r['effective_rate_pct']}%, "
        f"marginal rate {r['marginal_rate_pct']:g}%."
    )
    table_word = "salaried" if r["category"] == "salaried" else "non-salaried"
    r["lead"] = (
        f"Estimated income tax for tax year {tax_year}: Rs. {r['annual_tax']:,} a year, about "
        f"Rs. {r['monthly_tax']:,} a month, using the {table_word} slab table in [1]. "
        "The step-by-step working is shown below."
    )
    r["caveats"] = list(r["caveats"]) + list(extra_caveats)
    return [r], warnings
