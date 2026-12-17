"""Evidence-constrained reconciliation hypotheses. Monetary search uses integer paisa."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import re
from typing import Iterable, Mapping

from .categories import INFLOWS, OUTFLOWS
from .ledger import CategorisedTransaction, Reconciliation, paisa


def check_bank_account_coverage(
    rows: list[CategorisedTransaction],
    opening_banks: Mapping[str, float],
    closing_banks: Mapping[str, float],
    *,
    incomplete_accounts: Iterable[str] = (),
    running_discrepancies: Mapping[str, list[str]] | None = None,
) -> list[dict]:
    """Return specific missing/inconsistent bank evidence, even when discrepancies cancel."""
    movements: Counter[str] = Counter()
    for row in rows:
        movements[row.transaction.account_id] += row.transaction.cash
    incomplete = set(incomplete_accounts)
    running = running_discrepancies or {}
    accounts = set(opening_banks) | set(closing_banks) | set(movements) | incomplete | set(running)
    findings = []
    for account in sorted(accounts):
        opening = opening_banks.get(account)
        closing = closing_banks.get(account)
        difference = None
        if opening is not None and closing is not None:
            difference = paisa(closing) - paisa(opening) - movements[account]
        reasons = []
        if difference is None:
            reasons.append("missing_balance")
        elif difference:
            reasons.append("bank_movement_mismatch")
        if account in incomplete:
            reasons.append("incomplete_statement")
        if running.get(account):
            reasons.append("running_balance_mismatch")
        if reasons:
            findings.append(dict(account_id=account, reasons=reasons,
                                 unexplained_bank_movement=None if difference is None else difference / 100,
                                 transaction_ids=list(running.get(account, [])),
                                 evidence="Obtain the full dated statement, opening and closing balances, and the missing or corrected postings."))
    return findings


@dataclass(frozen=True)
class Candidate:
    kind: str
    transaction_id: str
    # Signed change to expected wealth minus signed change to observed wealth.
    effect: int
    plausibility: float
    evidence: str
    partial: bool = False


_NEUTRAL = frozenset({"cash_withdrawal", "investment", "asset_purchase", "loan_received", "loan_given_or_repaid"})


def candidates(rows: list[CategorisedTransaction], context: dict) -> list[Candidate]:
    result = []
    individual_ids = set(context.get("individual_credit_ids", []))
    linked_assets = {tid for asset in context.get("acquisitions", []) for tid in asset.get("funding_ids", [])}
    for row in rows:
        if row.matched_with or row.transaction.id in context.get("posting_allocations", {}):
            continue
        t = row.transaction
        c = row.category
        text = t.narration.upper()

        def add(kind: str, effect: int, score: float, evidence: str, partial: bool = False) -> None:
            result.append(Candidate(kind, t.id, effect, score, evidence, partial))

        if c == "cash_withdrawal":
            add("cash_spent", t.cash, .7,
                "If any of this withdrawal funded household spending, identify each independently supported amount, date and receipt or cashbook entry. Check it has not already been recorded.", True)
        if c == "other_in" and t.id in individual_ids:
            add("gift", 0, .5, "Ask for donor confirmation and bank trail. Identifying an existing credit as a gift has zero arithmetic effect.")
            add("loan", -t.cash, .6,
                "Obtain the loan agreement and link the liability already included in closing wealth. If the closing liability is also missing, both entries must be reviewed together.")
        transfer_hint = re.search(r"\b(FT|IBFT|RAAST|IBG|SELF|OWN|TRANSFER)\b", text)
        if c == "own_transfer" or (transfer_hint and c in ("other_in", "other_out")):
            if c == "own_transfer":
                add("missing_account", 0, .5,
                    "This looks like a transfer to or from another account of yours: add that account's statement so both sides are counted.")
            else:
                add("missing_account", 0, .5,
                    "If this money went to or came from another account of yours, add that account's statement. If it was "
                    "someone else, choose above what it was (a sale, a loan, a gift, a payment) and keep the receipt or agreement.")
        if c in ("investment", "asset_purchase") and t.id not in linked_assets:
            add("missing_closing_asset", t.cash, .8,
                "Link the purchase evidence to an asset still owned at year-end. Confirm its supported carrying amount is absent from the closing register.", True)
        cost = context.get("sale_costs", {}).get(t.id)
        if c == "asset_sale_proceeds" and cost is not None and paisa(cost) > 0:
            add("missing_opening_asset", paisa(cost), .8,
                "Compare the previous return and ownership record. Confirm the omitted opening cost equals the cost already deducted from sale proceeds.")
        if c == "other_in" and any(word in text for word in ("REMIT", "FOREIGN", "OVERSEAS")):
            add("remittance", 0, .6, "Obtain the remittance advice and source of funds. A credit that was already counted has zero relabelling effect.")
        alt = context.get("alternatives", {}).get(t.id)
        allowed = INFLOWS if t.credit else OUTFLOWS
        if (row.source in ("model", "ai") and row.confidence < .65 and alt in allowed
                and c != alt and {c, alt}.isdisjoint({"own_transfer", "asset_sale_proceeds"})):
            old_impact = 0 if c in _NEUTRAL else t.cash
            new_impact = 0 if alt in _NEUTRAL else t.cash
            add("reclassify_" + alt, new_impact - old_impact, .45,
                "Check the counterparty voucher and related closing asset or liability against both classifications.")
    return result


def _documentation(candidate: Candidate) -> dict:
    return dict(kind=candidate.kind, transaction_id=candidate.transaction_id,
                evidence=candidate.evidence, effect=0 if not candidate.effect and candidate.kind != "missing_account" else None)


@dataclass(frozen=True)
class Hypothesis:
    candidate: Candidate
    effect: int
    evidence_id: str


def _supported(options: list[Candidate], evidence: list[dict], booked: set[str]) -> tuple[list[Hypothesis], list[dict]]:
    lookup = {(c.transaction_id, c.kind): c for c in options}
    proposed = []
    issues = []
    identifiers = []
    for entry in evidence:
        if not isinstance(entry, dict):
            raise ValueError("Each gap evidence record must be an object")
        evidence_id = entry.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise ValueError("Supply a nonempty evidence_id for each independent voucher line")
        identifiers.append(evidence_id.strip())
    counts = Counter(identifiers)
    for entry, ref in zip(evidence, identifiers):
        tid, kind = entry.get("transaction_id"), entry.get("kind")
        if not isinstance(tid, str) or not isinstance(kind, str):
            raise ValueError("Each gap evidence record requires a transaction_id and a kind")
        opt = lookup.get((tid, kind))
        issue = None
        if ref in booked:
            issue = "evidence_already_recorded"
        elif counts[ref] > 1:
            issue = "reused_evidence_id"
        elif opt is None:
            issue = "no_matching_hypothesis"
        elif opt.effect == 0:
            issue = "requires_document_review"
        else:
            try:
                amount = paisa(entry["amount"])
            except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
                raise ValueError("Each quantified gap hypothesis needs a positive exact PKR amount") from exc
            if amount <= 0 or amount > abs(opt.effect) or (amount != abs(opt.effect) and not opt.partial):
                issue = "amount_inconsistent_with_ledger"
            elif kind == "loan" and entry.get("liability_already_declared") is not True:
                issue = "closing_liability_confirmation_required"
            elif kind in ("missing_closing_asset", "missing_opening_asset") and entry.get("inventory_omission_confirmed") is not True:
                issue = "inventory_omission_confirmation_required"
            else:
                proposed.append(Hypothesis(opt, amount if opt.effect > 0 else -amount, ref))
        if issue:
            issues.append(dict(evidence_id=ref, transaction_id=tid, kind=kind, reason=issue))
    return sorted(proposed, key=lambda h: (h.candidate.transaction_id, h.candidate.kind, h.evidence_id)), issues


def _compatible(path: tuple[Hypothesis, ...], new: Hypothesis) -> bool:
    used = [h for h in path if h.candidate.transaction_id == new.candidate.transaction_id]
    if not used:
        return True
    # Independent supported receipts can consume distinct portions of a withdrawal.
    if new.candidate.kind != "cash_spent" or any(h.candidate.kind != "cash_spent" for h in used):
        return False
    return abs(new.effect) + sum(abs(h.effect) for h in used) <= abs(new.candidate.effect)


def explain_wealth_gap(rows: list[CategorisedTransaction], rec: Reconciliation, context: dict, width: int = 128) -> dict:
    """Search only independent evidence amounts. Never estimate spending from a residual."""
    if type(width) is not int or not 1 <= width <= 4096:
        raise ValueError("Search width must be an integer between 1 and 4096")
    options = candidates(rows, context)
    components = [c for parts in context.get("posting_allocations", {}).values() for c in parts]
    booked = {item["evidence_id"] for item in [*components, *context.get("off_statement_entries", [])] if "evidence_id" in item}
    proposals, issues = _supported(options, context.get("gap_evidence", []), booked)
    gap = paisa(rec.gap)
    coverage = context.get("account_coverage", [])
    output = dict(observed_gap=gap / 100, alternatives=[], documentation=[_documentation(c) for c in options],
                  coverage_issues=coverage, evidence_issues=issues, arithmetic_status="balanced" if gap == 0 else "unresolved",
                  search_truncated=False, admissible_hypotheses=len(proposals), changed_ledger=False)
    if coverage:
        output["arithmetic_status"] = "bank_evidence_incomplete"
        return output
    if not gap or not proposals:
        return output
    # Rank admissible leaves by residual, confirmation burden, and stable reference IDs.
    states = [(gap, 0., ())]
    def rank(state):
        residual, cost, path = state
        return abs(residual), cost, tuple(h.evidence_id for h in path)
    for h in proposals:
        trial = list(states)
        for residual, cost, path in states:
            if _compatible(path, h):
                trial.append((residual - h.effect, cost + 2 - h.candidate.plausibility, path + (h,)))
        if len(trial) > width:
            output["search_truncated"] = True
        states = sorted(trial, key=rank)[:width]
    for residual, cost, path in states:
        if not path or abs(residual) >= abs(gap):
            continue
        items = [dict(kind=h.candidate.kind, transaction_id=h.candidate.transaction_id, effect=h.effect / 100,
                      evidence_id=h.evidence_id, plausibility=h.candidate.plausibility,
                      evidence=h.candidate.evidence, status="requires_confirmation") for h in path]
        output["alternatives"].append(dict(remaining_gap=residual / 100, confirmation_cost=cost, items=items))
        if len(output["alternatives"]) == 3:
            break
    if output["alternatives"]:
        output["arithmetic_status"] = "alternatives_for_review"
    return output


def evaluate(seed: int = 19000, count: int = 120) -> dict:
    """Independent synthetic omission study, using known categories to isolate the search."""
    from random import Random
    from .synth import person
    from .reconcile import reconcile_bank_statements_with_wealth

    modes = ("cash_with_receipt", "cash_without_receipt", "omitted_asset_with_invoice",
             "missing_bank_statement", "unlabelled_gift", "joint_cash_and_asset",
             "unrelated_gap", "balanced_control")
    totals = {k: Counter() for k in modes}
    for i in range(count):
        mode = modes[i % len(modes)]
        stats = totals[mode]
        stats["attempted"] += 1
        rng = Random(seed + i)
        profile = person("test", seed + i)
        mates = dict(profile.pairs) | {b: a for a, b in profile.pairs}
        rows = [CategorisedTransaction(t, c, 1., mates.get(t.id), "user")
                for t, c in zip(profile.rows, profile.labels)]
        closing = {k: dict(v) if isinstance(v, dict) else v for k, v in profile.closing.items()}
        evidence: list[dict] = []
        truth = set()
        documentary_targets = []
        incomplete = []
        context = {"gap_evidence": evidence, "sale_costs": profile.costs}
        cash_rows = [r.transaction for r in rows if r.category == "cash_withdrawal"]
        asset_rows = [r.transaction for r in rows if r.category == "asset_purchase"]
        gift_rows = [r for r in rows if r.category == "gift_received"]
        needs_cash = mode in ("cash_with_receipt", "cash_without_receipt", "joint_cash_and_asset")
        needs_asset = mode in ("omitted_asset_with_invoice", "joint_cash_and_asset")
        if (needs_cash and not cash_rows) or (needs_asset and not asset_rows) or (mode == "unlabelled_gift" and not gift_rows):
            continue
        if needs_cash:
            t = rng.choice(cash_rows)
            amt = rng.randint(1, int(t.debit))
            closing["cash"] -= amt
            truth.add(("cash_spent", t.id, -paisa(amt)))
            documentary_targets.append(("cash_spent", t.id))
            if mode != "cash_without_receipt":
                evidence.append(dict(kind="cash_spent", transaction_id=t.id, amount=amt, evidence_id="cash-book-line"))
                # Other plausible cashbook lines represent a candidate set supplied for review.
                for j, other in enumerate(r for r in cash_rows if r != t):
                    evidence.append(dict(kind="cash_spent", transaction_id=other.id,
                                         amount=rng.randint(1, int(other.debit)), evidence_id=f"other-voucher-{j}"))
        if needs_asset:
            t = rng.choice(asset_rows)
            closing["assets"]["portfolio"] -= t.debit
            truth.add(("missing_closing_asset", t.id, t.cash))
            documentary_targets.append(("missing_closing_asset", t.id))
            evidence.append(dict(kind="missing_closing_asset", transaction_id=t.id, amount=t.debit,
                                 evidence_id="asset-invoice", inventory_omission_confirmed=True))
        if mode == "unlabelled_gift":
            target = rng.choice(gift_rows)
            rows[rows.index(target)] = CategorisedTransaction(target.transaction, "other_in", .5)
            context["individual_credit_ids"] = [target.transaction.id]
            documentary_targets.append(("gift", target.transaction.id))
        if mode == "missing_bank_statement":
            missing = rng.choice(sorted(profile.opening["banks"]))
            rows = [r for r in rows if r.transaction.account_id != missing]
            kept = {r.transaction.id for r in rows}
            rows = [CategorisedTransaction(r.transaction, "other_in" if r.transaction.credit else "other_out", .5)
                    if r.matched_with and r.matched_with not in kept else r for r in rows]
            # Only declared balances and observed rows reach the detector; the hidden
            # account ID is retained by the evaluator, not passed as a manifest hint.
            incomplete.append(missing)
        if mode == "unrelated_gap":
            closing["cash"] += rng.randint(1, 50000)
        context["account_coverage"] = check_bank_account_coverage(rows, profile.opening["banks"], closing["banks"])
        active_sale_ids = {r.transaction.id for r in rows if r.category == "asset_sale_proceeds"}
        context["sale_costs"] = {k: v for k, v in profile.costs.items() if k in active_sale_ids}
        rec = reconcile_bank_statements_with_wealth(rows, profile.opening, closing, context["sale_costs"])
        out = explain_wealth_gap(rows, rec, context)
        alternatives = out["alternatives"]
        actual = [{(it["kind"], it["transaction_id"], paisa(it["effect"])) for it in a["items"]} for a in alternatives]
        stats["cases"] += 1
        stats["top1"] += bool(truth and actual and truth == actual[0])
        stats["top3"] += bool(truth and truth in actual)
        stats["rankable"] += bool(truth)
        doc = {(q["kind"], q["transaction_id"]) for q in out["documentation"]}
        stats["doc_expected"] += bool(documentary_targets)
        stats["doc"] += bool(documentary_targets and all(q in doc for q in documentary_targets))
        stats["coverage_expected"] += bool(incomplete)
        stats["coverage"] += bool(incomplete and all(a in {e["account_id"] for e in out["coverage_issues"]} for a in incomplete))
        stats["abstained"] += not alternatives
        stats["initial"] += abs(paisa(rec.gap))
        stats["residual"] += abs(paisa(alternatives[0]["remaining_gap"]) if alternatives else paisa(rec.gap))
    result = {}
    for mode, s in totals.items():
        if not s["cases"]:
            continue
        n = s["cases"]
        result[mode] = dict(cases=n, attempted_cases=s["attempted"], rankable_cases=s["rankable"],
                            top1=s["top1"] / n, top3=s["top3"] / n, abstention_rate=s["abstained"] / n,
                            documentation_recall=s["doc"] / n, coverage_detection=s["coverage"] / n,
                            documentation_cases=s["doc_expected"], coverage_cases=s["coverage_expected"],
                            mean_absolute_initial_gap=s["initial"] / (100 * n),
                            mean_absolute_remaining_gap=s["residual"] / (100 * n))
    return result
