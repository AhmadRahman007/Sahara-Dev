"""
The hand-written test set: questions a salaried SAHARA user would really ask, each with the chunks of
the law database that answer it (checked by reading them). Never used for training.

    python build_handwritten_test.py      -> data/test_handwritten.jsonl

A question counts as answered at rank k if ANY of its gold chunks is in the top k (chunk level), or if
any chunk from one of its gold sections is (section level). Review the gold lists before the defense:
add a chunk if it also answers the question, remove one if it doesn't.
"""
from __future__ import annotations

from common import DATA, load_corpus, section_key, write_jsonl

SLABS = ["ordinance:(1):2313", "ordinance:(2):2307", "wht_card:WHT_149_p1_10:10", "wht_card:WHT_149_p1_11:11",
         "wht_card:WHT_149_p1_12:12", "wht_card:WHT_149_p2_13:13", "wht_card:WHT_149_p2_14:14",
         "wht_card:WHT_149_p2_15:15"]
PLOT_BUY = ["ordinance:(1):2241", "wht_card:WHT_236KPurchaseofImmovableProperty_p2_181:181",
            "wht_card:WHT_236KPurchaseofImmovableProperty_p2_182:182",
            "wht_card:WHT_236KPurchaseofImmovableProperty_p2_183:183"]
LATE = ["ordinance:(1):1542", "ordinance:(3):1546", "ordinance:182(1):1539"]

