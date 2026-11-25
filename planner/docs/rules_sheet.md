# Tax rules in the planner (TY2027): please check

Tax year 2027 = 1 July 2026 to 30 June 2027 (Finance Act 2026). These are the only rules the calculator uses.
The figures come from `rules/TY2027.json`. Every rule needs a tick from someone checking it against the
Ordinance / Finance Act 2026 text (Ahmed, Laiba or the supervisor). **No training starts until all are ticked.**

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

## 2. Zakat (s.60) ⚠️
- Zakat paid in the tax year is deducted from taxable income before the slabs.
- The planner never suggests delaying Zakat. It only chooses between payment dates the user has said are fine.
- To check: no changes in Finance Act 2026, and no double claim with s.40(2).

## 3. Pension, VPS (s.63) ⚠️
- **Credit** = (tax before credits ÷ taxable income) × the smaller of the contribution or 20% of taxable income.
- Money put in stays locked for the whole plan.
- To check:
  - the 20% limit is still the TY2027 figure;
  - the older age-based extra limit is really gone (we don't model it).

## 4. Donations (s.61) ⚠️
- **Credit** = the same average rate × the smaller of the donation or 30% of taxable income.
- Approved, non-associate recipient only; paid by crossed cheque or bank.
- To check: the 30% cap for individuals, and the list of approved recipients.

## 5. Total credits (s.4(3)) ⚠️
- Credits can bring tax down to zero, never below.
- No refund, no carry forward.

## 6. PSX shares (s.37A, Division VII)
Taxed separately from salary or business income.

**Shares bought 1 July 2022 – 30 June 2024: rate by holding period.** ✅ The rates match the KPMG brief. ⚠️ Which purchase dates the table applies to is from my understanding, not stated in the brief.

| Held | Rate |
|---|---|
| up to 1 year | 15% |
| 1–2 years | 12.5% |
| 2–3 years | 10% |
| 3–4 years | 7.5% |
| 4–5 years | 5% |
| 5–6 years | 2.5% |
| more than 6 years | 0% |

- **Shares bought from 1 July 2024:** a flat 15%, so waiting saves nothing. ⚠️
- **Exactly 4 years counts as "3–4 years"** (7.5%); one day more is 5%. ⚠️ Please confirm the boundary wording ("up to n years").
- **Only Active Taxpayers List (ATL) sellers are supported.** Non-ATL rates were raised by Finance Act 2026.
- Shares bought before July 2022 and losses are refused.

## 7. Open plot (s.37(1A), Division VIII)
- **Plots bought up to 30 June 2024:** the same holding-period rates as shares (15% down to 0% after 6 years). ⚠️ KPMG's table columns were unclear, so please confirm that open plots reach 0% only after 6 years.
- **Plots bought from 1 July 2024:** a flat 15%. ⚠️
- **Advance tax at sale (s.236C): 2.75% of the sale price.** ✅ KPMG says Finance Act 2026 set this single rate.
  - It's shown as cash paid at sale.
  - ⚠️ **Open question:** how it's adjusted against the gain tax. Until that's confirmed, it's not netted off, and the planner keeps the plot decision clearly labelled.
- Only open plots are supported (no houses or flats), ATL only. Inherited, gifted and allotted plots are refused.

## 8. Future years
TY2028 and TY2029 use these same TY2027 rules, labelled **"projected, assuming unchanged law"**. Only this year's actions are calculated on enacted law. The plan is redone each year.

## The 24 hand-calculated test cases
The code reproduces all of them: `python -m pytest tests`, 38 checks including slab edges and refused cases.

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
| 21 | Plot bought 1 Mar 2021, sold 1 Mar 2027 for 5m, gain 1m | gain tax 25,000; advance tax 137,500 |
| 22 | Same, sold 2 Mar 2027 | gain tax 0; advance tax 137,500 |
| 23 | Salary 2.2m both years, Zakat 100k in either year | 221,000 over two years either way |
| 24 | Zakat must fall in the valid year | 105,000 |

Sources:
- KPMG Taseer Hadi & Co., *A Brief of Finance Act, 2026* (July 2026)
- cssprep.com.pk, *Income Tax Slabs 2026-27* (citing the Gazette, 26 June 2026)
- the Income Tax Ordinance 2001, ss. 4, 4AB, 37, 37A, 60, 61, 63, 236C
