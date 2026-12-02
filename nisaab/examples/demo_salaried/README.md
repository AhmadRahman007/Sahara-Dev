# Demo: a salaried person, July – September 2026 (made-up data)

Two bank statements of an invented person. Nothing here is real.

## Add the statements (Nisaab page, step 1)
For both files, choose these settings:
- **Date format:** DD/MM/YYYY
- **Order:** oldest first
- **Balances:** leave both empty (they are read from the Balance column)

| File | Account name |
|---|---|
| `hbl_salary_account.csv` | HBL salary |
| `meezan_savings.csv` | Meezan savings |

## Wealth outside the banks (step 2)
- **I am:** Salaried
- **Closing date:** 30/09/2026

| | On 1 July 2026 | On the closing date |
|---|---|---|
| Cash in hand | 20000 | 25000 |
| Car (Corolla 2019) | 2500000 | 2500000 |
| VPS pension fund | — | 50000 |

## What should happen
1. **Sorting:** 22 postings.
   - About 15 are sorted by the rules: salary, ATM withdrawals, bills, profit, tax on profit, bank charges.
   - Both HBL → Meezan transfers are matched as own-account transfers.
   - The rest go to the AI (when it is switched on): school fee, Daraz, Imtiaz, Alkhidmat, and the transfers to and from people.
2. **Confirm three postings:**
   - MCB VPS PENSION FUND → **Investment**
   - IBFT TO M ASLAM → **Gift given**
   - RAAST FROM FAISAL KHAN → **Gift received**

   The VPS payment links itself to the new "VPS pension fund" asset.
3. **The gap is now −40,000:** cash withdrawn but not accounted for.
4. Under "Where the difference may come from", record **20,000** spent from each ATM withdrawal.
5. **Balanced.** The only remaining note is that the figures are interim, because the period ends in September.

**Tax:** the s.151 tax on bank profit (1,087.50) is listed as tax already deducted. It becomes claimable once its certificate is added.
