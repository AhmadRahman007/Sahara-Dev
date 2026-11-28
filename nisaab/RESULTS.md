# Nisaab evaluation

CNN training backend: NumPy. Seeds: [17, 31, 73]. Sample SD across independent initializations. Checkpoint fixed to first seed before evaluation.

Generator split (start seed, number of people): {'train': (1000, 48), 'validation': (5000, 10), 'test': (9000, 16)}. Public set: 57 masked postings.

|Dataset|Model|Accuracy|Macro-F1, fixed categories|
|---|---|---:|---:|
|Synthetic|keyword|0.9078|0.8408|
|Synthetic|tfidf|0.9400|0.9340|
|Synthetic|CNN|0.9379 ± 0.0103|0.9122 ± 0.0069|
|Frozen public|keyword|0.9825|0.1803|
|Frozen public|tfidf|0.9298|0.2119|
|Frozen public|CNN|0.8363 ± 0.0664|0.1991 ± 0.0099|
|External exhibits|keyword|0.9718|0.1939|
|External exhibits|tfidf|0.9531|0.2120|
|External exhibits|CNN|0.6714 ± 0.1671|0.1620 ± 0.0180|

## Automatic decisions and human review

|Dataset|Postings|Automatically classified|Correct among automatic|Sent for review|
|---|---:|---:|---:|---:|
|synthetic|1584|802|802|782|
|public_regression|57|41|41|16|
|external|213|47|47|166|
|prospective|10|0|0|10|

## Review workload

|Dataset|Pending postings|Groups to inspect|First suggestion correct|Correct among two suggestions|
|---|---:|---:|---:|---:|
|synthetic|782|782|687|724|
|public_regression|16|7|15|16|
|external|166|27|156|164|
|prospective|10|5|10|10|

Groups are for navigation. Every posting requires its own confirmation. The TF-IDF suggestions are advisory. Recurring bank templates and masked references may reduce the number of groups in these specimens.

## Comparison with version 0.2

|Reused set|Previously automatic|Currently automatic|Previously correct among automatic|Currently correct among automatic|
|---|---:|---:|---:|---:|
|synthetic|824|802|824|802|
|public_regression|42|41|42|41|
|external|10|47|10|47|

The stricter reversal and ambiguity checks can send more rows for review in some sets. The automatic decisions and reviewer suggestions are scored separately.

The prospective file comes from a separate source reserved for this release. The older public sets are regression benchmarks. Deployment-seed single-posting accuracy on the new source follows.

|Model|Accuracy|
|---|---:|
|keyword|1.0000|
|tfidf|1.0000|
|numpy_cnn|1.0000|

## Per-category F1 and support

CNN column uses the preselected first seed. metrics.json contains all seed-level reports, bank-level reports and integer confusion matrices (true rows, predicted columns; order below). Public macro-F1 uses the full label list; unsupported classes score zero.

