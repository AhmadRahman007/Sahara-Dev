"""One owner's TY2027 withholding evidence register, with PKR-cent arithmetic."""
from collections import defaultdict
from datetime import date
from importlib import resources
import json
import re

from .period import first, last, year
from .ledger import CategorisedTransaction, paisa


YEAR = 2027
FIRST = date(YEAR - 1, 7, 1)
LAST = date(YEAR, 6, 30)
TAX_TOKEN = re.compile(r"\b(?:WHT|W/H\s*TAX|WITHHOLDING|ADV(?:ANCE)?\s+(?:INCOME\s+)?TAX|TAX\s+(?:DED\w*|ON)|WITHDRAWAL\s+TAX)\b")
INDIRECT = re.compile(r"\b(?:GST|SST|PST|FED|SALES\s+TAX|EXCISE|VAT)\b")
REVERSAL = re.compile(r"\b(?:REV|RVSL|REVERS\w*|REFUND\w*|RETURNED)\b")


def _amount(value: object, field: str) -> int:
    value = paisa(value)
    if value < 0:
        raise ValueError(f"{field} must be nonnegative")
    return value


def _id(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} requires a nonempty string")
    return value.strip()


def _period(doc: dict) -> tuple[date, date]:
    if bool(doc.get("period_start")) != bool(doc.get("period_end")):
        raise ValueError("Supply both period_start and period_end")
    if "date" in doc:
        deducted = date.fromisoformat(doc["date"])
        if not first() <= deducted <= last():
            raise ValueError("Deduction date belongs to another tax year")
    start = date.fromisoformat(doc.get("period_start", first().isoformat()))
    end = date.fromisoformat(doc.get("period_end", last().isoformat()))
    if "date" in doc and not start <= deducted <= end:
        raise ValueError("Deduction date falls outside its evidence period")
    if not first() <= start <= end <= last():
        raise ValueError("Deduction evidence period outside the specified tax year")
    return start, end


# A section number printed in the narration names the tax even on an excise or FBR challan posting
# ("FBR CPR PAYMENT ADVANCE TAX 236C", "EXCISE ... ADVANCE TAX 231B").
_SECTION_KINDS = ((r"\b236\s*C\b", "property_sale"), (r"\b231\s*B\b", "vehicle_registration"),
                  (r"\b234\b|TOKEN\s+TAX", "vehicle_token"), (r"\b235\b", "electricity"),
                  (r"\b231\s*AB\b", "cash_withdrawal"))


def _bank_kind(text: str) -> str | None:
    if TAX_TOKEN.search(text) or re.search(r"\bINCOME\s+TAX\b", text):
        for marker, kind in _SECTION_KINDS:
            if re.search(marker, text):
                return kind
    if INDIRECT.search(text) or not TAX_TOKEN.search(text):
        return None
    for marker, kind in (
        (r"\b(?:PROFIT|INTEREST)\b", "bank_profit"),
        (r"WITHDRAW|ATM|WDL|231AB", "cash_withdrawal"),
        (r"\bDIV(?:IDEND)?\b", "dividend"),
        (r"\bSAL(?:ARY)?\b", "salary"),
    ):
        if re.search(marker, text):
            return kind
    return "unspecified"


def _is_bundled(text: str) -> bool:
    """An operator or bank may include income tax and other taxes in one debit."""
    return bool(INDIRECT.search(text) and re.search(r"WHT|WITHHOLDING|INCOME\s+TAX|ADVANCE\s+TAX", text))


def _tax_year(day: date) -> int:
    return day.year + int(day.month >= 7)


