"""
freelancer_agent.py  (put in DRAG/agents/)

Specialist for freelancers and other self-employed individuals.
"""
from __future__ import annotations

from base_agent import BaseAgent
from income_calc import estimate_individual_tax
from schemas import ChatRequest


class FreelancerAgent(BaseAgent):
    name = "freelancer"
    income_types = ["has_business_income", "has_foreign_income"]
    entity_type = "individual"

    system_prompt = (
        "You are helping a freelancer or self-employed individual. Freelance income is generally business "
        "income taxed on the non-salaried individual table unless a special regime applies. Mention a special "
        "regime (for example for export of services or foreign remittances) only if it appears in SOURCES."
    )

    expansions = [
        (["donation", "donate", "charit"],
         "tax credit for charitable donations to approved non-profit organisation"),
        (["slab", "tax rate", "rates", "how much tax", "calculate", "my tax", "pay on"],
         "taxable income does not exceed Rs. 600,000 rate of tax Table individual and association of "
         "persons except a salaried individual First Schedule Division I"),
        (["export", "foreign", "remittance", "abroad", "overseas", "upwork", "fiverr", "client"],
         "export of services foreign remittance income tax"),
        (["withhold", "advance tax", "collect", "payment"],
         "advance tax withholding on payments for services"),
    ]

    calc_keywords = ["how much", "calculate", "tax on", "pay", "owe", "slab", "my tax",
                     "liability", "tax for", "estimate"]

    def run_calculators(self, req: ChatRequest, tax_year: int):
        if not self.wants_calculation(req.question):
            return [], []
        return estimate_individual_tax(
            req, tax_year,
            extra_caveats=("Special regimes for exporters of services and foreign remittances are not modelled.",),
        )