|Dataset|Category|Support|Keywords|TF-IDF|CNN|
|---|---|---:|---:|---:|---:|
|Synthetic|salary|70|0.9394|0.7442|0.8421|
|Synthetic|business_receipt|603|0.9531|0.9544|0.9659|
|Synthetic|bank_profit|22|0.9268|0.9268|0.8837|
|Synthetic|dividend|33|0.8814|0.8814|0.8814|
|Synthetic|asset_sale_proceeds|20|0.9744|0.9744|0.9744|
|Synthetic|gift_received|31|0.9492|0.9492|0.9492|
|Synthetic|loan_received|29|0.9259|0.9259|0.9259|
|Synthetic|foreign_remittance|31|0.9836|0.9836|0.9836|
|Synthetic|refund|23|0.0000|0.9778|0.9302|
|Synthetic|other_in|27|0.3418|0.9200|0.6866|
|Synthetic|household_expense|23|0.5625|0.9778|0.9778|
|Synthetic|utility_bill|27|1.0000|1.0000|1.0000|
|Synthetic|tax_paid|29|0.9643|0.9062|0.7632|
|Synthetic|zakat|28|0.9231|0.9231|0.8525|
|Synthetic|donation|29|0.9643|0.9643|0.9643|
|Synthetic|asset_purchase|29|0.9057|0.9057|0.9057|
|Synthetic|gift_given|28|0.9434|0.9434|0.9434|
|Synthetic|loan_given_or_repaid|30|0.9474|0.9474|0.9474|
|Synthetic|investment|29|0.8846|0.8846|0.8846|
|Synthetic|cash_withdrawal|30|0.9474|0.9474|0.9474|
|Synthetic|other_out|29|0.5800|0.9508|1.0000|
|Synthetic|own_transfer|384|1.0000|0.9600|1.0000|
|Frozen public|salary|0|0.0000|0.0000|0.0000|
|Frozen public|business_receipt|0|0.0000|0.0000|0.0000|
|Frozen public|bank_profit|0|0.0000|0.0000|0.0000|
|Frozen public|dividend|0|0.0000|0.0000|0.0000|
|Frozen public|asset_sale_proceeds|0|0.0000|0.0000|0.0000|
|Frozen public|gift_received|0|0.0000|0.0000|0.0000|
|Frozen public|loan_received|0|0.0000|0.0000|0.0000|
|Frozen public|foreign_remittance|0|0.0000|0.0000|0.0000|
|Frozen public|refund|1|0.0000|1.0000|1.0000|
|Frozen public|other_in|14|0.9655|1.0000|0.9231|
|Frozen public|household_expense|0|0.0000|0.0000|0.0000|
|Frozen public|utility_bill|0|0.0000|0.0000|0.0000|
|Frozen public|tax_paid|8|1.0000|0.7692|0.7692|
|Frozen public|zakat|0|0.0000|0.0000|0.0000|
|Frozen public|donation|0|0.0000|0.0000|0.0000|
|Frozen public|asset_purchase|0|0.0000|0.0000|0.0000|
|Frozen public|gift_given|0|0.0000|0.0000|0.0000|
|Frozen public|loan_given_or_repaid|0|0.0000|0.0000|0.0000|
|Frozen public|investment|0|0.0000|0.0000|0.0000|
|Frozen public|cash_withdrawal|22|1.0000|0.9362|0.9362|
|Frozen public|other_out|12|1.0000|0.9565|0.6667|
|Frozen public|own_transfer|0|0.0000|0.0000|0.0000|
|External exhibits|salary|0|0.0000|0.0000|0.0000|
|External exhibits|business_receipt|0|0.0000|0.0000|0.0000|
|External exhibits|bank_profit|3|1.0000|1.0000|1.0000|
|External exhibits|dividend|0|0.0000|0.0000|0.0000|
|External exhibits|asset_sale_proceeds|0|0.0000|0.0000|0.0000|
|External exhibits|gift_received|0|0.0000|0.0000|0.0000|
|External exhibits|loan_received|0|0.0000|0.0000|0.0000|
|External exhibits|foreign_remittance|0|0.0000|0.0000|0.0000|
|External exhibits|refund|0|0.0000|0.0000|0.0000|
|External exhibits|other_in|19|1.0000|0.7742|0.7742|
|External exhibits|household_expense|0|0.0000|0.0000|0.0000|
|External exhibits|utility_bill|0|0.0000|0.0000|0.0000|
|External exhibits|tax_paid|6|0.2857|0.9091|0.2857|
|External exhibits|zakat|0|0.0000|0.0000|0.0000|
|External exhibits|donation|0|0.0000|0.0000|0.0000|
|External exhibits|asset_purchase|0|0.0000|0.0000|0.0000|
|External exhibits|gift_given|0|0.0000|0.0000|0.0000|
|External exhibits|loan_given_or_repaid|0|0.0000|0.0000|0.0000|
|External exhibits|investment|1|0.0000|0.0000|0.0000|
|External exhibits|cash_withdrawal|42|1.0000|0.9882|0.9767|
|External exhibits|other_out|142|0.9793|0.9930|0.9403|
|External exhibits|own_transfer|0|0.0000|0.0000|0.0000|

