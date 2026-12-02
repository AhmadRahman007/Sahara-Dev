# IRIS 2.0 field map (Tax Year 2026, return 114(1), salaried individual)

Captured from the live portal on 21 Nov 2026 with the SAHARA IRIS Recorder (fixtures in `fixtures/`).

## How IRIS 2.0 is built (what the extension relies on)

- Angular 15 + Angular Material. Return pages live at `/nitr/workflow?t=...`; the income-source screen at `/nitr/summary-economic-transactions?t=...`.
- **Every return line is `div.dataRow[id="<code>"]`.** Its amount boxes are `input.amount-cell-input`, in column order. A locked (IRIS-calculated) box has the `disabled` attribute.
- Element ids such as `mat-mdc-checkbox-8-input` are generated and change between visits. Never use them.
- Income-source tiles: click the tile `.source-checkbox-wrapper` (the checkbox itself has `pointer-events: none`). Ticked tile gets `.source-checkbox-wrapper--checked`. Match tiles by the text in `.source-checkbox__label`.
- Rows behind a `+ ...` button (`button.btn-section-add`: + Property, + Other Income, + Assets, + Expenses, + Credits, + Section) are created through a picker. Those need their own captures before they can be automated.
- Top bar has Save / **Submit** / Print / Close. The extension never clicks Submit.

Column legend below: `E` = editable, `-` = locked (IRIS calculates it).

## Employment → Salary (columns: Total Income | Subject to Final Tax | Subject to Exemption | Subject to Normal Income)

| Code | Line | Columns |
|---|---|---|
| 1000 | Total Income from Salary | `----` |
| 1009 | Pay, Wages or Other Remuneration | `E-E-` |
| 1049 | Allowances | `E-E-` |
| 1010 | Arrears of Salary | `EEE-` |
| 1008 | Pension / Annuity u/s 12(2)(f) | `EEE-` |
| 1059 | Expenditure Reimbursement | `E-E-` |
| 1089 | Value of Perquisites | `EEE-` |
| 1099 | Profits in lieu of pay / termination benefits | `EEE-` |

Employer pop-up (+ Add Employer Details): inputs with `formcontrolname="employerRegNo"` and `formcontrolname="employerName"`.

## Employment → Tax Deductions (Taxable Amount | Tax Deducted | ...)

| Code | Line | Columns |
|---|---|---|
| 64020004 | Salary of Employees u/s 149 (adjustable) | `EE` |
| 64020005 | Directorship Fee u/s 149(3) | `EE` |
| 64210051 | Transport monetization, govt servants (final) | `EE-` |
| 64020007 | 149 – Pension exceeding Rs. 10 million (final) | `EE-` |
| 64210054 | Termination benefits u/s 12(6) (average rate) | `EE-` |
| 64210056 | Salary arrears u/s 12(7) (relevant rate) | `EE-` |

## Property → Receipts/Deductions (Total Amount | Subject to Exemption | Subject to Normal Tax)

| Code | Line | Columns |
|---|---|---|
| 2000 | Income / (Loss) from Property | `---` |
| 2029 | Total Receipts from Property | `---` |
| 2001 | Rent Received or Receivable (rows added via **+ Property**) | `---` |
| 2002 | 1/10th of amount not adjustable against rent | `E--` |
| 2003 | Forfeited deposit (sale of property) | `E--` |
| 2004 | Recovery of irrecoverable rent | `EE-` |
| 2005 | Unpaid liabilities > 3 years | `EE-` |
| 2099 | Total Deductions from Property | `---` |
| 2031 | 1/5th of rent for repairs | `---` |

Property → Tax Deductions: 64080001 Rent of immovable property u/s 155 `EE`.

## Other Sources → Receipts/Deductions (Total | Final Tax | Exemption | Normal Tax)

