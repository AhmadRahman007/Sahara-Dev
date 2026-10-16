"""
Weak labels for the orchestrator's training questions: which law agent should answer a question.

    salaried     about salary and employment from the employee's side
    business     about a business, a shop, a company, an AOP, trade, turnover
    freelancer   about freelancing, IT / services export, online platforms, social media income
    general      everyone's law: filing, filer status, property, vehicles, bank profit, penalties, refunds ...

A question gets a label from its own words when they name exactly one kind of taxpayer. Otherwise it gets one from
the TAGS the DRAG pipelines gave the chunk it was written for (DRAG/search/audience.py): company-only or business-only
law -> business, salary-only law -> salaried, anything else -> general. Questions naming two kinds are left out.
(Weak supervision: no question was labelled by hand. The hand-written test set, labelled by hand, measures it.)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "DRAG" / "search"))
from audience import facts  # noqa: E402

LABELS = ["salaried", "business", "freelancer", "general"]
KEYWORDS = {
    "freelancer": re.compile(
        r"freelanc|upwork|fiverr|youtube|youtuber|social media|influencer|content creat|tiktok|instagram income|"
        r"blogg|\bit export|software export|export of (it|computer|software|services)|\bit services|it-enabled|"
        r"pseb|remote client|foreign client|clients? abroad|payoneer|gig work|digital services|online work|"
        r"online kaam|web develop|graphic design", re.I),
    "salaried": re.compile(
        r"\bsalar|\bemployee|\bemployment\b|\btankhwah|\bnaukri\b|\bmy job\b|\ballowance|\bbonus|perquisite|"
        r"gratuity|provident fund|payslip|pay slip|\barrears\b|\bwages?\b", re.I),
    "business": re.compile(
        r"business|karobar|\bshop\b|dukaan|dukan|\bcompan(y|ies)\b|\baop\b|association of persons|\bfirm\b|"
        r"partnership|turnover|\btraders?\b|manufactur|\bimporters?\b|\bexporters?\b|\bsuppliers?\b|"
        r"\bcontractors?\b|\bbuilders?\b|retailer|distributor|wholesal|sole proprietor|commercial|"
        r"industrial undertaking|\bsales tax\b|\bstock in trade\b|minimum tax on (turnover|sales)", re.I),
}


def from_words(question: str) -> set[str]:
    return {k for k, rx in KEYWORDS.items() if rx.search(question)}


def weak_label(question: str, meta: dict | None) -> str | None:
    hits = from_words(question)
    if len(hits) == 1:
        return next(iter(hits))
    if len(hits) > 1:
        return None
    f = facts(meta)
    if f["company_only"] or f["business_only"] or f["turnover"]:
        return "business"
    if f["salary_only"]:
        return "salaried"
    return "general"