## Public error inspection

- Allied, CNN accuracy 0.6000. Most frequent errors (count, true, predicted): [(6, 'other_out', 'zakat'), (2, 'other_in', 'own_transfer')].
- Bank Alfalah, CNN accuracy 0.9189. Most frequent errors (count, true, predicted): [(3, 'tax_paid', 'cash_withdrawal')].
- Askari Bank, CNN accuracy 0.9116. Most frequent errors (count, true, predicted): [(13, 'other_out', 'gift_given'), (3, 'tax_paid', 'donation')].
- BankIslami, CNN accuracy 0.5000. Most frequent errors (count, true, predicted): [(6, 'other_in', 'gift_received'), (2, 'other_out', 'utility_bill'), (1, 'tax_paid', 'cash_withdrawal'), (1, 'other_out', 'cash_withdrawal')].
- Faysal Bank, CNN accuracy 0.4000. Most frequent errors (count, true, predicted): [(1, 'tax_paid', 'donation'), (1, 'other_in', 'own_transfer'), (1, 'investment', 'gift_given')].
- HBL, CNN accuracy 1.0000. Most frequent errors (count, true, predicted): [].
- training: 58 postings from 4 documents. Bank counts: {'Allied': 14, 'National Bank of Pakistan': 5, 'MCB': 16, 'HBL': 13, 'Meezan': 10}.
- public_regression: 57 postings from 2 documents. Bank counts: {'Allied': 20, 'Bank Alfalah': 37}.
- external: 213 postings from 4 documents. Bank counts: {'HBL': 7, 'BankIslami': 20, 'Askari Bank': 181, 'Faysal Bank': 5}.

External accuracy after giving each bank/narration/direction/label pattern equal weight: {'keyword': 0.8787878787878788, 'tfidf': 0.8484848484848485, 'numpy_cnn': 0.7272727272727274} (33 patterns). Compare with the posting-weighted headline before drawing conclusions from repeated descriptions.

The examples cluster around recurring cheque, transfer, fee and withdrawal descriptions; the bank-style synthetic holdout shares category keywords with training. Neither set establishes general performance for salaried people or shops.

Transfer pairing, synthetic: {'correct': 192, 'proposed': 192, 'known_pairs': 192, 'precision': 1.0, 'recall': 1.0}. Public: unmeasurable because the specimens do not identify linked account owners or true pairs.
Maximum absolute ledger gap with known generator labels/pairs and independently constructed snapshots: PKR 0.0.

Export check: {'runtime': '1.21.0', 'backend': 'NumPy vs ONNX Runtime', 'examples': 100, 'max_abs_logit_difference': 3.814697265625e-06, 'batch_errors': {'1': 2.384185791015625e-06, '7': 2.86102294921875e-06, '100': 3.814697265625e-06}, 'onnx_bytes': 24075}.

## Hidden-evidence benchmark

|Omission|Eligible cases|Top 1|Top 3|Documentation recall|Mean absolute residual PKR|
|---|---:|---:|---:|---:|---:|
|cash_with_receipt|13|1.0000|1.0000|1.0000|0.00|
|cash_without_receipt|12|0.0000|0.0000|1.0000|15489.75|
|omitted_asset_with_invoice|12|1.0000|1.0000|1.0000|0.00|
|missing_bank_statement|15|0.0000|0.0000|0.0000|652135.27|
|unlabelled_gift|14|0.0000|0.0000|1.0000|0.00|
|joint_cash_and_asset|12|1.0000|1.0000|1.0000|0.00|
|unrelated_gap|15|0.0000|0.0000|0.0000|23353.13|
|balanced_control|15|0.0000|0.0000|0.0000|0.00|

Each hit requires a matching set of transaction IDs, explanation kinds and amounts. An account omission requires a coverage warning. An unlabelled gift needs a documentation question. A missing receipt or unrelated gap should often produce no arithmetic suggestion. Top-k and documentary recall use eligible cases within each scenario as their denominator. gap_metrics.json records attempted and eligible cases, abstention, coverage detection and initial gap.

