# Where the major functions are

To find any of these, open the project in VS Code and press **Ctrl+Shift+F** (it searches every file; Ctrl+F searches only the open one), then type the name.

## Filing a return (Sahara)
| Function | File | What it does |
|---|---|---|
| `process_tax_return` | tax-Calculations/form.py | Runs the whole return: checks the form, then the tax, the wealth check and the IRIS draft |
| `check_tax_form` | tax-Calculations/form.py | Finds missing or contradicting answers |
| `write_return_summary` | tax-Calculations/form.py | The plain lines the user confirms before the tax is worked out |
| `calculate_income_tax` | tax-Calculations/calculator.py | Works out the tax, credits, tax already paid, and the refund or balance |
| `calculate_slab_tax` | tax-Calculations/calculator.py | Tax from the salaried slabs |
| `calculate_surcharge` | tax-Calculations/calculator.py | Surcharge on high incomes |
| **`reconcile_wealth_statement`** | tax-Calculations/wealth.py | **Reconciles the wealth in the return:** opening wealth + inflows - outflows must equal closing wealth |
| `build_iris_draft` | tax-Calculations/iris.py | The draft return, section by section as on IRIS |
| `build_iris_autofill_plan` | tax-Calculations/iris_autofill.py | The steps the Chrome extension follows to fill IRIS |
| `check_and_calculate_return` | services/sahara_return/app.py | The API the filing page calls |
| `checkTaxReturn` | frontend/app/dashboard/chat/page.tsx | "Check my board" and "Work out my tax" buttons |
| `approveAndSaveReturn` | frontend/app/dashboard/chat/page.tsx | Saves the approved return to the account |

## My assets and filing history
| Function | File | What it does |
|---|---|---|
| `saveAsset`, `listSavedAssets`, `deleteSavedAsset` | frontend/lib/sahara/savedAssets.ts | Save, read and remove an asset |
| `markAssetAsSold` | frontend/lib/sahara/savedAssets.ts | Records a sale |
| `assetStateInYear` | frontend/lib/sahara/savedAssets.ts | Owned, bought or sold in a tax year |
| `fillBoardFromSavedAssets` | frontend/lib/sahara/savedAssets.ts | Fills the filing board from My assets |
| `savedAssetsForNisaab` | frontend/lib/sahara/savedAssets.ts | Fills Nisaab's lists from My assets |
| `listFilings`, `getFilingDetails` | frontend/lib/sahara/filings.ts | The list of past filings, and one filing in full |

## Balancing wealth from bank statements (Nisaab)
| Function | File | What it does |
|---|---|---|
| `analyse_wealth_statement` | nisaab/nisaab/api.py | Runs the whole Nisaab analysis |
| `choose_transaction_category` | nisaab/nisaab/classifier.py | Decides what each bank transaction is |
| `match_own_account_transfers` | nisaab/nisaab/transfers.py | Pairs transfers between the user's own accounts |
| **`reconcile_bank_statements_with_wealth`** | nisaab/nisaab/reconcile.py | **Reconciles wealth from the bank statements** and gives the gap |
| `explain_wealth_gap` | nisaab/nisaab/explain_gap.py | Suggests what could explain the gap |
| `collect_withholding_tax` | nisaab/nisaab/withholding.py | Collects tax already deducted |
| `assess_audit_risk` | nisaab/nisaab/risk.py | Flags what could draw an audit |

## Tax law answers and planning (Vakil)
| Function | File | What it does |
|---|---|---|
| `retrieve_law_sections` | DRAG/sqlite_build/lookup.py | Finds the law sections for a question |
| `find_exact_section` | DRAG/sqlite_build/lookup.py | Finds a section named in the question |
| `find_by_tax_concept` | DRAG/sqlite_build/lookup.py | Finds sections through the concept table |
| `search_by_keywords_bm25` | DRAG/sqlite_build/lookup.py | Keyword search (BM25) |
| `answerFromLaw` | frontend/lib/llm.ts | Writes the answer from the sections found |
| `build_five_year_tax_plan` | services/planner/plan.py | Makes the five-year plan |
| `calculate_yearly_tax` | planner/sahara_planner/calculator.py | One year's tax in the planner |
| `improve_plan_by_search` | planner/sahara_planner/search.py | Improves the plan by trying changes |

## Savings guide (Amanat), document reader and extension
| Function | File | What it does |
|---|---|---|
| `build_savings_plan` | services/amanat/amanat/planner.py | Splits savings into a plan |
| `answer_savings_question` | services/amanat/amanat/agent.py | Answers in the Amanat chat |
| `check_extracted_value` | services/reader_vlm/modal_app.py | Rejects a wrong figure read from a document |
| `fillAll` | extension/filler.js | Fills the IRIS return from the plan |
