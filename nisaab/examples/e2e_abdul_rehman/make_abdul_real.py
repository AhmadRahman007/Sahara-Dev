"""Abdul Rehman, TY2026 (1 Jul 2025 - 30 Jun 2026): two statements in the style banks print (who, never why).
HBL current account: salary, rent, bills, school, groceries, fuel, house help, ATM, car sale, plot sale, 236C,
monthly transfer to savings. Meezan savings: transfers in, monthly profit with 20% tax (s.151), Zakat on 1 Ramadan.
Made-up figures."""
import datetime as dt, random
random.seed(1957)
NAME = "ABDUL REHMAN"
FIX = dict(emp="0020347711000123", tenant="PK36HABB0012440019882301", ptcl="05181234567", iesco="12141100234500", school="0113 0045667788", sngpl="21098765432", card="4593XXXXXXXX7712", maid="PK71JCMA0000000303123456", own="0102 0108844552")
months = [(2025, m) for m in range(7, 13)] + [(2026, m) for m in range(1, 7)]
ref = lambda n=10: "".join(random.choice("0123456789") for _ in range(n))
D = lambda y, m, d: dt.date(y, m, d)
last = lambda y, m: (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))

iesco = [26000, 30000, 28000, 22000, 15000, 12000, 11000, 11000, 13000, 18000, 25000, 29000]   # 240,000
sngpl = [2500, 2500, 2500, 4000, 8000, 12000, 13500, 12500, 7500, 4000, 2000, 1000]           # 72,000
metro = [68400, 72950, 66100, 71300, 69850, 74200, 67500, 70300, 73150, 68900, 66850, 70500]  # 840,000
shell = [14200, 16100, 15300, 14800, 15600, 14400, 15900, 14100, 15000, 15200, 14700, 14700]  # 180,000
assert (sum(iesco), sum(sngpl), sum(metro), sum(shell)) == (240000, 72000, 840000, 180000)

hbl = []
for i, (y, m) in enumerate(months):
    hbl += [
        (D(y, m, 1), f"FUNDS TRANSFER CR {FIX['emp']}", 0, 261163 if (y, m) == (2026, 6) else 261167),
        (D(y, m, 4), f"ATM WDL {ref(4)} 1LINK {ref(6)}", 40000, 0),
        (D(y, m, 5), f"RAAST P2P CR {FIX['tenant']}", 0, 50000),
        (D(y, m, 6), f"1LINK BILL PMT {FIX['ptcl']}", 4000, 0),
        (D(y, m, 8), f"1LINK BILL PMT {FIX['iesco']}", iesco[i], 0),
        (D(y, m, 10), f"IBFT OUTWARD {FIX['school']}", 25000, 0),
        (D(y, m, 12), f"DEBIT CARD PURCHASE {FIX['card']} {ref(6)}", metro[i], 0),
        (D(y, m, 15), f"1LINK BILL PMT {FIX['sngpl']}", sngpl[i], 0),
        (D(y, m, 18), f"DEBIT CARD PURCHASE {FIX['card']} {ref(6)}", shell[i], 0),
        (D(y, m, 25), f"RAAST P2P DR {FIX['maid']}", 18000, 0),
        (D(y, m, 28), f"IBFT OUTWARD {FIX['own']}", 100000, 0),
    ]
    if m % 3 == 0:
        hbl.append((D(y, m, 28), "SMS CHARGES INCL FED", 300, 0))
hbl += [
    (D(2026, 2, 10), f"IBFT INWARD {ref(4)} {ref(10)}", 0, 2100000),     # Suzuki Cultus sold
    (D(2026, 4, 12), f"INWARD CLEARING CHQ {ref(6)}", 0, 4800000),                 # Plot B-17 sold
    (D(2026, 4, 12), f"FBR PSID {ref(18)}", 216000, 0),            # 236C on the plot sale
]

mzn = []
for (y, m) in months:
    mzn.append((D(y, m, 28), f"FUNDS TRANSFER CR 0020 1188776655", 0, 100000))

def write(rows, opening, fname, savings=False):
    rows.sort(key=lambda r: (r[0], r[3] == 0))
    bal = opening; out = ["Date,Description,Debit,Credit,Balance"]; profit_total = tax_total = 0; zakat = 0
    def post(d, s, db, cr):
        nonlocal bal
        bal += cr - db; assert bal >= 0, (d, s, bal)
        out.append(f'{d:%d/%m/%Y},"{s}",{db or ""},{cr or ""},{bal:.2f}')
    i = 0
    for (y, m) in months:
        while i < len(rows) and rows[i][0] <= last(y, m):
            d, s, db, cr = rows[i]
            if savings and d >= D(2026, 2, 18) and not zakat:            # 1 Ramadan 1447: Zakat 2.5% of the balance
                zakat = round(bal * 0.025); post(D(2026, 2, 18), "ZAKAT DEDUCTED", zakat, 0)
            post(d, s, db, cr); i += 1
        if savings:                                                     # profit at 10% a year, 20% tax deducted
            p = round(bal * 0.10 / 12); t = round(p * 0.20); profit_total += p; tax_total += t
            post(last(y, m), "PROFIT PAID", 0, p)
            post(last(y, m), "W.H.TAX ON PROFIT", t, 0)
    open(fname, "w").write("\n".join(out) + "\n")
    print(f"{fname}: {len(out)-1} postings, opening {opening:,}, closing {bal:,.0f}" + (f", profit {profit_total:,}, tax {tax_total:,}, zakat {zakat:,}" if savings else ""))
    return bal

write(hbl, 450000, "HBL_current_account_Abdul_Rehman_TY2026_real.csv")
write(mzn, 3500000, "Meezan_savings_Abdul_Rehman_TY2026_real.csv", savings=True)