## Verification

Test runner: unittest.

PyTorch training and PyTorch-to-ONNX parity were not executed in this build. The portable graph was trained with analytic gradients in NumPy.

### accounting_edges

```text
test_asset_payment_cannot_include_its_expense_component (tests.test_accounting_edges.AccountingEdges.test_asset_payment_cannot_include_its_expense_component) ... ok
test_confirmation_retains_evidence_in_real_api (tests.test_accounting_edges.AccountingEdges.test_confirmation_retains_evidence_in_real_api) ... ok
test_gift_cannot_be_rebooked_as_inheritance_from_same_evidence (tests.test_accounting_edges.AccountingEdges.test_gift_cannot_be_rebooked_as_inheritance_from_same_evidence) ... ok
test_income_split_is_not_neutralising_turnover_for_profit (tests.test_accounting_edges.AccountingEdges.test_income_split_is_not_neutralising_turnover_for_profit) ... ok
test_manual_income_and_identical_bank_evidence_cannot_both_count (tests.test_accounting_edges.AccountingEdges.test_manual_income_and_identical_bank_evidence_cannot_both_count) ... ok
test_net_pay_grossup_is_an_equal_pair (tests.test_accounting_edges.AccountingEdges.test_net_pay_grossup_is_an_equal_pair) ... ok
test_undervalued_acquisition_does_not_suppress_the_snapshot_difference (tests.test_accounting_edges.AccountingEdges.test_undervalued_acquisition_does_not_suppress_the_snapshot_difference) ... ok

----------------------------------------------------------------------
Ran 7 tests in 0.005s

OK
```

### api_period

```text
test_incomplete_bank_suppresses_arithmetic_guess (tests.test_api_period.ReportingPeriod.test_incomplete_bank_suppresses_arithmetic_guess) ... ok
test_interim_accepts_an_attributed_deduction_before_close (tests.test_api_period.ReportingPeriod.test_interim_accepts_an_attributed_deduction_before_close) ... ok
test_interim_prevents_claim_using_future_annual_totals (tests.test_api_period.ReportingPeriod.test_interim_prevents_claim_using_future_annual_totals) ... ok
test_posting_beyond_cutoff (tests.test_api_period.ReportingPeriod.test_posting_beyond_cutoff) ... ok
test_undated_and_future_certificates (tests.test_api_period.ReportingPeriod.test_undated_and_future_certificates) ... ok
test_usd_statement_is_rejected (tests.test_api_period.ReportingPeriod.test_usd_statement_is_rejected) ... ok

----------------------------------------------------------------------
Ran 6 tests in 1.069s

OK
```

### classifier_robustness

```text
test_consequential_spelling_stays_provisional (tests.test_classifier_robustness.RobustDescriptions.test_consequential_spelling_stays_provisional) ... ok
test_exact_fee_and_ref_no_remain_recognizable (tests.test_classifier_robustness.RobustDescriptions.test_exact_fee_and_ref_no_remain_recognizable) ... ok
test_mixed_evidence_does_not_yield_to_confident_cnn (tests.test_classifier_robustness.RobustDescriptions.test_mixed_evidence_does_not_yield_to_confident_cnn) ... ok
test_multiple_errors_and_short_abbreviations_do_not_activate_rule (tests.test_classifier_robustness.RobustDescriptions.test_multiple_errors_and_short_abbreviations_do_not_activate_rule) ... ok
test_unique_single_edit_and_exact_companion_tokens (tests.test_classifier_robustness.RobustDescriptions.test_unique_single_edit_and_exact_companion_tokens) ... ok

----------------------------------------------------------------------
Ran 5 tests in 0.003s

OK
```

### core