| Code | Line | Columns |
|---|---|---|
| 5000 | Income / (Loss) from Other Sources | `----` |
| 5029 | Receipts from Other Sources (rows via **+ Other Income**) | `----` |
| 500312 | Profit on Debt | `----` |
| 500103 | Dividend Income | `--EE` |
| 64330075 | Return on Investment on Sukuks | `----` |
| 5089 | Deductions from Other Sources | `----` |
| 5088 | Other Deductions | `E---` |

Other Sources → Tax Deductions: sections added via **+ Section** (adjustable 999918, final 999919).

## Tax Chargeable / Payments

- Allowances, Reductions and Credits: 9009 Deductible Allowances (**+ Allowances**), 9309 Tax Reductions (**+ Reductions**), 9329 Tax Credits (**+ Credits**).
- Withholding Tax: adjustable 640000 (**+ Section**, e.g. 64150002 Cellphone bill u/s 236(1)(a)), final 64000101, minimum 64000102, average 64000103.
- Computations: 9231822 Tax on high earning persons u/s 4C `E---`, 923184 Surcharge u/s 4AB `E---`, 923198 Minimum tax adjustment `EEE-`, 92101 Refund adjustment `E---`, 9201 Withholding income tax `----`, 9210 Refundable income tax `----`.

## 116 – Wealth Statement

Personal Assets / Liabilities (single Amount column):
999902 Immovable properties, 999901 Financial assets (**+ Assets**), 999903 Moveable assets (**+ Assets**), 7013 Any other asset, 7014 Assets in others' names, 7003 Business capital, 700302 Business capital in AOPs/companies, 7019 Total assets, 7021 Payables, 7029 Total liabilities, 703001 Net assets current year.

Reconciliation of Net Assets:
703001 Net assets current year `-`, **703002 Net assets previous year `E`**, 703003 Increase/decrease `-`, 7049 Inflows `-`, **7031 Income subject to normal tax `E`**, **7032 Exempt income `E`**, **7033 Income subject to final/fixed tax `E`**, 7034 Adjustments in inflows, 7035 Foreign remittance, 7036 Inheritance, 7037 Gift, **7088 Contribution in expenses by family `E`**, 7099 Outflows, 7089 Personal expenses (**+ Expenses**), 7098 Adjustments in outflows, 7091 Gift, 703000 Unreconciled amount `-`.

## Pickers behind `+` buttons (dialogs open in `.cdk-overlay-container`)

### + Other Income ("Add Receipts from Other Sources")
Search box (`placeholder="Search Amount Code/Description"`), then a list of `.source-card` items, each with a checkbox and its name in `p`. Click the card, then the **ADD** button. Items: Yield on Behbood Certificates / Pensioner's Benefit Account / Shuhada Family Benefit Account; Receipts from insurance, Takaful or any policy u/s 7G; Royalty; Ground Rent; Rent from sub lease of Land or Building; Rent from lease of Building with Plant and Machinery; Family Pension/Annuity; Loan, Advance, Deposit or Gift received in Cash; Other Receipts.
Profit on debt (500312) and dividends (500103) are already rows; their totals are locked, so IRIS fills them from the tax-deduction (withholding) entries.

### + Property ("Select Property")
Lists properties already declared in the **Wealth Statement → Immovable Properties**. With none declared it shows "Can't find properties? Please add through Wealth Statement". So the extension must add the property in the wealth statement **before** rent can be entered.

### Pick-list dialogs (`.source-card` items, click item(s) then ADD)

