"""Explainable preparation checks. Severity ranks review priority, not probability of selection."""
import re
from collections import Counter
from .ledger import paisa, CategorisedTransaction, Reconciliation


def assess_audit_risk(rows: list[CategorisedTransaction], rec: Reconciliation, context: dict) -> dict:
    flags = []
    def flag(check, severity, reason, ids, **extra):
        flags.append(dict(check=check, severity=severity, reason=reason,
                          transaction_ids=list(dict.fromkeys(ids)), **extra))

    threshold = paisa(context.get("gap_threshold", 1000))
    if threshold < 0:
        raise ValueError("Gap threshold cannot be negative")
    gap = paisa(rec.gap)
    if gap:
        severity = "high" if abs(gap) > threshold else "low"
        if context.get("account_coverage") and severity == "high":
            severity = "medium"
        flag("gap", severity, f"Observed closing wealth differs from expected wealth by PKR {rec.gap:,.2f}. " +
             ("Check incomplete account evidence first." if context.get("account_coverage") else "IRIS reconciliation requires a zero difference."), [])

    by_id = {r.transaction.id: r for r in rows}
    for item in rec.review_items:
        flag(item["check"], "medium", item["reason"], item["transaction_ids"])
    described = {item["reason"] for item in rec.review_items}
    for message in rec.review:
        if message not in described:
            flag("statement_review", "medium", message, [])

    allocations = context.get("posting_allocations", {})
    def allocated_component(row, kind):
        parts = allocations.get(row.transaction.id)
        if parts is None:
            return abs(row.transaction.cash)
        return sum(paisa(part["amount"]) for part in parts if part["kind"] == kind)

    individual_ids = set(context.get("individual_credit_ids", []))
    for row in rows:
        t = row.transaction
        if t.cash >= 10000000 and t.id not in allocations and row.category == "other_in" and re.search(r'\bCASH\s*(?:DEP|DEPOSIT)', t.narration, re.I):
            flag("cash_deposit", "medium", "Cash deposit of at least PKR 100,000 has no identified source.", [t.id])
        if row.category == "foreign_remittance":
            flag("remittance", "low", "Keep the inward remittance advice and records of source, ownership and purpose. "
                 "Tax treatment depends on those facts.", [t.id])
    acquisitions = context.get("acquisitions", [])
    # An asset can be paid from a loan. Adding the loan and the outgoing payment
    # double-counts the same rupees. Use the better-supported channel and ask
    # for separate disbursement evidence on financing paid directly to a seller.
    reference_counts = Counter(i for a in acquisitions for i in set(a.get("funding_ids", [])))
    for asset in acquisitions:
        required = paisa(asset["amount"])
        if required <= 0:
            raise ValueError("Acquisition amount must be positive")
        refs = list(dict.fromkeys(asset.get("funding_ids", [])))
        invalid = [i for i in refs if i not in by_id or reference_counts[i] > 1]
        valid = [by_id[i] for i in refs if i not in invalid]
        payments = sum(allocated_component(r, "capital") for r in valid
                       if r.category in ("asset_purchase", "investment", "loan_given_or_repaid"))
        loans = sum(allocated_component(r, "capital") for r in valid if r.category == "loan_received")
        if payments >= required and not invalid:
            continue
        if invalid:
            reason = "A funding link is missing or reused across acquisitions; allocate each payment once."
        elif loans >= required:
            reason = "Borrowing is recorded. Supply the cost and the payment to the seller or direct disbursement advice."
        else:
            reason = "The linked acquisition payments do not cover the stated amount. Check invoices, seller receipts, loan disbursements or valuation records."
        flag("asset_funding", "medium" if loans >= required and not invalid else "high",
             f"{asset['asset_id']}: {reason}", refs, asset_id=asset["asset_id"],
             required=required/100, linked_payment=payments/100, linked_loan=loans/100)
    inc = [r for r in rows if r.category in ("salary", "business_receipt")]
    spend = [r for r in rows if r.category in ("household_expense", "utility_bill")]
    income = sum(allocated_component(r, "income") for r in inc if r.category == "salary") + paisa(context.get("business_net_income", 0))
    household = sum(allocated_component(r, "expense") for r in spend)
    cash_entries = [e for e in context.get("off_statement_entries", ()) if e["kind"] == "cash_expense"]
    household += sum(paisa(e["amount"]) for e in cash_entries)
    if income > 0 and 10 * household < income:
        flag("expenses", "medium", "Recorded household, utility and cash spending is below 10% of salary plus stated "
             "net business income. Check whether cash records and family contributions are complete.",
             [r.transaction.id for r in inc + spend], entry_ids=[e["id"] for e in cash_entries])
    if "last_year_closing" in context and paisa(context["last_year_closing"]) != paisa(rec.opening):
        flag("opening", "high", "Opening net wealth differs from the supplied prior-year closing wealth.", [])
    round_ids = [r.transaction.id for r in rows if r.transaction.id in individual_ids and r.transaction.id not in allocations and r.transaction.cash >= 100000
                 and r.transaction.cash % 100000 == 0 and r.category == "other_in"]
    if len(round_ids) >= 5:
        flag("round_credits", "medium", "At least five unidentified credits from individuals are multiples of PKR 1,000. "
             "Confirm their purpose.", round_ids)
    levels = ["low", "medium", "high"]
    return dict(level=max((f["severity"] for f in flags), key=levels.index, default="low"), findings=flags)