```text
test_conflicting_reference_and_reversal (tests.test_core.AccountingSafeguards.test_conflicting_reference_and_reversal) ... ok
test_equal_candidates_are_withheld_regardless_of_order (tests.test_core.AccountingSafeguards.test_equal_candidates_are_withheld_regardless_of_order) ... ok
test_generic_same_day_rails_do_not_establish_ownership (tests.test_core.AccountingSafeguards.test_generic_same_day_rails_do_not_establish_ownership) ... ok
test_loan_repayment_split_into_principal_and_markup (tests.test_core.AccountingSafeguards.test_loan_repayment_split_into_principal_and_markup) ... ok
test_loss_on_disposal_and_missing_cost (tests.test_core.AccountingSafeguards.test_loss_on_disposal_and_missing_cost) ... ok
test_manual_mismatched_transfer_rejected (tests.test_core.AccountingSafeguards.test_manual_mismatched_transfer_rejected) ... ok
test_offbook_cash_and_asset_gift (tests.test_core.AccountingSafeguards.test_offbook_cash_and_asset_gift) ... ok
test_profit_and_gross_collections_cannot_both_count (tests.test_core.AccountingSafeguards.test_profit_and_gross_collections_cannot_both_count) ... ok
test_strings_and_invalid_amounts (tests.test_core.AccountingSafeguards.test_strings_and_invalid_amounts) ... ok
test_unknown_purpose_requires_review_even_if_balanced (tests.test_core.AccountingSafeguards.test_unknown_purpose_requires_review_even_if_balanced) ... ok
test_features (tests.test_core.Core.test_features) ... ok
test_generator (tests.test_core.Core.test_generator) ... ok
test_global_assignment (tests.test_core.Core.test_global_assignment) ... ok
test_json_schema (tests.test_core.Core.test_json_schema) ... ok
test_known_gap (tests.test_core.Core.test_known_gap) ... ok
test_loan_and_sale (tests.test_core.Core.test_loan_and_sale) ... ok
test_match_fee_date (tests.test_core.Core.test_match_fee_date) ... ok
test_provisional_sale (tests.test_core.Core.test_provisional_sale) ... ok
test_transfer_fee (tests.test_core.Core.test_transfer_fee) ... ok

----------------------------------------------------------------------
Ran 19 tests in 0.006s

OK
```

### corpus

```text
test_all_partitions_load_with_compatible_labels (tests.test_corpus.PublicData.test_all_partitions_load_with_compatible_labels) ... ok
test_shipped_rule_copies_agree (tests.test_corpus.PublicData.test_shipped_rule_copies_agree) ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.006s

OK
```

### decisions

```text
test_decision_checks_direction_category_and_evidence (tests.test_decisions.CategoryReviews.test_decision_checks_direction_category_and_evidence) ... ok
test_digest_covers_each_field_and_distinguishes_missing_from_zero_balance (tests.test_decisions.CategoryReviews.test_digest_covers_each_field_and_distinguishes_missing_from_zero_balance) ... ok
test_digest_is_stable_across_json_and_numeric_representations (tests.test_decisions.CategoryReviews.test_digest_is_stable_across_json_and_numeric_representations) ... ok
test_legacy_own_transfer_override_remains_compatible (tests.test_decisions.CategoryReviews.test_legacy_own_transfer_override_remains_compatible) ... ok
test_merge_keeps_legacy_and_evidence_without_mutating_inputs (tests.test_decisions.CategoryReviews.test_merge_keeps_legacy_and_evidence_without_mutating_inputs) ... ok
test_posting_ids_and_object_shapes (tests.test_decisions.CategoryReviews.test_posting_ids_and_object_shapes) ... ok
test_stale_posting_rejected_even_if_legacy_override_agrees (tests.test_decisions.CategoryReviews.test_stale_posting_rejected_even_if_legacy_override_agrees) ... ok

----------------------------------------------------------------------
Ran 7 tests in 0.001s

OK
```

### gap

