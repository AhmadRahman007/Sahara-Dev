"""Evidence-aware reconstruction of changes in independently declared net wealth."""
from collections import defaultdict
from datetime import date
from .period import first, last, year
from .ledger import CategorisedTransaction, Reconciliation, identifier, paisa

CAPITAL = {"asset_purchase", "investment", "cash_withdrawal", "loan_received", "loan_given_or_repaid"}
OFF_STATEMENT_SIGNS = {
    "cash_income": 1, "cash_expense": -1, "noncash_gift_received": 1, "noncash_gift_given": -1,
    "inheritance": 1, "business_profit": 1, "business_loss": -1,
    "payroll_withholding_grossup": 1, "payroll_withholding_expense": -1,
}


def calculate_net_wealth(snapshot: dict) -> int:
    """Bank overdrafts are negative. Non-bank positions use positive carrying values."""
    if not isinstance(snapshot, dict):
        raise ValueError("Wealth snapshot must be an object")
    balances = {}
    for group in ("banks", "assets", "liabilities"):
        values = snapshot.get(group)
        if not isinstance(values, dict):
            raise ValueError(f"Supply a {group} register in each wealth snapshot")
        balances[group] = {identifier(k, group): paisa(v) for k, v in values.items()}
    cash = paisa(snapshot.get("cash"))
    if cash < 0 or any(v < 0 for group in ("assets", "liabilities") for v in balances[group].values()):
        raise ValueError("Cash, asset costs and liability balances must be nonnegative")
    return sum(balances["banks"].values()) + cash + sum(balances["assets"].values()) - sum(balances["liabilities"].values())