| Button (where) | Dialog title | Items |
|---|---|---|
| + Assets (Financial, 999901) | Add Financial Assets & Investments (Non-Business) | Investments / Stocks / Bonds / etc.; Advances / Prepayments / Receivables; Cash in hand; Bank Account(s) |
| + Assets (Moveable, 999903) | Add Moveable Assets (Non-Business) | Equipment(s); Animal(s); Motor Vehicle(s); Precious Possession; Household Effects; Personal Items |
| + Expenses (7089) | Add Personal Expenses | Asset Insurance / Security; Medical; Educational; Club; Functions / Gatherings; Donation, Zakat, Annuity, Profit on Debt, Life Insurance Premium, etc.; Other Personal / Household Expenses; Foreign Traveling; Local Traveling; Rent; Wedding Events; Other Events / Functions / Gathering; Rates / Taxes / Charge / Cess; Vehicle Running / Maintenance; Electricity; Water; Gas; Telephone |
| + Section (Withholding, adjustable) | Add Adjustable Tax | 69 sections. Relevant to salaried users: Profit on Debt u/s 151(1)(b) from Bank Accounts / Deposits; 151(1)(a) NSC / PO Deposits; Advance tax on cash withdrawal u/s 231AB; Motor vehicle registration/transfer u/s 231B(...); Private Vehicle Tax u/s 234; Telephone Bill / Cellphone Bill u/s 236(1)(a); Prepaid card u/s 236(1)(b); Internet Bill u/s 236(1)(d); Purchase/Transfer of Immovable Property u/s 236K; Sale/Transfer of Immovable Property u/s 236C; Electricity Bill of Domestic Consumer u/s 235; Persons remitting abroad through cards u/s 236Y. Full list in `fixtures/iris_section_withholding_131401.json`. |

### Form dialogs (named Angular form controls)

| Button / row | Dialog | `formcontrolname`s |
|---|---|---|
| Immovable Properties (999902) | Property Information | `propertyId` (type, select), `propertySubTypeId`, `dateOfPurchase` (DD/MM/YYYY), `measurementUnit`, land area, `declaredCost`, `provinceId`, `divisionId` (district), `cityId`, `address`, `areaId` |
| 7013 Any Other Asset(s) | Any Other Asset(s) | `content` (description) + value; CANCEL / ADD |
| 7021 Payables | Payables | `content` (description); CANCEL / ADD |
| 7034 Adjustments in Inflows | Adjustments in Inflows | `content`; CANCEL / ADD |
| 7098 Adjustments in Outflows | Adjustments in Outflows | `description`; CLOSE / SAVE |
| 7014 Assets in others' names, 7036 Inheritance, 7037 Gift (inflow), 7091 Gift (outflow) | (same layout) | `idNumber` (CNIC/NTN, with search), `name`, `description`; CLOSE / SAVE |
| 700302 Business Capital in AOPs/Companies | Business Capital in AOPs/Companies | `regNo` (search), `name`, `type`; SAVE / Cancel |
| 7035 Foreign Remittance | Foreign Remittance | Amount, Sender Name, Relation with Sender, Country (no form-control names; match by label); CLOSE / ADD |

Ordering rules learned:
1. Immovable property must exist in the Wealth Statement before rent can be entered (+ Property lists only declared properties).
2. Bank profit / dividends: add the withholding section (e.g. 151(1)(b)) under Other Sources → Tax Deductions; IRIS carries the amount to 500312 / 500103.

### Tax Chargeable → Allowances, Reductions and Credits

| Button | Dialog | Items |
|---|---|---|
| + Allowances (9009) | Add Deductible Allowances | Zakat u/s 60; Workers Welfare Fund u/s 60A; Educational Expenses u/s 60D |
| + Credits (9329) | Add Tax Credits | Charitable Donations u/s 61; Share income from AOP; Charitable Organizations u/s 100C; Surrender of credit on shares; Donations to associate u/s 61; **Contribution to Approved Pension Fund u/s 63**; Interest on low-cost housing loan u/s 63A; POS Machine u/s 64D; Startups u/s 65F; Coal mining u/s 65F; Investment credit u/s 65G; Specified industrial undertakings u/s 65G; Tax credit u/s 103 |
| + Reductions (9309) | not captured yet | (teacher/researcher reduction lives here) |

## Out of scope

Payment and Attachment tabs: the user pays (PSID) and uploads documents themselves. Submit: always the user.