```text
test_balances_dont_cancel_missing_history (tests.test_gap.Gap.test_balances_dont_cancel_missing_history) ... ok
test_benchmark_controls (tests.test_gap.Gap.test_benchmark_controls) ... ok
test_confirmed_split_has_no_hypotheses (tests.test_gap.Gap.test_confirmed_split_has_no_hypotheses) ... ok
test_declared_assets_excluded_and_omission_evidence_required (tests.test_gap.Gap.test_declared_assets_excluded_and_omission_evidence_required) ... ok
test_duplicate_evidence_blocked_and_overspend_ignored (tests.test_gap.Gap.test_duplicate_evidence_blocked_and_overspend_ignored) ... ok
test_existing_gift_and_remit (tests.test_gap.Gap.test_existing_gift_and_remit) ... ok
test_incompatible_loan_and_missing_external (tests.test_gap.Gap.test_incompatible_loan_and_missing_external) ... ok
test_manifest_and_intermediate_balances_can_block_even_if_endpoints_agree (tests.test_gap.Gap.test_manifest_and_intermediate_balances_can_block_even_if_endpoints_agree) ... ok
test_receipted_partial_not_computed_from_residual (tests.test_gap.Gap.test_receipted_partial_not_computed_from_residual) ... ok
test_search_reports_pruning_and_refuses_duplicate_refs (tests.test_gap.Gap.test_search_reports_pruning_and_refuses_duplicate_refs) ... ok
test_three_distinct_confirmable_alternatives (tests.test_gap.Gap.test_three_distinct_confirmable_alternatives) ... ok
test_two_distinct_receipts_cannot_exceed_withdrawal (tests.test_gap.Gap.test_two_distinct_receipts_cannot_exceed_withdrawal) ... ok

----------------------------------------------------------------------
Ran 12 tests in 0.047s

OK
```

### import_csv

```text
test_duplicate_headers_or_reference (tests.test_import_csv.BankCSV.test_duplicate_headers_or_reference) ... ok
test_masked_account_and_repeated_rows (tests.test_import_csv.BankCSV.test_masked_account_and_repeated_rows) ... ok
test_no_silent_guessing (tests.test_import_csv.BankCSV.test_no_silent_guessing) ... ok
test_order_and_debit_credit (tests.test_import_csv.BankCSV.test_order_and_debit_credit) ... ok
test_refuse_overprecision_and_bad_grouping (tests.test_import_csv.BankCSV.test_refuse_overprecision_and_bad_grouping) ... ok

----------------------------------------------------------------------
Ran 5 tests in 0.003s

OK
```

### integration

```text
test_example (tests.test_integration.Integration.test_example) ... ok
test_model_gradient (tests.test_integration.Integration.test_model_gradient) ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.007s

OK
```

### model

```text
test_confident_generic_credit_is_reviewed (tests.test_model.Model.test_confident_generic_credit_is_reviewed) ... ok
test_direction_rejects_impossible_class (tests.test_model.Model.test_direction_rejects_impossible_class) ... ok
test_fee_vs_withdrawal_and_tax (tests.test_model.Model.test_fee_vs_withdrawal_and_tax) ... ok
test_policy_refuses_insufficient_validation_support (tests.test_model.Model.test_policy_refuses_insufficient_validation_support) ... ok
test_reference_normalization (tests.test_model.Model.test_reference_normalization) ... ok
test_source_canonicalization (tests.test_model.Model.test_source_canonicalization) ... ok
test_threshold_uses_validation_and_not_evaluation (tests.test_model.Model.test_threshold_uses_validation_and_not_evaluation) ... ok
test_word_boundaries_and_ownership (tests.test_model.Model.test_word_boundaries_and_ownership) ... ok

----------------------------------------------------------------------
Ran 8 tests in 0.005s

OK
```

### review_queue

```text
test_confirmed_or_accepted_postings_never_enter_queue (tests.test_review_queue.ReviewQueueTests.test_confirmed_or_accepted_postings_never_enter_queue) ... ok
test_individual_decision_retires_only_its_posting (tests.test_review_queue.ReviewQueueTests.test_individual_decision_retires_only_its_posting) ... ok
test_ref_punctuation_digits_account_and_direction_remain_distinct (tests.test_review_queue.ReviewQueueTests.test_ref_punctuation_digits_account_and_direction_remain_distinct) ... ok
test_same_description_only_groups_navigation (tests.test_review_queue.ReviewQueueTests.test_same_description_only_groups_navigation) ... ok
test_stable_order_with_original_dates (tests.test_review_queue.ReviewQueueTests.test_stable_order_with_original_dates) ... ok

----------------------------------------------------------------------
Ran 5 tests in 0.001s

OK
```

