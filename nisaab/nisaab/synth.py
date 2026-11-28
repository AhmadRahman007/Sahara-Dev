"""Procedural statement examples; the bank styles are illustrative."""
from dataclasses import dataclass
from datetime import date,timedelta
from random import Random
from .categories import CATEGORIES
from .ledger import Transaction

VOCAB = (
 "SALARY CR|SAL|PAYROLL","SHOP COLLECTION|MERCHANT SETTLEMENT|TRADE RECEIPT","PROFIT PAID|PLS PROFIT|SAVINGS RETURN",
 "DIVIDEND|DIV WARRANT|CDC PAYOUT","VEHICLE SALE|SALE OF PLOT|DISPOSAL RECEIPT","GIFT FROM|EIDI FROM|FAMILY GIFT",
 "LOAN DISB|BORROWING|QARZ RECEIVED","INWARD REMIT|HOME REMITTANCE|OVERSEAS FAMILY","REVERSAL|REFUND|POS RETURN",
 "CLG|CASH DEP|CHQ CREDIT","POS GROCERY|1LINK POS|EASYPAISA STORE","KE BILL|IESCO|LESCO|SNGPL|PTCL|JAZZ BILL",
 "WHT|TAX DED|FED|EXCISE DUTY","ZAKAT DED|ZAKAT PAYMENT|ZAKAT","DONATION|CHARITY PAYMENT|RELIEF FUND",
 "PLOT PURCHASE|VEHICLE PURCHASE|ASSET ACQUISITION","GIFT TO|FAMILY GIFT SENT|EIDI TO","LOAN REPAY|LOAN ADVANCE|QARZ PAID",
 "PSX|NCCPL|VPS|MUFAP","ATM WDL|1LINK CASH|ATM WITHDRAW","SERVICE FEE|CHQ CHARGES|JAZZCASH FEE","IBFT SELF|RAAST OWN|IBG FT SELF")
FAMILIES={"train":["HBL","Meezan","UBL","MCB"],"validation":["Allied"],"test":["Bank Alfalah"]}
FORMATS={"HBL":"{word} / {ref} {party}","Meezan":"{party} - {word} ({ref})","UBL":"{ref}: {word} / {party}",
         "MCB":"{word}*{party}*{ref}","Allied":"MOB/{ref}/{party}/{word}","Bank Alfalah":"BK ALF | {party} | {ref} | {word}"}

@dataclass
class Person:
    rows: list[Transaction]
    labels: list[str]
    pairs: set[tuple[str,str]]
    opening: dict
    closing: dict
    costs: dict
    expected: float
    profile: str

def person(split: str, seed: int) -> Person:
    rng=Random(seed)
    banks=FAMILIES[split]
    accounts=[f"A{i}" for i in range(rng.randint(2,3))]
    opening=dict(banks=dict.fromkeys(accounts,1000000),cash=50000,assets={"portfolio":2000000},liabilities={"loans":100000})
    records=[]
    costs={}
    pairs=set()
    cash,assets,loans=50000,2000000,100000
    wealth=sum(opening["banks"].values())+cash+assets-loans
    profile=rng.choice(["salaried","trader"])
    level=rng.choice([45000,90000,180000,350000])
    def post(day,acc,cat,amount,reference):
        i=CATEGORIES.index(cat)
        word=rng.choice(VOCAB[i].split('|'))
        if rng.random()<0.10 and cat!='own_transfer':
            word=rng.choice(['IBFT','CHQ','FT','RAAST'])
        party=rng.choice(['M/S STORE','A***','B***','GHAR','DUKAAN','****42'])
        narration=FORMATS[rng.choice(banks)].format(word=word,ref=reference,party=party)
        tid=f"T{len(records)}"
        records.append((day,tid,acc,cat,amount,narration))
        return tid
    for month in range(12):
        day=date(2026+(month>=6),1+(month+6)%12,1)
        cats=rng.choices(CATEGORIES[:-1],k=3)+(['salary'] if profile=='salaried' else ['business_receipt']*4)
        for cat in cats:
            idx=CATEGORIES.index(cat)
            v=level if cat=='salary' else rng.randint(2,180)*rng.choice([10,100,500])+rng.choice([0,0,7])
            t=post(day+timedelta(days=rng.randrange(25)),rng.choice(accounts),cat,v if idx<10 else -v,f'REF{rng.randrange(100000,999999)}')
            if cat=='cash_withdrawal': cash+=v
            elif cat in ('asset_purchase','investment','loan_given_or_repaid'): assets+=v
            elif cat=='loan_received': loans+=v
            elif cat=='asset_sale_proceeds':
                costs[t]=v*4//5
                assets-=costs[t]
                wealth+=v-costs[t]
            else: wealth+=v if idx<10 else -v
        left,right=rng.sample(accounts,2)
        v=rng.randrange(2,160)*100
        fee=rng.choice([0,0,25,50])
        ref=f'REF{rng.randrange(100000,999999)}'
        d=post(day,left,'own_transfer',-v-fee,ref)
        c=post(day+timedelta(days=rng.randrange(3)),right,'own_transfer',v,ref)
        pairs.add((d,c))
        wealth-=fee
    balances=opening['banks'].copy()
    rows,labels=[],[]
    for day,tid,acc,cat,v,narration in sorted(records):
        balances[acc]+=v
        rows.append(Transaction(tid,acc,day.isoformat(),narration,max(0,-v),max(0,v),balances[acc]))
        labels.append(cat)
    return Person(rows,labels,pairs,opening,dict(banks=balances,cash=cash,assets={'portfolio':assets},liabilities={'loans':loans}),costs,wealth,profile)


def training_variants(rows:list[Transaction],labels:list[str],seed:int=2129)->tuple[list[Transaction],list[str]]:
    """Train-only surface changes; all amount/date fields stay attached to each posting.

    Bank shorthand often identifies a channel rather than its economic purpose. The
    generator retains hidden purpose as truth in the main benchmark; these deliberately
    selected training-only variants teach the distinction when evaluating an isolated row.
    """
    from dataclasses import replace
    rng=Random(seed)
    variants=[]
    targets=[]
    for t,label in zip(rows,labels):
        if rng.random()>.35: continue
        s=t.narration
        category_index=CATEGORIES.index(label)
        phrases=VOCAB[category_index].split('|')
        cue=next((p for p in phrases if p in s),None)
        if cue is not None:
            variant=rng.choice([cue, f"{cue} CHNL {rng.randrange(100,999)}", f"{cue} ON-LINE",f"MOBILE: {cue}"])
            if label=='own_transfer' and 'SELF' not in variant and 'OWN' not in variant:
                label='other_in' if t.credit else 'other_out'
        else:
            variant=rng.choice(('IBFT', 'TRANSFER', 'FT', 'CHQ', 'TRF', 'RAAST'))
            label='other_in' if t.credit else 'other_out'
        variants.append(replace(t,narration=variant))
        targets.append(label)
    return variants,targets
