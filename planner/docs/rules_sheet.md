# Tax rules in the planner (TY2027)

Tax year 2027 = 1 July 2026 to 30 June 2027 (Finance Act 2026). These are the only rules the calculator uses.
The figures come from `rules/TY2027.json`. Checked by Claude on 25 Nov 2026 against secondary sources (KPMG, PwC tax summaries, the NCCPL CGT notice, and
summaries of the FBR's Ordinance updated to 30 June 2026). Nobody has checked them against the Gazette text yet.

Status column:
- ✅ = two independent sources agree;
- ⚠️ = one source, or a detail I'm not sure of;
- ❓ = not checked yet.

## 1. Income tax slabs

**Salaried** (salary is more than 75% of taxable income). ✅ KPMG's Finance Act 2026 brief and a summary citing the Gazette give the same table.

| Taxable income | Tax |
|---|---|
| up to 600,000 | 0 |
| 600,000 – 1,200,000 | 1% of the amount above 600,000 |
| 1,200,000 – 2,200,000 | 6,000 + 11% above 1,200,000 |
| 2,200,000 – 3,200,000 | 116,000 + 20% above 2,200,000 |
| 3,200,000 – 4,100,000 | 316,000 + 25% above 3,200,000 |
| 4,100,000 – 5,600,000 | 541,000 + 29% above 4,100,000 |
| 5,600,000 – 7,000,000 | 976,000 + 32% above 5,600,000 |
| above 7,000,000 | 1,424,000 + 35% above 7,000,000 |

- Salaried surcharge (s.4AB) is abolished for TY2027. ✅
- ⚠️ The exact clause number in Division I is still to confirm (it's only a citation).

**Business (sole proprietor)**. ✅ KPMG says Finance Act 2026 did not change this table.

| Taxable income | Tax |
|---|---|
| up to 600,000 | 0 |
| 600,000 – 1,200,000 | 15% above 600,000 |
| 1,200,000 – 1,600,000 | 90,000 + 20% above 1,200,000 |
| 1,600,000 – 3,200,000 | 170,000 + 30% above 1,600,000 |
| 3,200,000 – 5,600,000 | 650,000 + 40% above 3,200,000 |
| above 5,600,000 | 1,610,000 + 45% above 5,600,000 |

- Non-salaried people above Rs 10m pay a 10% surcharge. The planner refuses those cases instead of modelling it.

## 2. Zakat (s.60) ⚠️ (long-standing rule; no Finance Act 2026 change found, but not specifically confirmed)
- Zakat paid in the tax year is deducted from taxable income before the slabs.
- The planner never suggests delaying Zakat. It only chooses between payment dates the user has said are fine.

## 3. Pension, VPS (s.63) ✅ (formula and 20% cap confirmed for TY2027, Ordinance updated to 30 June 2026)
- **Credit** = (tax before credits ÷ taxable income) × the smaller of the contribution or 20% of taxable income.
- Money put in stays locked for the whole plan.
- The older age-based extra limit is not modelled; current summaries mention only the 20% cap.

## 4. Donations (s.61) ✅ (30% cap for individuals confirmed for TY2027; 15% if the recipient is an associate, which is not supported)
- **Credit** = the same average rate × the smaller of the donation or 30% of taxable income.
- Approved, non-associate recipient only; paid by crossed cheque or bank.

## 5. Total credits (s.4(3)) ⚠️ (standard treatment; not separately confirmed)
- Credits can bring tax down to zero, never below.
- No refund, no carry forward.

## 6. PSX shares (s.37A, Division VII)
Taxed separately from salary or business income.

**Shares bought 1 July 2022 – 30 June 2024: rate by holding period.** ✅ The rates and these purchase dates are confirmed (NCCPL notice, KPMG on Finance Act 2025). Shares bought 2013 – June 2022 pay a flat 12.5%, and before July 2013 0%. Neither is supported.

| Held | Rate |
|---|---|
| up to 1 year | 15% |
| 1–2 years | 12.5% |
| 2–3 years | 10% |
| 3–4 years | 7.5% |
| 4–5 years | 5% |
| 5–6 years | 2.5% |
| more than 6 years | 0% |

- **Shares bought from 1 July 2024:** a flat 15% for ATL sellers, so waiting saves nothing. ✅
- **Exactly 4 years counts as "3–4 years"** (7.5%); one day more is 5%. ✅ The law says "exceeds three years but does not exceed four years". ⚠️ How the exact day is counted (purchase date vs settlement date) is still to confirm.
- **Only Active Taxpayers List (ATL) sellers are supported.** Non-ATL rates were raised by Finance Act 2026.
- Shares bought before July 2022 and losses are refused.

## 7. Open plot (s.37(1A), Division VIII)
- **Plots bought up to 30 June 2024:** 15% down to 0% after 6 years. ✅ PwC's table confirms open plots use the slowest schedule (houses reach 0% after 4 years, flats after 2).
- **Plots bought from 1 July 2024:** a flat 15% for ATL sellers. ✅ Confirmed by the FBR's Finance Act 2024 salient features.
- **Advance tax at sale (s.236C): 2.75% of the sale price.** ✅ KPMG says Finance Act 2026 set this single rate.
  - It's paid in cash at sale.
  - ✅ It's **adjustable** against the year's total tax under s.236C(2), and any excess is refunded after filing.
  - If the plot is bought and sold in the same tax year, it becomes a minimum tax. The planner refuses that case.
- Only open plots are supported (no houses or flats), ATL only. Inherited, gifted and allotted plots are refused.

## 8. Future years
TY2028 and TY2029 use these same TY2027 rules, labelled **"projected, assuming unchanged law"**. Only this year's actions are calculated on enacted law. The plan is redone each year.

## The 24 hand-calculated test cases
The code reproduces all of them: `python -m pytest tests`, 40 checks including slab edges and refused cases.

| # | Case | Tax |
|---|---|---|
| 1–8 | Salary 600k / 1.2m / 2.2m / 3.2m / 4.1m / 5.6m / 7m / 10m | 0 / 6,000 / 116,000 / 316,000 / 541,000 / 976,000 / 1,424,000 / 2,474,000 |
| 9–12 | Business 1.2m / 1.6m / 3.2m / 6m | 90,000 / 170,000 / 650,000 / 1,790,000 |
| 13 | Salary 2.2m, VPS 220k | 104,400 |
| 14 | Salary 2.2m, VPS 500k (only 440k counts) | 92,800 |
| 15 | Salary 2.2m, donation 700k (only 660k counts) | 81,200 |
| 16 | Salary 2.2m, VPS 440k + donation 440k | 69,600 |
| 17 | Salary 2.2m, Zakat 100k | 105,000 |
| 18 | Salary 1.2m, shares bought 1 Mar 2023, sold 1 Mar 2027, gain 200k | 21,000 |
| 19 | Same, sold 2 Mar 2027 | 16,000 |
| 20 | Salary 1.2m, shares bought 1 Aug 2025, sold 2 Mar 2027, gain 200k | 36,000 |
| 21 | Plot bought 1 Mar 2021, sold 1 Mar 2027 for 5m, gain 1m | gain tax 25,000; advance tax 137,500, so a refund of 112,500 after filing |
| 21b | Same, plus salary 2.2m | total 141,000; 3,500 payable at filing |
| 22 | Same, sold 2 Mar 2027 | gain tax 0; advance tax 137,500 |
| 23 | Salary 2.2m both years, Zakat 100k in either year | 221,000 over two years either way |
| 24 | Zakat must fall in the valid year | 105,000 |

Sources:
- KPMG Taseer Hadi & Co., *A Brief of Finance Act, 2026* (July 2026)
- cssprep.com.pk, *Income Tax Slabs 2026-27* (citing the Gazette, 26 June 2026)
- PwC Worldwide Tax Summaries, Pakistan (individual: deductions, income determination)
- the NCCPL notice NCCPL/CM/JULY-24/08 (19 July 2024) on CGT rates
- the FBR's Finance Act 2024 salient features
- pkrevenue.com summaries of ss. 61, 63 and 236C for Tax Year 2027
- the Income Tax Ordinance 2001, ss. 4, 4AB, 37, 37A, 60, 61, 63, 236C
