# TY2027 withholding and wealth-statement legal basis

Reviewed on 26 November 2026 for Pakistani salaried individuals and sole proprietors using the normal tax year. Section 74(1) makes TY2027 run from 1 July 2026 through 30 June 2027. The legal version reviewed is FBR’s consolidation through 30 June 2026. Recheck intervening amendments and the final TY2027 return before filing. The engine uses actual federal income tax in PKR. It does not calculate hypothetical withholding, authenticate evidence, access an IRIS account, submit a return or determine a refund entitlement.

## Sources

1. [FBR Income Tax Ordinance, 2001, amended through 30 June 2026](https://download1.fbr.gov.pk/Docs/2026724177725705IncomeTaxOrdinanace2001.pdf). Page references below are physical PDF pages starting at 1. Earlier text reproduced in amendment footnotes can differ from the operative provision.
2. [TY2027 withholding card](https://download1.fbr.gov.pk/Docs/202681113864992WithholdingTaxRatesCard2027.pdf). The card identifies sections and rate schedules. The Ordinance determines legal treatment. The [National Assembly list of Acts](https://na.gov.pk/en/print_act.php) records the Finance Act 2026, Act XLIII of 2026, dated 26 June.
3. [IRIS public portal](https://iris.fbr.gov.pk/) provides withholding, wealth-statement and return help. [FBR guidance](https://fbr.gov.pk/dg-withholding-taxes/174298/174299) identifies MIS → Tax Payments and Maloomat as sources of taxpayer-specific records for many sections. The [PRAL Normal IT Return User Manual v1.1](https://e.fbr.gov.pk/SOP/IRIS/Iris_UGD_ITR_Urdu.pdf), printed pp55–56 and 111–114, illustrates adjustable-tax entry and wealth reconciliation using TY2026 screens. UI codes for the final TY2027 return have not been assumed.

## Decision table

|Collection|Authority in Ordinance / PDF pages|Supported treatment|
|---|---|---|
|Salary|149(1), 168(1)–(2), pp333,376|Employee’s documented, actual payroll income tax is adjustable. Use the amount actually withheld after payroll adjustments.|
|Telephone and internet|236(1)–(4), 168(2), pp500,376|Documented subscriber advance income tax is adjustable. Exclude sales tax, excise and service charges.|
|Cash withdrawal|231AB(1), pp491–492|Bank collection is adjustable. The non-ATL trigger is more than PKR 50,000 aggregate daily withdrawals. The TY2027 card gives 0.8%. Document both the daily total and historical non-ATL status before including the credit.|
|Vehicle purchase, registration or transfer|231B(1)–(5), especially (5), pp492–493|Federal advance income tax is adjustable. Link a registration/transfer document and identify the federal tax line.|
|Vehicle token|234(1), (5), p497|Federal income tax collected with token tax is adjustable. Provincial motor tax and other charges are excluded.|
|Electricity|235(1), (3), (4)(a)–(b), pp498–499|For non-companies the statute sets an annual bill threshold of PKR 360,000 for minimum tax and addresses the monthly bill above PKR 30,000 for adjustment. Domestic ATL consumers are excluded from collection. The module holds ambiguous or incomplete annual cases for review and counts a supported adjustable component only.|
|Bank-deposit profit|7B(1)–(3), 8(1), 151(1)(b), (3), pp60,64–65,335–336|For ordinary nonexempt resident deposit income with a complete annual qualifying total, the section 7B regime is final through PKR 5 million. Above this threshold section 151(3) ordinarily creates a minimum on the profit for an individual. Review exemptions, special products and excess withholding separately.|
|Dividends|5(1)–(3), 8(1), 150, pp55,64–65,335|Ordinary taxable section 5 dividends have a separate final charge. The implementation requires case facts.|
|Property sale|236C(1) second proviso and (2) with proviso, p503|For an ordinary resident seller, purchase and sale in the same tax year attract minimum treatment. Sales in a later tax year are ordinarily adjustable. The specified nonresident POC/NICOP/CNIC and FCVA/NRVA case can be final. Nonresident cases are referred for review.|

Section 169(4), p381, creates a specific exception where a final-tax payment carried a Tenth Schedule rate 100% higher than the First Schedule rate. The excess can be adjustable if the return is filed before finalization of assessment under rule 4. Record proof of the excess and filing condition. The ordinary final portion remains outside general adjustable credits. Section 168(5) and section 170 govern excess credits and refund procedures. Minimum tax creates a floor for the relevant income. It remains visible in the register even when excluded from general adjustable tax.

## Evidence inputs

Use the masked ID of the actual evidence line in `evidence_ref`. Set `taxpayer_match: true` after checking that the filer is the person from whom tax was collected. Eligible evidence can be a section 164 certificate and receipt/equivalent, the income-tax line on an attributed bill, a salary certificate or a taxpayer-specific IRIS record. Use `tax_withheld` for federal income tax only. A document may be an aggregate certificate. The imported amount and attribution are assertions the caller must substantiate. No raw CNIC, bank-account number or subscriber name is required.

```json
{"id":"july-phone","tax_year":2027,"kind":"phone","tax_withheld":150,"taxpayer_match":true,"evidence_ref":"bill-a-line-1"}
```

This supported example yields PKR 150 of documented adjustable income tax. Omitting the two evidence fields yields PKR 150 provisional only. Bank narration alone does not establish a documented claim. Unknown WHT, including mixed GST/FED or combined bill charges, needs the original source’s breakdown.

Use `deduction_id` for independent documents describing the same deduction, and `covers_transactions` for bank IDs already included on a certificate. For annual and monthly certificates retain a masked `issuer_ref`, `account_ref`, `period_start`, `period_end`, and `aggregate: true` for the summary. Known issuer/period overlaps enter review. Documents lacking common identities, references and covered periods may still overlap and require reconciliation. No automatic matching based solely on equal amounts.

Use `reverses_deduction_id` with a positive `tax_withheld` for a documented return of withholding. Link the corresponding credit posting IDs in its `covers_transactions`. Returned amounts reduce the original amount. An unlinked credit mentioning withholding suspends affected claims pending review. Contradictory certificates and over-reversals are rejected. Do not enter a reversal twice if the supplied certificate already reports net tax after reversal.

The optional `facts` object supports:

- `special_or_disputed` sends an item to case review.
- `on_atl_at_collection`, `daily_total_withdrawals_pkr` are both required for an ordinary cash-withdrawal claim. Use status at collection. FBR rule 81B(2B) also permits late filers to enter the ATL through an IRIS undertaking in qualifying circumstances. [SRO 2097(I)/2026, 10 November 2026](https://download1.fbr.gov.pk/SROs/202611101511326308SRO2097of2026.pdf).
- `ordinary_resident_taxable_deposit`, `annual_profit_complete`, `annual_qualifying_profit_pkr` establish the ordinary bank-deposit branch.
- `ordinary_taxable_s5_dividend` establishes an ordinary taxable dividend. For a non-ATL final deduction, use `on_atl_at_collection: false`, `tenth_schedule_doubled`, `filed_before_rule4_assessment`, and `documented_tenth_schedule_excess_pkr` for the section 169(4) exception. The documented excess must be consistent with a doubled rate.
- `ordinary_resident_seller`, `acquired_on` and `sold_on` determine the normal property-sale branch. Dates use ISO year-month-day format.
- `consumer_class`, `on_atl_at_collection` for domestic supply, `annual_bills_complete`, `annual_bill_pkr`, `monthly_bill_pkr`, and `documented_over_threshold_tax_pkr` support the electricity split. Confirm the supporting allocation. Mixed annual/monthly thresholds, incomplete bills and unusual categories require review.

## Wealth and remittances

Section 116(2), p254, requires a resident individual filing an income-tax return to furnish wealth and reconciliation statements. Section 111(1), p230, addresses unexplained credits, assets or expenditure when their nature/source is inadequately explained. A discrepancy in the model is a question for the filer. It does not establish an assessment. Section 111(4), p232, limits a specific protection to qualifying foreign exchange, with conditions including normal banking channels, no more than PKR 5 million in the tax year, scheduled-bank encashment into rupees and bank certification. A remittance narration by itself does not establish this protection or exemption of the underlying income.
