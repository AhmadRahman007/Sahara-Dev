# Local integration contract

```python
import json
from pathlib import Path
from nisaab import analyse_wealth_statement

request = json.loads(Path("examples/input.json").read_text(encoding="utf-8"))
result = analyse_wealth_statement(**request)
```

`analyse_wealth_statement(statements, opening_wealth, documents)` accepts JSON-compatible Python values for one owner. Monetary values are PKR with up to two decimal places. Use distinct masked identifiers to link records. Names, identity numbers and full bank account numbers are unnecessary. Preserve source documents in the calling application so each evidence reference can be inspected.

## Statements and wealth

|Object|Required values|Optional values and behavior|
|---|---|---|
|Each statement|`account_id`, `opening_balance`, `closing_balance`, `transactions`|Supply `currency: "PKR"` and `complete: false` where applicable. Only PKR is supported. All statements must share the same owner and reporting cutoff.|
|Each transaction|`id`, `date`, `narration`, `debit`, `credit`|One positive side. Dates in posting order, ISO YYYY-MM-DD. `balance` is the balance after that posting. IDs are unique across accounts.|
|`opening_wealth`|`opening`, `closing`|Optional `tax_year` (2027), `taxpayer_type` (`salaried` or `sole_proprietor`), `closing_date` (defaults to 2027-06-30) and `context`.|
|Each wealth snapshot|`cash`, `assets`, `liabilities`|The two registers map an asset or liability alias to a positive or zero carrying amount. Bank balances belong in the statements. An empty register declares no such positions.|

Set `complete: false` for an incomplete account and provide independent balances if available. Never enter zero solely to override a missing value. For interim analysis, provide a cutoff in TY2027 and dated documents or certificate periods ending by that date.

## Evidence and decisions

The optional `opening_wealth.context` supports the following inputs.

|Field|Meaning|
|---|---|
|`category_overrides`|Map a transaction ID to a category in nisaab/categories.py. Incompatible directions or unknown IDs raise a validation error.|
|`confirmed_transfers`|Each object gives `debit_id`, `credit_id`, and `evidence_id`. Both postings must belong to different accounts and meet the supported date/fee limits.|
|`sale_costs`|Map the ID of an asset sale to its supported carrying cost.|
|`posting_allocations`|Map a posting ID to components. Each needs positive `amount`, `evidence_id` and `kind` of `income`, `expense`, `capital` or `sale`. A sale component also needs `carrying_cost`. Components must sum to the posting's absolute amount.|
|`off_statement_entries`|Each object supplies `id`, ISO `date`, `evidence_id`, positive `amount` and `kind`. Kinds include `cash_income`, `cash_expense`, `noncash_gift_received`, `noncash_gift_given`, `inheritance`, `business_profit`, `business_loss`, `payroll_withholding_grossup` and `payroll_withholding_expense`.|
|`gap_evidence`|Each proposed correction has a `transaction_id`, candidate `kind`, positive supported `amount` and `evidence_id`. Give the independently documented amount. Enter an approved change once through allocations, registers or off-statement entries.|
|`acquisitions`|Each object supplies `asset_id`, `amount` and any `funding_ids` linking postings. An increase without documented payment prompts review.|
|`individual_credit_ids`, `business_net_income`, `last_year_closing`, `gap_threshold`|Additional facts for the risk checks. The prior-year closing amount is net wealth. The gap threshold sets review severity.|

For example, a bank debit covering loan principal and interest may have a `capital` component and an `expense` component. Record each positive component once and attach its evidence ID. A cash withdrawal alone shifts money into physical cash. A later supported purchase made from that cash belongs in the cash records.

## Withholding documents

Supply `id`, `kind`, integer `tax_year` and `tax_withheld` as the separate federal income-tax component. Supported kinds and case-specific `facts` are listed in LEGAL.md. A masked `evidence_ref` and `taxpayer_match: true` convey that the caller verified the evidence and the owner. Use `deduction_id` for repeated evidence of one deduction, `covers_transactions` for covered bank posting IDs, and `issuer_ref`, `account_ref`, paired `period_start` and `period_end` and `aggregate` to disambiguate cumulative certificates. Provide dated reversal evidence with `reverses_deduction_id` where applicable. A periodic document and its underlying postings can represent the same tax. Equal amounts alone do not prove identity. The service can flag identifiable overlaps; the caller must review uncertain ones.

## Output

|Key|Interpretation|
|---|---|
|`ledger`|Original transaction plus category, source, confidence, matched counterpart and review metadata. On an abstention, retain `suggested_category`, `alternative` and `reason` when presenting the row.|
|`reconciliation`|Opening wealth, expected/observed closing wealth and signed gap = observed − expected. Signed line amounts measure net wealth changes; summary outflow amounts are positive. Lines carry transaction, evidence and manual-entry IDs as applicable. `review` and `review_items` record uncertainties.|
|`withholding`|Deduction details with legal section, treatment, evidence status and claimable component. `claimable` totals supported documented credits. `provisional_adjustable` and review lists identify incomplete evidence.|
|`risk`|Overall severity and reasons with references. Severity prioritizes human review.|
|`gap_explanations`|Observed gap, evidence requests, coverage issues, evidence issues, arithmetic status and up to three improving alternative sets. For a proposed item, remaining gap = original gap − sum of effects. `search_truncated` indicates pruning and `changed_ledger` stays false.|
|`bank_coverage`|Accounts with incomplete evidence, inconsistent movements or running balances, plus the amount and supporting references when available. Empty means the supplied bank checks produced no discrepancies.|
|`period`|Tax year, start, end and interim flag.|

Invalid or inconsistent inputs raise validation exceptions such as ValueError, KeyError or TypeError. The CLI reports errors to stderr and returns status 2 for handled input errors. A FastAPI adapter can translate these into field-specific validation responses. Private statement parsing, evidence storage, authentication and submission to IRIS belong to the host application.

## Review and confirmation in version 0.3

Every ledger posting carries a `posting_fingerprint` for the exact imported posting. The `review_queue` lists the posting count, group count and separate debit and credit totals for pending category decisions. It groups by account alias, direction, and narration with only whitespace and case normalized. References, punctuation, dates, amounts and individual IDs remain available. One group can contain payments with different purposes.

Each pending posting includes two direction-compatible `review_options` from the separate TF-IDF model. The `logit` is a model ranking score. These suggestions do not set a category, justify a tax credit or change a reconciliation. To record an individual decision, send its ID, a category consistent with its direction, a masked evidence reference, and the fingerprint returned for that posting.

```python
item = result["review_queue"]["groups"][0]["postings"][0]
context["category_decisions"] = {
    item["transaction_id"]: {
        "category": "salary",
        "evidence_id": "payslip-july",
        "expected_posting": item["posting_fingerprint"],
    }
}
```

This example assumes a credit and a payslip that identifies it as salary. The calling app retains the evidence and persists the decision under the same owner. Resubmit it on the next analysis. A changed posting or contradictory override raises a validation error. Other members of the group remain pending. Use `confirmed_transfers` to establish both sides of an own-account transfer. Bank coverage warnings and withholding evidence requests are separate from the category review queue.