def _treatment(kind: str, rule: dict, facts: dict, amount: int) -> tuple[str, int]:
    """Return treatment and potentially adjustable component, before evidence checks."""
    treatment = rule["treatment"]
    if facts.get("special_or_disputed") is True:
        return "conditional", 0
    if kind == "bank_profit" and facts.get("ordinary_resident_taxable_deposit") is True and facts.get("annual_profit_complete") is True:
        profit = _amount(facts["annual_qualifying_profit_pkr"], "annual profit") if "annual_qualifying_profit_pkr" in facts else None
        if profit is not None and profit > 0:
            treatment = "final" if profit <= paisa(rule["annual_7b_ceiling_pkr"]) else "minimum"
    elif kind == "dividend" and facts.get("ordinary_taxable_s5_dividend") is True:
        treatment = "final"
    elif kind == "property_sale" and facts.get("ordinary_resident_seller") is True:
        if "acquired_on" in facts and "sold_on" in facts:
            bought, sold = date.fromisoformat(facts["acquired_on"]), date.fromisoformat(facts["sold_on"])
            if not bought <= sold or not first() <= sold <= last():
                raise ValueError("Invalid property transaction dates for this tax year")
            treatment = "minimum" if _tax_year(bought) == _tax_year(sold) else "adjustable"
    elif kind == "electricity":
        monthly = _amount(facts["monthly_bill_pkr"], "monthly bill") if "monthly_bill_pkr" in facts else None
        annual = _amount(facts["annual_bill_pkr"], "annual bill") if "annual_bill_pkr" in facts else None
        if monthly is not None and annual is not None and annual < monthly:
            raise ValueError("Annual electricity bills are below the specified month's bill")
        if facts.get("consumer_class") not in ("commercial", "industrial", "domestic"):
            return "conditional", 0
        if facts["consumer_class"] == "domestic" and facts.get("on_atl_at_collection") is not False:
            return "conditional", 0
        # If the annual and monthly tests point in different directions, require review.
        if monthly is not None and annual is not None and facts.get("annual_bills_complete") is True:
            if annual <= paisa(rule["annual_bill_floor_limit_pkr"]) and monthly <= paisa(rule["monthly_bill_split_pkr"]):
                return "minimum", 0
            if annual > paisa(rule["annual_bill_floor_limit_pkr"]) and monthly > paisa(rule["monthly_bill_split_pkr"]):
                if "documented_over_threshold_tax_pkr" in facts:
                    component = _amount(facts["documented_over_threshold_tax_pkr"], "adjustable component")
                    if component > amount:
                        raise ValueError("Adjustable income tax exceeds total electricity income tax")
                    return ("partly_adjustable" if component < amount else "adjustable"), component
    elif kind == "cash_withdrawal":
        if facts.get("on_atl_at_collection") is not False or "daily_total_withdrawals_pkr" not in facts:
            return "conditional", 0
        if _amount(facts["daily_total_withdrawals_pkr"], "daily withdrawals") <= paisa(rule["daily_aggregate_threshold_pkr"]):
            return "conditional", 0
    if treatment == "final" and type(facts.get("on_atl_at_collection")) is not bool:
        return "conditional", 0
    if treatment == "final" and facts.get("on_atl_at_collection") is False:
        # A higher non-ATL deduction can contain a creditable excess under s.169(4).
        if facts.get("tenth_schedule_doubled") is True:
            if facts.get("filed_before_rule4_assessment") is True and "documented_tenth_schedule_excess_pkr" in facts:
                excess = _amount(facts["documented_tenth_schedule_excess_pkr"], "documented excess")
                if not excess or abs(2 * excess - amount) > 1:
                    raise ValueError("Amount is inconsistent with a 100% higher rate")
                return "partly_adjustable", excess
            return "conditional", 0
        if facts.get("tenth_schedule_doubled") is not False:
            return "conditional", 0
    return treatment, amount if treatment == "adjustable" else 0


def _year_docs(documents: list[dict]) -> list[dict]:
    selected = []
    seen = {}
    for doc in documents:
        if type(doc.get("tax_year")) is not int:
            raise ValueError("tax_year must be an integer")
        if doc["tax_year"] != year():
            continue
        doc_id = _id(doc.get("id"), "document id")
        if doc_id in seen and seen[doc_id] != doc:
            raise ValueError("Document ID reused with conflicting evidence")
        if doc_id not in seen:
            seen[doc_id] = doc
            selected.append(doc)
    return selected


