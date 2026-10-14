"""
John Days' arithmetic: balancing the wealth statement from bank statements, before filing.

The browser reads every bank transaction and sorts it (salary, bills, transfers, purchases...). This
module takes the totals per category, the accounts' balances and the other assets and liabilities,
and works out the "money view" of the wealth statement:

    net assets on 30 June 2025
  + money that came in and made you richer      (salary received, rent, profit, gifts, remittances)
  - money that went out and made you poorer     (spending, tax, Zakat, donations, gifts given)
  = what your net assets on 30 June 2026 should be

Moving money between your own accounts, buying or selling an asset, or taking or repaying a loan
changes WHAT you own, not how much, so it is not an inflow or outflow; it balances only if the asset
or loan is listed. Unexplained money in or out is never counted as balanced: it is the gap, and
each such transaction is pointed out for the user to explain.

Salary, rent and profit are taken as received in the bank, i.e. after the tax deducted from them.
When the figures move to the return, the gross amounts and the tax come from the documents, which
gives the same result (gross - tax deducted = received). Tax included in phone and electricity
bills is taken out of those expenses, because the return counts it as tax paid.

It never changes a figure to make the statement balance; it says where the gap probably comes from,
and which sections of the law matter for fixing it.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from wealth import ASSET_HEADS, EXPENSE_HEADS, LIABILITY_HEADS, TOLERANCE

D = Decimal
ZERO = D("0")

INCOME_IN = {                       # makes you richer
    "salary": "Salary received (after tax deducted)",
    "bank_profit": "Bank profit received (after tax deducted)",
    "rent_received": "Rent received (after tax deducted)",
    "gift_received": "Gifts received",
    "remittance": "Remittances from abroad",
    "other_income": "Other money received",
    "refund": "Refunds and reversals",
}
CAPITAL_IN = {"loan_received", "asset_sale", "own_transfer"}            # changes what you own, not how much
SPENDING = {f"exp_{k}": v for k, v in EXPENSE_HEADS.items()}
OTHER_OUT = {                        # makes you poorer, but isn't a personal-expense head
    "tax_paid": "Tax paid by challan",
    "zakat": "Zakat deducted",
    "donation": "Donations",
    "pension": "Pension fund contributions",
    "markup": "Markup / interest paid",
    "gift_given": "Gifts given",
}
CAPITAL_OUT = {"asset_purchase", "loan_repayment", "loan_given", "own_transfer"}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Account(_Strict):
    name: str
    opening: Decimal
    closing: Decimal


class Item(_Strict):
    head: str
    description: str = ""
    opening: Decimal = Field(default=ZERO, ge=0)
    closing: Decimal = Field(default=ZERO, ge=0)
    sold_for: Optional[Decimal] = Field(default=None, ge=0)   # sold during the year: what it was sold for


class Txn(_Strict):
    id: str
    date: str
    description: str = ""
    amount: Decimal = Field(gt=0)
    direction: Literal["in", "out"]
    category: str
    flag: Optional[str] = None


class Workspace(_Strict):
    accounts: list[Account] = []
    assets: list[Item] = []                 # everything except the bank accounts (they come from statements)
    liabilities: list[Item] = []
    totals: dict[str, Decimal] = {}         # category -> total of its transactions (own transfers already paired out)
    review: list[Txn] = []                  # rows that still need the user, and large ones
    telecom_tax: Decimal = Field(default=ZERO, ge=0)       # tax inside phone / internet bills (s.236)
    electricity_tax: Decimal = Field(default=ZERO, ge=0)   # tax inside electricity bills (s.235)


def _r(x: Decimal) -> int:
    return int(x.quantize(D("1")))


def _finding(kind, severity, title, detail, amount=ZERO, txns=(), sections=(), query=None, fix=None):
    return {"kind": kind, "severity": severity, "title": title, "detail": detail, "amount": _r(D(amount)),
            "txn_ids": list(txns), "sections": [{"section": s, "why": w} for s, w in sections],
            "law_query": query, "fix": fix}


def check(ws: Workspace) -> dict:
    t = {k: D(v) for k, v in ws.totals.items()}
    get = lambda k: t.get(k, ZERO)

    # ── net assets ──
    banks_open = sum((a.opening for a in ws.accounts), ZERO)
    banks_close = sum((a.closing for a in ws.accounts), ZERO)
    over_open = sum((-a.opening for a in ws.accounts if a.opening < 0), ZERO)    # overdrawn = owed
    over_close = sum((-a.closing for a in ws.accounts if a.closing < 0), ZERO)
    assets_open = banks_open + over_open + sum((a.opening for a in ws.assets), ZERO)
    assets_close = banks_close + over_close + sum((a.closing for a in ws.assets), ZERO)
    liab_open = over_open + sum((x.opening for x in ws.liabilities), ZERO)
    liab_close = over_close + sum((x.closing for x in ws.liabilities), ZERO)
    opening = assets_open - liab_open
    declared = assets_close - liab_close

    # ── inflows / outflows ──
    inflows = {label: get(k) for k, label in INCOME_IN.items()}
    gains = losses = ZERO
    for a in ws.assets:
        if a.sold_for is not None:
            diff = a.sold_for - a.opening
            gains, losses = (gains + diff, losses) if diff >= 0 else (gains, losses - diff)
    inflows["Gain on assets sold"] = gains

    spending = {k: get(k) for k in SPENDING}
    cash = get("cash_withdrawal")
    spending["exp_other"] += cash                                # cash withdrawn is taken as spent, unless kept
    spending["exp_telephone"] = max(ZERO, spending["exp_telephone"] - ws.telecom_tax)
    spending["exp_electricity"] = max(ZERO, spending["exp_electricity"] - ws.electricity_tax)
    outflows = {"Personal expenses": sum(spending.values(), ZERO)}
    outflows.update({label: get(k) for k, label in OTHER_OUT.items()})
    outflows["Tax inside phone and electricity bills"] = ws.telecom_tax + ws.electricity_tax
    outflows["Loss on assets sold"] = losses

    inflows = {k: v for k, v in inflows.items() if v}
    outflows = {k: v for k, v in outflows.items() if v}
    total_in = sum(inflows.values(), ZERO)
    total_out = sum(outflows.values(), ZERO)
    expected = opening + total_in - total_out
    gap = declared - expected

    unexplained_in = get("unexplained_in")
    unexplained_out = get("unexplained_out")
    review_in = [x for x in ws.review if x.category == "unexplained_in"]
    review_out = [x for x in ws.review if x.category == "unexplained_out"]
    findings = []

    # ── what probably causes the gap ──
    if unexplained_in:
        findings.append(_finding(
            "unexplained_in", "fix", f"Rs {_r(unexplained_in):,} came in without an explanation",
            "Money received that isn't explained can be treated as your income and taxed in full. Tell me what "
            "each highlighted amount was: a gift from a relative through the bank is not income; a loan must be "
            "listed as a liability; money from selling something is not income (only a gain may be); a transfer "
            "from your own account needs that account's statement too.",
            unexplained_in, [x.id for x in review_in],
            [("111(1)", "unexplained money is added to income"),
             ("39(3)", "a loan or gift not received through a bank from an NTN holder is income"),
             ("111(4)", "remittances from abroad through a bank, up to Rs 5 million a year, with the bank's certificate")],
            "unexplained income section 111 gift loan received through banking channel", "Re-sort the highlighted rows"))
    if unexplained_out:
        findings.append(_finding(
            "unexplained_out", "fix", f"Rs {_r(unexplained_out):,} went out without an explanation",
            "Large payments must be explained. If you bought something (a plot, a car, gold), add it to what you "
            "own at what you paid. A gift you gave or a loan you gave is also part of the wealth statement. If it "
            "was spending, sort it under the right expense.",
            unexplained_out, [x.id for x in review_out],
            [("116", "the wealth statement must show all assets, at cost"),
             ("111(1)", "an investment or expenditure without an explained source can be taxed")],
            "wealth statement assets at cost section 116", "Re-sort the highlighted rows"))

    bought = get("asset_purchase")
    added = sum((max(ZERO, a.closing - a.opening) for a in ws.assets), ZERO)
    if bought > added + TOLERANCE:
        findings.append(_finding(
            "asset_missing", "fix", f"You paid Rs {_r(bought):,} for assets, but only Rs {_r(added):,} of new assets are listed",
            "Add each asset you bought to what you own on 30 June 2026, at what you paid for it (including registry, "
            "transfer fees and stamp duty). If you bought a plot or a car, the advance tax paid on it (236K, 231B) "
            "is adjustable: claim it in your return and it reduces the tax you owe.",
            bought - added, [], [("116", "assets at cost"), ("236K", "advance tax on buying property is adjustable"),
                                 ("231B", "advance tax on buying a vehicle is adjustable")],
            "advance tax on purchase of immovable property 236K adjustable", "Add the asset"))

    loans = get("loan_received")
    owed_more = sum((max(ZERO, x.closing - x.opening) for x in ws.liabilities), ZERO)
    if loans > owed_more + get("loan_repayment") + TOLERANCE:
        findings.append(_finding(
            "loan_missing", "fix", f"Loans of Rs {_r(loans):,} came in, but they aren't listed as owed",
            "Add each loan to what you owe (balance on 30 June 2026). A loan must come through a bank from a lender "
            "with an NTN; otherwise the whole amount is taxed as your income.",
            loans - owed_more, [], [("39(3)", "a loan not received through a bank is income")],
            "loan received otherwise than through banking channel section 39(3)", "Add the loan"))

    sold = get("asset_sale")
    if sold and not any(a.sold_for is not None for a in ws.assets):
        findings.append(_finding(
            "sale_unmatched", "fix", f"Rs {_r(sold):,} came from selling something",
            "Mark which asset you sold and what you sold it for, and set its 30 June 2026 value to 0. Only the gain "
            "over what you paid counts; selling a plot can also have capital gains tax and advance tax (236C).",
            sold, [], [("37", "capital gains"), ("236C", "advance tax on selling property is adjustable")],
            "capital gain on disposal of immovable property", "Mark the asset as sold"))

    unpaired = [x for x in ws.review if x.category == "own_transfer"]
    if unpaired:
        findings.append(_finding(
            "transfer_unpaired", "fix", "Transfers to or from an account that isn't uploaded",
            "Upload that account's statement too, so the money can be followed. Every bank account (and JazzCash or "
            "Easypaisa) must be in the wealth statement.",
            sum((x.amount for x in unpaired), ZERO), [x.id for x in unpaired], [("116", "all assets, including every bank account")],
            None, "Upload the other statement"))

    explained_gap = gap - unexplained_in + unexplained_out     # what's left if the flagged rows turn out to be income / spending
    if abs(gap) > TOLERANCE and not unexplained_in and not unexplained_out:
        g = abs(gap)
        typo = [a for a in ws.assets + ws.liabilities for v in (a.opening, a.closing)
                if v and (abs(g - v * D("0.9")) <= TOLERANCE * 10 or abs(g - v * 9) <= TOLERANCE * 10)]
        if typo:
            findings.append(_finding(
                "typo", "check", f"The gap of Rs {_r(abs(gap)):,} looks like a figure with a zero too many or too few",
                f"Check \"{typo[0].description or typo[0].head}\".", abs(gap)))
        if gap > 0:
            findings.append(_finding(
                "more_than_explained", "check", f"You'd have Rs {_r(gap):,} more than your money explains",
                "Common reasons: an asset listed at today's price instead of what you paid; cash or gold received as a "
                "gift and not entered; opening figures lower than last year's wealth statement; a money source not "
                "uploaded (another account, cash received).", gap, [], [("111(1)", "unexplained assets")]))
        else:
            findings.append(_finding(
                "less_than_explained", "check", f"Rs {_r(-gap):,} of your money isn't accounted for",
                "Common reasons: cash kept at home (add it as cash in hand on 30 June 2026); an asset or a loan given "
                "that isn't listed; an account missing from the statements; opening figures higher than they were.",
                -gap, [], [("116", "all assets, including cash in hand")]))

    # ── legal ways to pay less tax, from what the statements show ──
    tips = []
    if get("zakat"):
        tips.append(_finding("tip_zakat", "tip", f"Zakat of Rs {_r(get('zakat')):,} was deducted by your bank",
                             "Zakat deducted by the bank is subtracted from your taxable income. Get the bank's Zakat "
                             "certificate and claim it in your return.", get("zakat"), [], [("60", "Zakat is a deductible allowance")],
                             "zakat deductible allowance section 60"))
    if get("donation"):
        tips.append(_finding("tip_donation", "tip", f"Donations of Rs {_r(get('donation')):,}",
                             "Donations to an approved organisation, paid through the bank, give a tax credit at your "
                             "average tax rate. Keep the receipts showing the organisation's approval.", get("donation"), [],
                             [("61", "tax credit for charitable donations")], "charitable donations tax credit section 61"))
    if get("tax_paid"):
        tips.append(_finding("tip_tax_paid", "tip", f"Rs {_r(get('tax_paid')):,} of tax paid by challan",
                             "Advance tax paid on buying a car (231B) or a plot (236K), and other challans, counts as tax "
                             "already paid in your return: it reduces what you owe. Keep each challan (CPR).",
                             get("tax_paid"), [], [("231B", "vehicle"), ("236K", "property"), ("147", "advance tax")],
                             "advance tax adjustable against tax liability"))
    if spending["exp_telephone"] or ws.telecom_tax:
        tips.append(_finding("tip_phone", "tip", "Tax on your phone and internet bills",
                             "The income tax taken on mobile and internet bills and top-ups is adjustable: get the yearly "
                             "tax certificate from your operator and claim it in your return.", ws.telecom_tax, [],
                             [("236", "advance tax on phone and internet is adjustable")], "telephone internet advance tax section 236"))
    if get("pension") == 0 and total_in > D("2000000"):
        tips.append(_finding("tip_pension", "tip", "A voluntary pension fund can lower your tax",
                             "Contributions to an approved voluntary pension fund give a tax credit (up to 20% of taxable "
                             "income).", ZERO, [], [("63", "tax credit for pension fund contributions")],
                             "voluntary pension scheme tax credit section 63"))
    if outflows.get("Personal expenses", ZERO) < total_in * D("0.2") and total_in:
        findings.append(_finding("low_expenses", "check", "Your household spending looks low",
                                 "Spending under a fifth of the money you received is unusual and is often questioned. "
                                 "Check that cash spending and spending from other accounts is included.",
                                 outflows.get("Personal expenses", ZERO)))

    balanced = abs(gap) <= TOLERANCE and not unexplained_in and not unexplained_out and not unpaired
    status = "balanced" if balanced else ("needs_explaining" if (unexplained_in or unexplained_out or unpaired) else "gap")

    # ── what goes to the return ──
    handover = None
    if balanced:
        handover = {
            "wealth": {
                "assets": [{"head": "cash", "description": a.name, "opening": _r(max(a.opening, ZERO)),
                            "closing": _r(max(a.closing, ZERO))} for a in ws.accounts]
                + [{"head": a.head, "description": a.description, "opening": _r(a.opening), "closing": _r(a.closing)}
                   for a in ws.assets],
                "liabilities": [{"head": x.head, "description": x.description, "opening": _r(x.opening),
                                 "closing": _r(x.closing)} for x in ws.liabilities],
                "expenses": {k[4:]: _r(v) for k, v in spending.items()} | {"family_contribution": 0},
            },
            "found": {
                "zakat_deducted": _r(get("zakat")),
                "donations": _r(get("donation")),
                "vps_contribution": _r(get("pension")),
                "gifts_given": _r(get("gift_given")),
                "gifts_received": _r(get("gift_received")),
                "remittances": _r(get("remittance")),
                "telecom_tax_paid": _r(ws.telecom_tax),
                "tax_paid_by_challan": _r(get("tax_paid")),
            },
        }

    return {
        "status": status,
        "opening_net_assets": _r(opening),
        "inflows": {k: _r(v) for k, v in inflows.items()},
        "outflows": {k: _r(v) for k, v in outflows.items()},
        "expected_closing": _r(expected),
        "declared_closing": _r(declared),
        "gap": _r(gap),
        "gap_after_explaining": _r(explained_gap),
        "unexplained_in": _r(unexplained_in),
        "unexplained_out": _r(unexplained_out),
        "findings": findings,
        "tips": tips,
        "handover": handover,
        "heads": {"assets": ASSET_HEADS, "liabilities": LIABILITY_HEADS},
    }
