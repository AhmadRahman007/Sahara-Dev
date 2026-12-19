import datetime as dt
rows=[]  # (date, desc, debit, credit)
def m(y,mo,d): return dt.date(y,mo,d)
months=[(2025,mo) for mo in range(7,13)]+[(2026,mo) for mo in range(1,7)]
for y,mo in months:
    rows.append((m(y,mo,1),"SALARY CR ABC TEXTILES PVT LTD",0,205750))
    rows.append((m(y,mo,3),"RAAST FROM ALI RAZA RENT HOUSE F-10",0,60000))
    rows.append((m(y,mo,5),"ATM CASH WITHDRAWAL F-10 MARKAZ",30000,0))
    rows.append((m(y,mo,8),"IESCO BILL PAYMENT",15000,0))
    rows.append((m(y,mo,10),"PAYPRO SCHOOL FEE",30000,0))
    rows.append((m(y,mo,12),"POS IMTIAZ SUPER MARKET",45000,0))
    rows.append((m(y,mo,15),"SNGPL GAS BILL PAYMENT",5000,0))
    rows.append((m(y,mo,18),"POS DARAZ PK ONLINE",10000,0))
    rows.append((m(y,mo,25),"IBFT TO M ASLAM HOUSE HELP",15000,0))
    if (y,mo)>=(2025,11): rows.append((m(y,mo,20),"IBFT TO MEEZAN BANK CAR LOAN INSTALMENT",25000,0))
rows.append((m(2025,10,1),"IBFT FROM MEEZAN BANK CAR LOAN DISBURSEMENT",0,800000))
rows.append((m(2026,3,20),"CHQ DEPOSIT SALE PROCEEDS PLOT I-14",0,5200000))
rows.append((m(2026,3,20),"PSID FBR ADVANCE TAX 236C",182000,0))
rows.sort(key=lambda r:r[0])
bal=300000
out=["Date,Description,Debit,Credit,Balance"]
for d,s,db,cr in rows:
    bal+=cr-db
    out.append(f'{d:%d/%m/%Y},"{s}",{db or ""},{cr or ""},{bal:.2f}')
open("HBL_statement_TY2026.csv","w").write("\n".join(out)+"\n")
print(len(rows),"rows; closing",bal)