def collect_withholding_tax(rows: list[CategorisedTransaction], documents: list[dict], rules: dict | None = None) -> dict:
    """Count documented adjustable components. See LEGAL.md for input evidence semantics."""
    if rules is None:
        rules = json.loads(resources.files("nisaab").joinpath("withholding_rules.json").read_text(encoding="utf8"))
    docs = _year_docs(documents)
    txs = {r.transaction.id: r.transaction for r in rows}
    if len(txs) != len(rows):
        raise ValueError("Duplicate transaction ID in withholding ledger")

    entries: dict[str,dict] = {}
    covered: dict[str,str] = {}
    refs: dict[str,str] = {}
    for doc in docs:
        if "reverses_deduction_id" in doc or not doc.get("evidence_ref") or not doc.get("deduction_id"):
            continue
        ref = _id(doc["evidence_ref"], "evidence_ref")
        explicit = _id(doc["deduction_id"], "deduction_id")
        if refs.setdefault(ref, explicit) != explicit:
            raise ValueError("Conflicting deduction IDs for the same evidence line")
    issue_periods: dict[tuple,list] = defaultdict(list)
    document_keys: dict[str,str] = {}
    corrections = []
    reversed_amounts: dict[str,int] = defaultdict(int)
    for doc in docs:
        if "reverses_deduction_id" in doc:
            _period(doc)
            corrections.append(doc)
            continue
        doc_id = _id(doc["id"], "document id")
        evidence = _id(doc["evidence_ref"], "evidence_ref") if "evidence_ref" in doc else None
        key = _id(doc.get("deduction_id", evidence or doc_id), "deduction_id")
        if evidence:
            if evidence in refs and "deduction_id" in doc and refs[evidence] != key:
                raise ValueError("The same evidence line was assigned conflicting deduction IDs")
            key = refs.setdefault(evidence, key)
        kind = doc["kind"]
        if kind not in rules:
            raise ValueError(f"Unknown deduction kind: {kind}")
        start, end = _period(doc)
        amount = _amount(doc["tax_withheld"], "tax_withheld")
        if not amount:
            raise ValueError("Deduction must be positive")
        facts = doc.get("facts", {})
        if not isinstance(facts, dict):
            raise ValueError("facts must be an object")
        treatment, component = _treatment(kind, rules[kind], facts, amount)
        owner = doc.get("taxpayer_match")
        if owner is not None and type(owner) is not bool:
            raise ValueError("taxpayer_match must be boolean")
        if key in entries:
            entry = entries[key]
            if (entry["kind"], entry["amount"], entry["treatment"], entry["adjustable_component"]) != (kind, amount/100, treatment, component/100):
                raise ValueError("Contradictory documents for the same deduction")
        else:
            entry = dict(rules[kind], deduction_id=key, kind=kind, amount=amount/100, treatment=treatment, tax_year=year(),
                         adjustable_component=component/100, documented_for_owner=False, sources=[], issues=[])
            entries[key] = entry
        entry["sources"].append("document:"+doc_id)
        entry["documented_for_owner"] |= bool(evidence and owner is True)
        if owner is False:
            entry["issues"].append("Evidence identifies another taxpayer")
        document_keys[doc_id] = key
        ids = doc.get("covers_transactions", [])
        if not isinstance(ids,list) or len(set(ids)) != len(ids):
            raise ValueError("covers_transactions must list distinct posting IDs")
        for tid in ids:
            if tid not in txs:
                entry["issues"].append("Missing covered transaction: "+str(tid))
                continue
            t = txs[tid]
            if tid in covered and covered[tid] != key:
                raise ValueError("Two deductions cover the same bank posting")
            covered[tid] = key
            bank_kind = _bank_kind(t.narration.upper())
            if (not t.debit or not start<=date.fromisoformat(t.date)<=end or
                bank_kind not in (kind,"unspecified") or REVERSAL.search(t.narration.upper())):
                entry["issues"].append("Check linked posting type, period and direction: "+tid)
            source = "transaction:"+tid
            if source not in entry["sources"]:
                entry["sources"].append(source)
        issuer = doc.get("issuer_ref")
        if issuer:
            account = doc.get("account_ref", "")
            for other, a, b, is_summary, other_account in issue_periods[kind,issuer]:
                if other==key or (account and other_account and account!=other_account):
                    continue
                if max(start,a) <= min(end,b) and (is_summary or doc.get("aggregate") is True):
                    for conflict in (other,key):
                        entries[conflict]["issues"].append("Possible overlap with issuer summary")
            issue_periods[kind,issuer].append((key,start,end,doc.get("aggregate") is True,account))

    for key,entry in entries.items():
        if sum(-txs[tid].cash for tid,k in covered.items() if k==key and txs[tid].debit) > paisa(entry["amount"]):
            entry["issues"].append("Covered debits exceed certified tax amount")
    unmatched_reversals = []
    line_review = []
    for t in txs.values():
        if t.id in covered or not first() <= date.fromisoformat(t.date) <= last():
            continue
        narration = t.narration.upper()
        kind = _bank_kind(narration)
        if kind is None:
            if _is_bundled(narration):
                line_review.append(dict(transaction_id=t.id, posting_amount=abs(t.cash)/100,
                                        reason="Obtain an itemized income-tax amount for this mixed tax posting."))
            continue
        if t.credit:
            # "DIVIDEND ... NET OF WHT": income paid after tax was taken off, not a refund of tax
            if re.search(r"\bNET\s+OF\b", narration):
                continue
            # An income-tax credit posting may reverse an earlier deduction. Never count a credit as a fresh withholding.
            unmatched_reversals.append((t,kind))
            continue
        key = "bank:"+t.id
        if key in entries:
            raise ValueError("Deduction ID collides with a bank posting key")
        rule=rules[kind]
        entries[key]=dict(rule, deduction_id=key, kind=kind, amount=t.debit, sources=["transaction:"+t.id], tax_year=year(),
                          adjustable_component=t.debit if rule["treatment"]=="adjustable" else 0.,
                          documented_for_owner=False, issues=[])

    reversal_keys = set()
    reversed_bank_ids = set()
    for doc in corrections:
        original = doc["reverses_deduction_id"]
        key = document_keys.get(original, original)
        if key not in entries:
            raise ValueError("Unknown original deduction for reversal")
        ref = _id(doc.get("evidence_ref",doc["id"]), "reversal evidence")
        event = (key,ref)
        amount = _amount(doc["tax_withheld"], "reversed income tax")
        if not amount: raise ValueError("Reversal amount must be positive")
        if event in reversal_keys:
            raise ValueError("Reversal evidence was assigned multiple document IDs")
        reversal_keys.add(event)
        matches = doc.get("covers_transactions",[])
        if not isinstance(matches,list) or len(set(matches))!=len(matches):
            raise ValueError("Reversal posting IDs must form a distinct list")
        amounts = 0
        for tid in matches:
            if tid in reversed_bank_ids or tid not in txs:
                raise ValueError("Unknown or duplicate reversal posting")
            t=txs[tid]
            if t.credit<=0 or not first()<=date.fromisoformat(t.date)<=last():
                raise ValueError("A reversal must reference an in-period credit")
            amounts+=t.cash
            reversed_bank_ids.add(tid)
        if matches and amounts!=amount:
            raise ValueError("Reversal documents and linked credits disagree")
        reversed_amounts[key]+=amount
        entries[key]["sources"].extend(["document:"+doc["id"]]+["transaction:"+tid for tid in matches])
    # An unlinked bank debit can be inside a certificate even when no matching
    # ID was provided. Keep it visible but avoid adding it to a second total.
    certified_kinds = {e["kind"] for e in entries.values()
                        if any(source.startswith("document:") for source in e["sources"])}
    for entry in entries.values():
        if (entry["kind"] in certified_kinds and
            all(s.startswith("transaction:") for s in entry["sources"])):
            entry["issues"].append("Check possible overlap with documentary evidence of this tax type")
    alerts=[]
    for t,kind in unmatched_reversals:
        if t.id not in reversed_bank_ids:
            alerts.append({"transaction_id":t.id,"amount":t.credit,"kind":kind,
                           "reason":"Unlinked credit mentioning withholding; check against deductions and link any reversal."})
            for entry in entries.values():
                if kind=="unspecified" or entry["kind"] in (kind,"unspecified"):
                    entry["issues"].append("Unresolved possible tax reversal: "+t.id)
    total = provisional = 0
    for key,entry in entries.items():
        gross = paisa(entry["amount"])
        reversed_tax = reversed_amounts[key]
        if reversed_tax>gross:
            raise ValueError("Reversals exceed original withholding")
        # For a split component the credit could reverse either part. Hold it for review.
        if reversed_tax and entry["treatment"]=="partly_adjustable":
            entry["issues"].append("Determine which component was reversed")
        available=max(0,paisa(entry["adjustable_component"])-reversed_tax)
        entry.update(reversed_amount=reversed_tax/100,net_amount=(gross-reversed_tax)/100,claimable_amount=0.)
        entry["issues"]=sorted(set(entry["issues"]))
        if entry["issues"]:
            entry["status"]="review_conflict"
        elif not gross-reversed_tax:
            entry["status"]="reversed"
        elif entry["treatment"] in ("unknown","conditional") or not entry["verified"]:
            entry["status"]="review_treatment"
        elif not entry["documented_for_owner"]:
            entry["status"]="evidence_needed"
            provisional+=available
        elif available:
            entry["status"]="documented_adjustable"
            entry["claimable_amount"]=available/100
            total+=available
        else:
            entry["status"]="separate_regime"
    return dict(deductions=list(entries.values()),claimable=total/100,provisional_adjustable=provisional/100,
                reversal_review=alerts,evidence_review=line_review,review_required=bool(alerts or line_review) or any(
                    e["status"] in ("review_conflict","review_treatment","evidence_needed") for e in entries.values()))