### review_workflow

```text
test_decision_updates_one_posting_and_rejects_revised_bank_record (tests.test_review_workflow.ReviewWorkflow.test_decision_updates_one_posting_and_rejects_revised_bank_record) ... ok
test_portable_advisor_matches_trained_pipeline (tests.test_review_workflow.ReviewWorkflow.test_portable_advisor_matches_trained_pipeline) ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.042s

OK
```

### risk

```text
test_one_paisa_still_unreconciled (tests.test_risk.AssetEvidence.test_one_paisa_still_unreconciled) ... ok
test_same_outflow_applied_to_two_assets (tests.test_risk.AssetEvidence.test_same_outflow_applied_to_two_assets) ... ok
test_spending_and_the_loan_that_financed_it_are_not_additive (tests.test_risk.AssetEvidence.test_spending_and_the_loan_that_financed_it_are_not_additive) ... ok
test_asset (tests.test_risk.Risk.test_asset) ... ok
test_deposit (tests.test_risk.Risk.test_deposit) ... ok
test_gap (tests.test_risk.Risk.test_gap) ... ok
test_opening (tests.test_risk.Risk.test_opening) ... ok
test_remit (tests.test_risk.Risk.test_remit) ... ok
test_round (tests.test_risk.Risk.test_round) ... ok
test_spending (tests.test_risk.Risk.test_spending) ... ok

----------------------------------------------------------------------
Ran 10 tests in 0.002s

OK
```

### withholding

```text
test_certificate_fed_and_unclassified (tests.test_withholding.Withholding.test_certificate_fed_and_unclassified) ... ok
test_deduction_date_agrees_with_document_period (tests.test_withholding.Withholding.test_deduction_date_agrees_with_document_period) ... ok
test_deposit_annual_boundary (tests.test_withholding.Withholding.test_deposit_annual_boundary) ... ok
test_dividend_excess (tests.test_withholding.Withholding.test_dividend_excess) ... ok
test_duplicate_same_line_any_order (tests.test_withholding.Withholding.test_duplicate_same_line_any_order) ... ok
test_electricity_component_and_annual_minimum (tests.test_withholding.Withholding.test_electricity_component_and_annual_minimum) ... ok
test_mixed_tax_amount_kept_for_evidence (tests.test_withholding.Withholding.test_mixed_tax_amount_kept_for_evidence) ... ok
test_old_documents_are_provisional (tests.test_withholding.Withholding.test_old_documents_are_provisional) ... ok
test_ordinary_adjustable_sections (tests.test_withholding.Withholding.test_ordinary_adjustable_sections) ... ok
test_outside_year (tests.test_withholding.Withholding.test_outside_year) ... ok
test_overlap (tests.test_withholding.Withholding.test_overlap) ... ok
test_property_year_boundary (tests.test_withholding.Withholding.test_property_year_boundary) ... ok
test_reversal (tests.test_withholding.Withholding.test_reversal) ... ok
test_s231ab_conflict (tests.test_withholding.Withholding.test_s231ab_conflict) ... ok
test_source_per_section (tests.test_withholding.Withholding.test_source_per_section) ... ok
test_unlinked_source (tests.test_withholding.Withholding.test_unlinked_source) ... ok
test_wrong_owner_blocks (tests.test_withholding.Withholding.test_wrong_owner_blocks) ... ok

----------------------------------------------------------------------
Ran 17 tests in 0.005s

OK
```

## Wheel installation

The installed wheel ran in a new target directory outside the source tree. Its JSON analysis exactly matched the saved source example. A CSV import followed by analysis reproduced the same gap. The installed wheel also ran the individual-review demonstration and retained the unconfirmed posting in its queue.