# (topic, question, gold chunk ids)
QUESTIONS: list[tuple[str, str, list[str]]] = [
    # Salary
    ("salary", "Is my salary taxable, and under which head of income is it charged?",
     ["ordinance:12(1):250", "ordinance:12(2):251"]),
    ("salary", "What counts as salary? Does it include allowances, bonus and perks from my employer?",
     ["ordinance:12(2):251"]),
    ("salary", "How does my employer decide how much tax to deduct from my salary every month?",
     ["ordinance:149(1):1294", "ordinance:(2):1296"]),
    ("salary", "Is the medical allowance I get from my employer tax free?", ["ordinance:(139):3796"]),
    ("salary", "What are the income tax rates for salaried people this year?", SLABS),
    ("salary", "Do the salaried tax rates apply to me only if most of my income is salary?", ["ordinance:(2):2307"]),
    ("salary", "My taxable income is more than 10 million rupees. Do I have to pay a surcharge?",
     ["ordinance:2:131", "ordinance:2(4AB):130"]),
    ("salary", "I received arrears of last year's salary. Can they be taxed at last year's rates?",
     ["ordinance:(7)(a):257", "ordinance:(8):258"]),
    ("salary", "My employer gave me an interest-free loan. Is that taxable for me?", ["ordinance:(7)(1):260"]),
    ("salary", "My company provides me a house to live in. How is that taxed?",
     ["ordinance:(12):3591", "ordinance:(14):3593"]),
    ("salary", "My employer waived a loan I owed them. Is the waived amount taxable?", ["ordinance:(9)(3):262"]),
    ("salary", "I got shares under my company's employee share scheme. Are they taxed as salary?",
     ["ordinance:14(2):264"]),
    # Deductions and credits
    ("deductions", "Can I get tax relief for my children's school fees?",
     ["ordinance:(60D):1788", "ordinance:(4):520", "ordinance:(5):521"]),
    ("deductions", "Which parent can claim the allowance for children's tuition fees?", ["ordinance:(4):520"]),
    ("deductions", "Is the school fee allowance taken into account when my employer deducts tax monthly?",
     ["ordinance:(5):521"]),
    ("credits", "Do I get a tax credit for donations to a charity?", ["ordinance:(1):522", "ordinance:(2)(2):523"]),
    ("credits", "How is the tax credit on charitable donations calculated?", ["ordinance:(2)(2):523"]),
    ("credits", "Is there any tax benefit for contributing to a voluntary pension scheme?",
     ["ordinance:63(1):527", "ordinance:(2):531"]),
    ("credits", "I pay markup on a house loan from a bank. Can I claim a tax credit?", ["ordinance:63A(1):534"]),
    # Other income
    ("rent", "I rent out my flat. How is the rent I receive taxed?",
     ["ordinance:na:derived:25", "ordinance:15(2):270"]),
    ("rent", "What expenses can I deduct from my rental income?",
     ["ordinance:15A(1):278", "ordinance:(h):281", "ordinance:(i):282", "ordinance:(j):283"]),
    ("rent", "My tenant is a company and deducts tax from my rent. What rate applies?",
     ["ordinance:(1):1381", "ordinance:(1):3641", "wht_card:WHT_155_p1_115:115", "wht_card:WHT_155_p1_116:116",
      "wht_card:WHT_155_p1_117:117"]),
    ("profit", "How is the profit on my bank savings account taxed?",
     ["ordinance:7B(1):218", "ordinance:(2)(2):219", "ordinance:(1):1300"]),
    ("profit", "Does the bank reduce my Zakat before deducting tax on my profit?", ["ordinance:(1):1300"]),
    # Bills
    ("bills", "Is the tax deducted on my mobile phone and internet bills adjustable?",
     ["wht_card:WHT_236_p1_170:170", "wht_card:WHT_236_p1_171:171", "ordinance:(1):2508"]),
    ("bills", "Why is income tax charged on my electricity bill?",
     ["ordinance:(1):2210", "ordinance:(2):2211", "ordinance:(3):2212"]),
    ("bills", "Can I adjust the advance tax collected on my electricity bill against my income tax?",
     ["ordinance:(a):2217", "ordinance:(b):2218", "ordinance:(4):2213"]),
    # Vehicles
    ("vehicles", "How much advance tax is charged when I register a new 1300cc car?",
     ["wht_card:WHT_231B_p1_124:124", "ordinance:(2A):2178"]),
    ("vehicles", "Is the advance tax I paid on registering my car adjustable against my income tax?",
     ["ordinance:(5):2181"]),
    ("vehicles", "What is the advance tax collected along with the yearly token tax on my car?",
     ["ordinance:234(1):3676", "ordinance:234(5):3681"]),
    ("vehicles", "Do I still pay advance tax with the token tax once my car is more than ten years old?",
     ["ordinance:234(2A):3678"]),
    # Property
    ("property", "How much advance tax do I pay when buying a plot?", PLOT_BUY),
    ("property", "Can the advance tax I paid on buying property be adjusted?", ["ordinance:(2):2249"]),
    ("property", "What tax is collected when I sell my house?",
     ["ordinance:(1):2229", "ordinance:(2):2231", "wht_card:WHT_236C_p1_174:174"]),
    ("property", "If I buy and sell a property in the same tax year, is the advance tax a minimum tax?",
     ["ordinance:(2):2231"]),
    ("property", "Is the gain on selling a plot taxable?",
     ["ordinance:na:derived:35", "ordinance:na:derived:34", "ordinance:(c)(c):402"]),
    # Gifts and loans
    ("gifts", "My father gave me money as a gift. Is it taxable?", ["ordinance:(Ia):424", "ordinance:(3):423"]),
    ("gifts", "Who counts as a relative for income tax purposes?",
     ["ordinance:(5):658", "ordinance:(5) (i)(a):659", "ordinance:(5) (i)(b):660"]),
    ("gifts", "I took a loan from a friend in cash. Can it be treated as my income?", ["ordinance:(3):423"]),
    # Filing
    ("filing", "Who is required to file an income tax return?", ["ordinance:114(1):933", "ordinance:114(ab):935"]),
    ("filing", "What is the last date for a salaried person to file the income tax return?",
     ["ordinance:(a):1830", "ordinance:(2)(b):981", "ordinance:(3):1826"]),
    ("filing", "Can I revise my return after filing it if I made a mistake?", ["ordinance:(6):947", "ordinance:2(1):948"]),
    ("filing", "Do I have to submit a wealth statement with my tax return?",
     ["ordinance:(2):970", "ordinance:116(1):967"]),
    ("filing", "When do I need to file a foreign income and assets statement?",
     ["ordinance:116A.(1):971", "ordinance:116A.(1A):972"]),
    ("filing", "What is the penalty for filing my tax return late?", LATE),
    ("filing", "How do I claim a refund of the extra tax deducted from me?",
     ["ordinance:170(1):1445", "ordinance:170(2):1447", "ordinance:170(4):1449"]),
    ("filing", "How long must I keep my salary certificates and tax records?",
     ["ordinance:174(3):1486", "ordinance:174(1):1484"]),
    ("filing", "Who is a resident individual for tax purposes?",
     ["ordinance:82(a):651", "ordinance:82(ab):652", "ordinance:82(b):653", "ordinance:82(d):654"]),
    ("filing", "What is the active taxpayers list?", ["ordinance:181A.(1):1529", "ordinance:181A.(2):1530"]),
    ("filing", "How do I register with FBR and get a national tax number?", ["ordinance:181(1):1525"]),
    ("filing", "Do I have to pay advance tax in quarterly instalments?",
     ["ordinance:147(1):1245", "ordinance:(5):1254"]),
    ("wealth", "Can FBR tax money in my bank account that I cannot explain?",
     ["ordinance:111(1):914", "ordinance:(2)(i):915"]),
    ("wealth", "My brother sends me money from abroad through the bank. Can it be treated as unexplained income?",
     ["ordinance:(4)(4):920"]),
    # Roman Urdu, as users type it
    ("roman_urdu", "salary pe tax kitna katega is saal?", SLABS),
    ("roman_urdu", "meri gari ki registration pe jo advance tax diya wo adjust ho sakta hai?",
     ["ordinance:(5):2181"]),
    ("roman_urdu", "plot khareedne pe kitna advance tax lagta hai", PLOT_BUY),
    ("roman_urdu", "return late file karne pe jurmana kitna hai", LATE),
    ("roman_urdu", "bachon ki school fees pe tax mein koi chhoot milti hai?",
     ["ordinance:(60D):1788", "ordinance:(4):520"]),
    ("roman_urdu", "bhai ne bahar se bank ke through paise bheje, kya un pe tax lagega?", ["ordinance:(4)(4):920"]),
    ("roman_urdu", "abbu ne gift mein paise diye hain, kya ye income mein count hoga?",
     ["ordinance:(Ia):424", "ordinance:(3):423"]),
]


def main() -> None:
    corpus = {c["id"]: c for c in load_corpus()}
    rows, problems = [], []
    for n, (topic, q, gold) in enumerate(QUESTIONS, start=1):
        missing = [g for g in gold if g not in corpus]
        if missing:
            problems.append((q, missing))
        sections = sorted({k for g in gold if g in corpus for k in [section_key(corpus[g]["meta"], g)] if k})
        rows.append({"qid": f"hw{n:03d}", "topic": topic, "question": q, "gold_chunks": gold,
                     "gold_sections": sections, "source": "handwritten"})
    if problems:
        raise SystemExit("Gold chunks not in the database:\n" + "\n".join(f"  {q}: {m}" for q, m in problems))
    write_jsonl(DATA / "test_handwritten.jsonl", rows)
    print(f"{len(rows)} questions -> {DATA / 'test_handwritten.jsonl'}")


if __name__ == "__main__":
    main()
