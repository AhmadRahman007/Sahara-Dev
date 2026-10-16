"""
salaried_agent.py  (put in DRAG/agents/)

Specialist for salaried individuals.

Try it without a server (Ollama must be running for search embeddings; no answer model is built in):
  python salaried_agent.py "How much tax do I pay on my salary?" --salary 200000
  python salaried_agent.py "What is the slab for 2.4 million a year?" --salary 2400000 --period annual
  python salaried_agent.py "Do I get a tax credit for donations?"
"""
from __future__ import annotations

import argparse
import json

from base_agent import BaseAgent
from income_calc import estimate_individual_tax
from schemas import ChatRequest, Profile, SalaryContext


class SalariedAgent(BaseAgent):
    name = "salaried"
    income_types = ["has_salary_income"]
    entity_type = "individual"

    system_prompt = (
        "You are helping a salaried individual. Salary income is taxed on the salaried slab table "
        "when salary is a large enough share of total taxable income, otherwise the non-salaried "
        "table applies. When VERIFIED CALCULATIONS are provided, explain them step by step in plain "
        "language and state which table was used and why."
    )

    expansions = [
        (["donation", "donate", "charit"],
         "tax credit for charitable donations to approved non-profit organisation"),
        (["slab", "tax rate", "rates", "how much tax", "calculate", "my tax", "pay on"],
         "taxable income does not exceed Rs. 600,000 rate of tax Table salaried individual "
         "First Schedule Division I"),
        (["withhold", "deduct", "employer", "monthly tax", "149"],
         "withholding tax on salary employer shall deduct tax from salary"),
        (["exempt", "allowance", "medical", "credit", "rebate", "teacher", "zakat"],
         "tax credit rebate exemption salaried individual allowance"),
    ]

    calc_keywords = ["how much", "calculate", "tax on", "pay", "owe", "deduct", "withh",
                     "slab", "my tax", "liability", "monthly tax", "tax for"]

    def run_calculators(self, req: ChatRequest, tax_year: int):
        if not self.wants_calculation(req.question):
            return [], []
        return estimate_individual_tax(req, tax_year, require_salary=True)


def _main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--salary", type=float, help="gross salary amount")
    ap.add_argument("--period", choices=["monthly", "annual"], default="monthly")
    ap.add_argument("--basis", choices=["gross", "net"], default="gross")
    ap.add_argument("--other", type=float, default=0, help="other taxable income per year")
    ap.add_argument("--tax-year", type=int)
    args = ap.parse_args()

    req = ChatRequest(
        question=args.question,
        profile=Profile(filer_types=["salaried"], tax_year=args.tax_year, entity_type="individual"),
        salary_context=SalaryContext(amount=args.salary, basis=args.basis, period=args.period)
        if args.salary is not None else None,
        other_income_annual=args.other,
    )
    resp = SalariedAgent().answer(req)

    print("\nANSWER\n" + resp.answer)
    print("\nCITATIONS")
    for c in resp.citations:
        where = ", ".join(x for x in [c.source_document,
                                      (f"section {c.section_id}" + (f" ({c.section_title})" if c.section_title else ""))
                                      if c.section_id else None,
                                      f"pages {c.page_range}" if c.page_range else None] if x)
        print(f"  [{c.index}] {where}{'  (closest match, not used)' if not c.cited else ''}"
              f"{'  (needs verification)' if c.needs_verification else ''}")
    print("\nCALCULATIONS")
    for c in resp.calculations:
        print("  " + c["summary"])
    print("\nWARNINGS")
    for w in resp.warnings:
        print("  - " + w)
    print(f"\nagent_used: {resp.agent_used}")
    if "--json" in __import__("sys").argv:
        print(json.dumps(resp.model_dump(), indent=2))


if __name__ == "__main__":
    _main()
