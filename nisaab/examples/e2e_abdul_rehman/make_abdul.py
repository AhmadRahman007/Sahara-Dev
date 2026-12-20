"""Abdul Rehman, TY2026 (1 Jul 2025 - 30 Jun 2026): two statements in the style banks print (who, never why).
HBL current account: salary, rent, bills, school, groceries, fuel, house help, ATM, car sale, plot sale, 236C,
monthly transfer to savings. Meezan savings: transfers in, monthly profit with 20% tax (s.151), Zakat on 1 Ramadan.
Made-up figures."""
import datetime as dt, random
random.seed(1957)
NAME = "ABDUL REHMAN"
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
        (D(y, m, 1), f"IBFT CR ZENITH PHARMA PVT LTD 1LINK {ref(12)}", 0, 261163 if (y, m) == (2026, 6) else 261167),
        (D(y, m, 4), f"ATM CASH WDL 1LINK {ref(6)} G-11 MARKAZ ISB", 40000, 0),
        (D(y, m, 5), f"RAAST CR SHAHID MEHMOOD PK{ref(2)}HABB{ref(8)}", 0, 50000),
        (D(y, m, 6), f"BILL PAYMENT PTCL {ref(11)}", 4000, 0),
        (D(y, m, 8), f"BILL PAYMENT IESCO {ref(14)}", iesco[i], 0),
        (D(y, m, 10), f"IBFT DR ROOTS MILLENNIUM SCHOOLS {ref(8)}", 25000, 0),
        (D(y, m, 12), f"POS METRO CASH & CARRY ISLAMABAD {ref(6)}", metro[i], 0),
        (D(y, m, 15), f"BILL PAYMENT SNGPL {ref(11)}", sngpl[i], 0),
        (D(y, m, 18), f"POS SHELL PAKISTAN G-11 {ref(6)}", shell[i], 0),
        (D(y, m, 25), f"RAAST DR NASREEN BIBI PK{ref(2)}JCMA{ref(8)}", 18000, 0),
        (D(y, m, 28), f"IBFT DR {NAME} MEEZAN BANK {ref(10)}", 100000, 0),
    ]
    if m % 3 == 0:
        hbl.append((D(y, m, 28), "SMS ALERT CHARGES", 300, 0))
hbl += [
    (D(2026, 2, 10), f"IBFT CR KHALID PERVAIZ {ref(10)}", 0, 2100000),     # Suzuki Cultus sold
    (D(2026, 4, 12), f"CHQ DEP CLG {ref(6)}", 0, 4800000),                 # Plot B-17 sold
    (D(2026, 4, 12), f"PSID PAYMENT FBR {ref(18)}", 216000, 0),            # 236C on the plot sale
]

mzn = []
for (y, m) in months:
    mzn.append((D(y, m, 28), f"IBFT CR {NAME} HBL {ref(10)}", 0, 100000))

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
                zakat = round(bal * 0.025); post(D(2026, 2, 18), f"ZAKAT DEDUCTION U/S 7 ZAKAT ORD {ref(8)}", zakat, 0)
            post(d, s, db, cr); i += 1
        if savings:                                                     # profit at 10% a year, 20% tax deducted
            p = round(bal * 0.10 / 12); t = round(p * 0.20); profit_total += p; tax_total += t
            post(last(y, m), f"PROFIT CREDIT {ref(8)}", 0, p)
            post(last(y, m), f"WHT ON PROFIT U/S 151 {ref(8)}", t, 0)
    open(fname, "w").write("\n".join(out) + "\n")
    print(f"{fname}: {len(out)-1} postings, opening {opening:,}, closing {bal:,.0f}" + (f", profit {profit_total:,}, tax {tax_total:,}, zakat {zakat:,}" if savings else ""))
    return bal

write(hbl, 450000, "HBL_current_account_Abdul_Rehman_TY2026.csv")
write(mzn, 3500000, "Meezan_savings_Abdul_Rehman_TY2026.csv", savings=True)