def reconcile_bank_statements_with_wealth(rows: list[CategorisedTransaction], opening: dict, closing: dict,
              sale_costs: dict | None = None, *, posting_allocations: dict | None = None,
              off_statement_entries: list[dict] | None = None) -> Reconciliation:
    start, actual = calculate_net_wealth(opening), calculate_net_wealth(closing)
    costs = {} if sale_costs is None else sale_costs
    allocations = {} if posting_allocations is None else posting_allocations
    by_id = {r.transaction.id: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate transaction ID")
    if not isinstance(costs, dict) or not isinstance(allocations, dict):
        raise ValueError("Posting allocations and sale costs must be keyed by posting ID")
    if set(allocations) - by_id.keys() or set(costs) - by_id.keys():
        raise ValueError("Unknown posting ID in allocations or carrying costs")
    if set(costs) & set(allocations):
        raise ValueError("Record the carrying cost in a single allocation")
    if any(by_id[tid].category != "asset_sale_proceeds" or paisa(cost) < 0 for tid, cost in costs.items()):
        raise ValueError("A nonnegative carrying cost must identify an asset sale")

    totals: dict = defaultdict(int)
    ids, evidence, entries = defaultdict(list), defaultdict(list), defaultdict(list)
    issues: list[dict] = []
    allocated_evidence = set()
    neutralised_business = set()
    if off_statement_entries is not None and not isinstance(off_statement_entries, list):
        raise ValueError("Off-statement entries must be a list")
    def record(label, change, tx_id=None, evidence_id=None, entry_id=None):
        key = label, (change > 0) - (change < 0)
        totals[key] += change
        if tx_id is not None and tx_id not in ids[key]:
            ids[key].append(tx_id)
        if evidence_id is not None and evidence_id not in evidence[key]:
            evidence[key].append(evidence_id)
        if entry_id is not None:
            entries[key].append(entry_id)

    def issue(code, reason, tids):
        issues.append(dict(check=code, reason=reason, transaction_ids=tids))

    for row in rows:
        t, category = row.transaction, row.category
        value = t.cash
        if row.matched_with is not None:
            mate = by_id.get(row.matched_with)
            if not (mate and mate.matched_with == t.id and mate.category == category == "own_transfer"
                    and mate.transaction.account_id != t.account_id and t.cash * mate.transaction.cash < 0):
                raise ValueError("Invalid reciprocal transfer pair")
            if t.id in allocations:
                raise ValueError("Remove transfer pairing before allocating a posting")
            fee = -(value + mate.transaction.cash)
            days = abs((date.fromisoformat(t.date) - date.fromisoformat(mate.transaction.date)).days)
            if days > 3 or not 0 <= fee <= 5000:
                raise ValueError("Invalid transfer date or fee difference")
            record("own_transfer", 0, t.id)
            if t.debit and fee:
                record("transfer_fee", -fee, t.id)
                issue("inferred_fee", f"{t.id}: PKR {fee/100:.2f} transfer difference is provisionally treated as a fee. Check the advice.", [t.id, mate.transaction.id])
        elif t.id in allocations:
            parts = allocations[t.id]
            if not isinstance(parts, list) or not parts:
                raise ValueError("An allocation must contain a nonempty list of components")
            assigned = 0
            for part in parts:
                if not isinstance(part, dict):
                    raise ValueError("Each allocation component must be an object")
                reference = identifier(part.get("evidence_id"), "allocation evidence ID")
                amount = paisa(part.get("amount"))
                kind = part.get("kind")
                if amount <= 0 or kind not in ("income", "expense", "capital", "sale"):
                    raise ValueError("Invalid posting allocation amount or type")
                if kind in ("income", "sale") and t.debit or kind == "expense" and t.credit:
                    raise ValueError("Posting allocation direction mismatch")
                if kind == "sale":
                    cost = paisa(part.get("carrying_cost"))
                    if cost < 0:
                        raise ValueError("Negative sale carrying cost")
                    impact = amount - cost
                else:
                    if "carrying_cost" in part:
                        raise ValueError("Only sale components take a carrying cost")
                    impact = {"income": amount, "expense": -amount, "capital": 0}[kind]
                if kind != "capital":
                    allocated_evidence.add(reference)
                assigned += amount
                record("documented_" + kind, impact, t.id, reference)
            if assigned != abs(value):
                raise ValueError("Allocation components must equal the posting amount")
            if all(part["kind"] == "capital" for part in parts):
                neutralised_business.add(t.id)
        elif category in CAPITAL:
            record(category, 0, t.id)
        elif category == "asset_sale_proceeds":
            if t.id in costs:
                record(category, value - paisa(costs[t.id]), t.id)
            else:
                record(category, 0, t.id)
                issue("sale_basis", f"{t.id}: supply carrying cost; gain or loss is provisionally zero.", [t.id])
        else:
            if category == "own_transfer":
                category = "unconfirmed_transfer"
                issue("unconfirmed_transfer", f"{t.id}: confirm ownership, counterpart and account balances.", [t.id])
            record(category, value, t.id)

    business_rows = [r.transaction.id for r in rows if r.category == "business_receipt" and r.transaction.id not in allocations]
    if business_rows:
        issue("business_turnover", "Gross bank collections require reconciliation to business accounts, inventory, expenses and reported profit.", business_rows)
    from .classifier import evidence as rule_evidence  # explicit bank charges are identified even though their category is other_out
    # A posting the user confirmed as "other money in / out" (bank charges, say) is identified: they said what it was.
    unidentified = [r.transaction.id for r in rows if r.category in ("other_in", "other_out") and r.transaction.id not in allocations
                    and r.source != "user"
                    and not (r.category == "other_out" and rule_evidence(r.transaction)[0] == "other_out")]
    if unidentified:
        issue("unknown_purpose", "The wealth effect of unidentified receipts or payments is provisional. Supply their purpose and supporting evidence.", unidentified)

    seen_ids = set(by_id)
    seen_manual = set()
    manual_components = defaultdict(dict)
    all_business_rows = {r.transaction.id for r in rows if r.category == "business_receipt"}
    for entry in off_statement_entries or []:
        if not isinstance(entry, dict):
            raise ValueError("Each off-statement entry must be an object")
        entry_id = identifier(entry.get("id"), "off-statement entry ID")
        evidence_id = identifier(entry.get("evidence_id"), "off-statement evidence ID")
        kind = entry.get("kind")
        amount = paisa(entry.get("amount"))
        day = date.fromisoformat(entry["date"])
        if not first() <= day <= last() or day.isoformat() != entry["date"]:
            raise ValueError(f"Off-statement entry must be in TY{year()}")
        if entry_id in seen_ids or (evidence_id, kind) in seen_manual:
            raise ValueError("Repeated off-statement posting or evidence component")
        if amount <= 0 or kind not in OFF_STATEMENT_SIGNS:
            raise ValueError("Invalid off-statement adjustment")
        if evidence_id in allocated_evidence:
            raise ValueError("A bank allocation already records a wealth impact for this evidence; use a distinct evidence line for a separate event")
        if kind in ("business_profit", "business_loss") and (all_business_rows - neutralised_business):
            raise ValueError("Reconcile all gross business collections to capital before adding a business-profit schedule")
        seen_ids.add(entry_id)
        seen_manual.add((evidence_id, kind))
        manual_components[evidence_id][kind] = amount
        record(kind, amount * OFF_STATEMENT_SIGNS[kind], evidence_id=evidence_id, entry_id=entry_id)

    payroll_kinds = {"payroll_withholding_expense", "payroll_withholding_grossup"}
    for components in manual_components.values():
        if components.keys() & payroll_kinds:
            if set(components) != payroll_kinds or len(set(components.values())) != 1:
                raise ValueError("A net-pay gross-up requires equal income and tax-expense entries with the same payslip evidence ID")
        elif len(components) > 1:
            raise ValueError("Attach a distinct evidence line ID to each off-statement event to avoid double counting")

    expected = start + sum(totals.values())
    lines = [dict(label=label, amount=amount/100, transaction_ids=ids[key],
                  evidence_ids=evidence[key], entry_ids=entries[key])
             for key, amount in totals.items() for label, sign in [key]]
    inflows = {c: v/100 for (c, s), v in totals.items() if s > 0}
    outflows = {c: -v/100 for (c, s), v in totals.items() if s < 0}
    return Reconciliation(start/100, inflows, outflows, expected/100, actual/100, (actual-expected)/100,
                          lines, [i["reason"] for i in issues], issues)
