# Test case: Abdul Rehman, tax year 2026 (made-up figures, statements in the style banks print: who, never why)

My assets: House G-11 12,000,000 (2012, rented out); Plot B-17 3,000,000 bought 15/05/2021, sold 12/04/2026 for
4,800,000 (236C 216,000, on the ATL); Honda Civic 3,500,000 (2019); Suzuki Cultus 1,600,000 (2021), sold 10/02/2026
for 2,100,000; gold 15 tola 900,000 (2010); cash in hand 100,000 -> 60,000. No loans.

HBL current account (opening 450,000, closing 7,290,800): net salary from Zenith Pharma 261,167 a month (gross
3,600,000, tax 466,000), rent from Shahid Mehmood 50,000 a month, IESCO/SNGPL/PTCL bills, school, Metro, Shell,
house help (Nasreen Bibi), ATM 40,000 a month, 100,000 a month to his Meezan savings, the car and plot sales, 236C.
Meezan savings (opening 3,500,000, closing 4,930,449): profit 425,109 with 85,021 tax (s.151), Zakat 109,639.

Nisaab (name on statements: Abdul Rehman): 4 questions - Zenith Pharma = Salary, Shahid Mehmood = Other money in,
school and house help = household (suggested) - then "I spent Rs 520,000 in cash" -> balanced.

## The `_real` versions: no names at all (made by make_abdul_real.py)
Lines carry only account numbers, IBANs, consumer and card numbers ("FUNDS TRANSFER CR 0020347711000123",
"RAAST P2P CR PK36HABB…", "1LINK BILL PMT 12141100234500", "DEBIT CARD PURCHASE 4593XXXXXXXX7712 …", "W.H.TAX ON
PROFIT"), as many real HBL/Meezan statements do. Same figures; Nisaab asks the same 4 questions (the salary account,
the tenant's IBAN, the school's account, the house help's IBAN) and pairs the 12 HBL -> Meezan transfers by amount
and date.
