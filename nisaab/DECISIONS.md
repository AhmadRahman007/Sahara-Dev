# Accounting, model and deployment decisions

## Period and wealth

The analysis covers one resident individual's normal TY2027 in PKR. Opening wealth is the balance brought forward at 1 July 2026. Closing wealth uses the supplied common cutoff through 30 June 2027. An interim run carries a visible review notice, requires dated withholding evidence and rejects facts that assume completed annual totals. The caller must establish residence, profile eligibility, ownership and source-document authenticity. The software does not log into a taxpayer’s account.

Net wealth equals bank balances plus physical cash and assets less liabilities. Inputs use PKR and support paisa. Calculations use integer paisa. Bank overdrafts may be negative. Values for cash, asset cost and liability balances must be nonnegative. The asset register must use a consistent carrying basis. A principal loan or repayment changes cash and another balance-sheet item. The same applies to purchases, investments and cash withdrawals. A disposal changes net wealth by proceeds less carrying cost. An unknown carrying cost leaves a provisional zero gain and a review item.

The bank records and independently stated wealth serve different purposes. A complete bank statement can still leave a wealth difference. A balance mismatch, a marked incomplete statement, or a broken running balance suspends numerical gap suggestions. An absent account unknown to both balances and postings cannot always be detected. Cash spending, receipts, inventory and other off-bank changes require independent evidence. For a shop, gross bank collections alone cannot establish net business profit. Reconcile them to the business schedule and use documented allocations to avoid double counting. Manual entries and deductions must each refer to the correct period and original evidence.

## Classification and transfers

The CNN learns from synthetic profiles plus a masked public development corpus. The linear baseline receives the same training examples and the same direction restriction. Training-only surface variations and capped repetition of curated development rows help the model see short or generic narrations. The original public test is a previously inspected regression set. A separately sourced external exhibit set is reserved for evaluation. Documents are separated across all three partitions. Banks and common transaction labels may recur. Full split definitions, leakage checks and statistical limitations are in reports/model_protocol.md.

The shipped review policy looks for explicit descriptions and checks model scores and vocabulary support. A generic payment rail alone seldom identifies the purpose. Sensitive categories such as gifts, loans, investments, asset purchases and own-account transfers need corroboration. With insufficient evidence, the provisional ledger uses the directional residual category and preserves the suggestion and reason. A rule match is deterministic. The underlying CNN score does not authenticate any transaction.

The matcher proposes a one-to-one assignment between an owner’s different accounts. Dates may differ by up to three days; debits may exceed credits by up to PKR 50. Strong reference or ownership evidence is required and ties and weak same-day transfer candidates enter review. A fee difference is provisional until supported. An explicit pair can be supplied with an evidence ID. A user override or allocation can prevent automatic pairing.

## Withholding and review

Tax-year-specific legal treatment is recorded alongside evidence requirements and official sources in LEGAL.md and the packaged rules file. A legally adjustable rule alone does not establish that the filer paid a particular amount. Nisaab distinguishes a documented owner-matched deduction from a provisional entry, a separate tax regime, a mixed charge and an unresolved reversal. Thresholds, special cases, and later amendments require the scope checks described in LEGAL.md. The engine evaluates recorded income tax rather than deriving amounts from a guessed rate.

Risk flags prioritize questions for the preparer. A wealth difference can indicate missing statements or incomplete evidence. Review thresholds for deposits, household spending and recurring round credits are engineering heuristics. No statistical estimate of FBR audit selection is produced. A foreign remittance requires source and banking evidence.

## Gap explanations and release evidence

Only evidence-supported amounts enter numerical search. A matched transfer, documented allocation or already-booked evidence component cannot be reused as an unexplained expense. A relabelled existing inflow can warrant documentary review while its arithmetic effect remains zero. A bounded beam search ranks improving combinations by residual and confirmation cost. Truncation is exposed in the response. Suggestions do not modify the ledger. Confirm a supported adjustment in the next request with its own references.

The synthetic omission benchmark tests identifiable scenarios and tracks exact explanations or appropriate documentation/coverage responses. Performance on public documents measures narration classification. Real paired-account and full household wealth ground truth are still needed to establish end-to-end results. Aggregate metrics should be interpreted alongside per-bank, per-class and review-coverage data.

The source can train a PyTorch CNN or a NumPy implementation with independently coded gradients. Optimizers and epoch counts differ. Shipped results identify the path that ran. The local portable training/export run provides no native PyTorch training or PyTorch-to-ONNX parity result. The inference wheel embeds model assets; reproduction requires the source distribution.
