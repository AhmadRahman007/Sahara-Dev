"""
business_agent.py  (put in DRAG/agents/)

Specialist for sole proprietors, AOPs, companies and other business taxpayers.
Tax estimates are available for individual-type entities only. Company rates are not
loaded yet (needs processed/tables/first_schedule_company.csv registered in calculators.py).
"""
from __future__ import annotations

from base_agent import BaseAgent
from income_calc import estimate_individual_tax
from schemas import ChatRequest

NO_CALC_ENTITIES = {"company", "trust", "non_resident"}


class BusinessAgent(BaseAgent):
    name = "business"
    income_types = ["has_business_income"]
    entity_type = None                       # taken from the profile per request

    system_prompt = (
        "You are helping a business taxpayer (sole proprietor, association of persons or company). "
        "Business income is taxed on the entity's own rate table, not the salaried table. Mention special "
        "procedures (for example for small shopkeepers or retailers), minimum tax or withholding rules only "
        "when they appear in SOURCES, and say which entity type each rule applies to."
    )

    expansions = [
        (["donation", "donate", "charit"],
         "tax credit for charitable donations to approved non-profit organisation"),
        (["slab", "tax rate", "rates", "how much tax", "calculate", "my tax", "pay on"],
         "taxable income does not exceed Rs. 600,000 rate of tax Table individual and association of "
         "persons except a salaried individual First Schedule Division I rate of tax for a company"),
        (["shopkeeper", "retailer", "retail", "small trader", "fixed tax", "special procedure"],
         "Special Procedure for Small Shopkeepers retailers section 99B"),
        (["turnover", "minimum tax", "loss"],
         "minimum tax on turnover of a person tax year"),
        (["withhold", "advance tax", "collect", "supplier", "payment to"],
         "advance tax withholding on payments to suppliers for goods and services"),
    ]

    calc_keywords = ["how much", "calculate", "tax on", "pay", "owe", "slab", "my tax",
                     "liability", "tax for", "estimate"]

    def entity_for(self, req: ChatRequest) -> str | None:
        return req.profile.entity_type

    def run_calculators(self, req: ChatRequest, tax_year: int):
        if not self.wants_calculation(req.question):
            return [], []
        entity = req.profile.entity_type
        if entity in NO_CALC_ENTITIES:
            return [], [f"Tax estimates for {entity.replace('_', ' ')} taxpayers are not available yet, "
                        "so only the relevant law is explained."]
        return estimate_individual_tax(
            req, tax_year,
            extra_caveats=("Minimum tax on turnover, advance tax credits and special regimes "
                           "(for example for small shopkeepers) are not modelled.",),
        )
