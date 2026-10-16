"""
Hand-labelled test set for the orchestrator: which law agent should answer each question.
Written by hand before the classifier was trained; never trained on.

    python test_handwritten.py      -> data/test_handwritten.jsonl
"""
from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

ROWS: list[tuple[str, str]] = [
    # salaried --------------------------------------------------------------------------------------------------
    ("Is my medical allowance taxable?", "salaried"), ("How is my annual bonus taxed?", "salaried"),
    ("My employer gives me a car for office use, is it added to my income?", "salaried"),
    ("How much tax will be deducted from a monthly pay of 250,000?", "salaried"),
    ("I switched jobs in March, how do I combine the tax from both employers?", "salaried"),
    ("Is the money I get when I leave the job from the provident fund taxed?", "salaried"),
    ("Can I get back the extra tax my employer deducted?", "salaried"),
    ("Are arrears of pay taxed at last year's rates?", "salaried"),
    ("Is the house rent allowance exempt?", "salaried"),
    ("tankhwah pe kitna tax katta hai", "salaried"), ("bonus pe tax kaise lagta hai", "salaried"),
    ("meri salary 1 lakh 80 hazar hai kitna tax banta hai", "salaried"),
    ("job chorne pe gratuity milegi uspe tax hai?", "salaried"),
    ("Does my employer have to give me a tax deduction certificate?", "salaried"),
    ("Is overtime part of taxable pay?", "salaried"),
    ("Is the free lunch at my office a taxable benefit?", "salaried"),
    ("My company pays my children's school fees, is that taxable for me?", "salaried"),
    ("I get leave encashment when I retire, how is it taxed?", "salaried"),
    ("employer ne zyada tax kaat liya wapis kaise milega", "salaried"),
    ("Is a loan from my employer at zero interest taxed?", "salaried"),
    ("What is the tax slab for salaried individuals this year?", "salaried"),
    ("Do I need to file a return if my only income is my pay and tax was deducted?", "salaried"),
    # business --------------------------------------------------------------------------------------------------
    ("What is the minimum tax on the turnover of a retailer?", "business"),
    ("How is the income of a partnership firm taxed?", "business"),
    ("I run a grocery shop, do I need to file a return?", "business"),
    ("Can my company carry forward last year's losses?", "business"),
    ("What tax rate applies to a private limited company?", "business"),
    ("Do I have to deduct tax when I pay my suppliers?", "business"),
    ("How is depreciation on machinery claimed?", "business"),
    ("meri dukaan hai kitna tax dena parta hai", "business"),
    ("karobar ka nuqsan agle saal adjust ho sakta hai?", "business"),
    ("What is the tax on commercial electricity connections?", "business"),
    ("Is an AOP taxed like an individual?", "business"),
    ("What expenses can a factory deduct from its income?", "business"),
    ("Do importers pay advance tax at the port?", "business"),
    ("What is the fixed tax for small traders and shopkeepers?", "business"),
    ("How do I register my business with FBR?", "business"),
    ("Is super tax charged on companies with high income?", "business"),
    ("Does a restaurant have to collect any income tax from customers?", "business"),
    ("company ke dividend pe kitna tax hai jab wo shareholders ko deti hai", "business"),
    ("What records must a business keep for tax?", "business"),
    ("Can a sole proprietor claim rent of the shop as an expense?", "business"),
    # freelancer ------------------------------------------------------------------------------------------------
    ("I work on Upwork, how much tax do I pay?", "freelancer"),
    ("Is my Fiverr income taxable in Pakistan?", "freelancer"),
    ("Do I need to register with PSEB as a freelancer?", "freelancer"),
    ("How are YouTube earnings taxed?", "freelancer"),
    ("I design logos for clients in the UK and they pay me through Payoneer, what tax applies?", "freelancer"),
    ("Is IT export income taxed at a reduced rate?", "freelancer"),
    ("main freelancing karta hoon return file karni zaroori hai?", "freelancer"),
    ("TikTok se paise kamata hoon tax lagega?", "freelancer"),
    ("Do I pay tax on money a US client sends me for software development?", "freelancer"),
    ("Is the bank's deduction on my foreign remittance for freelance work final tax?", "freelancer"),
    ("How do content creators file their taxes?", "freelancer"),
    ("upwork ki earning pe bank kitna tax kaat'ta hai", "freelancer"),
    ("I teach Quran online to students in Canada, is that income taxable?", "freelancer"),
    ("Can a freelancer claim the cost of a laptop?", "freelancer"),
    ("I make mobile apps for an Australian company as a contractor, how am I taxed?", "freelancer"),
    ("instagram page se income hai uska tax", "freelancer"),
    ("Is income from export of computer services exempt?", "freelancer"),
    ("I get paid in dollars for writing articles online, do I owe tax?", "freelancer"),
    # general ---------------------------------------------------------------------------------------------------
    ("What is a filer?", "general"), ("How do I get on the active taxpayers list?", "general"),
    ("What is the penalty for filing the return late?", "general"),
    ("How much advance tax is charged when I buy a plot?", "general"),
    ("Is there tax on selling a house I owned for 10 years?", "general"),
    ("What is the token tax on a 1300cc car?", "general"),
    ("How is profit on my savings account taxed?", "general"),
    ("Is a gift from my mother taxable?", "general"), ("Do I pay tax on inherited land?", "general"),
    ("What goes in the wealth statement?", "general"), ("How do I apply for a tax refund?", "general"),
    ("How do I get an NTN?", "general"), ("Why is tax deducted on my mobile phone bill?", "general"),
    ("plot khareedne pe kitna tax hai", "general"), ("filer kaise bante hain", "general"),
    ("gari ki registration pe advance tax kitna hai", "general"),
    ("prize bond ka inaam nikla to tax katega?", "general"),
    ("What happens if I don't respond to an FBR notice?", "general"),
    ("How is rental income from a house taxed?", "general"),
    ("What is the tax on dividends from shares?", "general"),
    ("Can Zakat be deducted from my taxable income?", "general"),
    ("Do non filers pay more tax on bank withdrawals?", "general"),
    ("What is the last date to file the return this year?", "general"),
    ("bijli ke bill pe tax kyun lagta hai", "general"),
]


def main() -> None:
    DATA.mkdir(exist_ok=True)
    seen = set()
    with open(DATA / "test_handwritten.jsonl", "w", encoding="utf-8") as f:
        for text, label in ROWS:
            assert text.lower() not in seen, text
            seen.add(text.lower())
            f.write(json.dumps({"text": text, "label": label}, ensure_ascii=False) + "\n")
    print(f"{len(ROWS)} hand-labelled questions -> data/test_handwritten.jsonl")


if __name__ == "__main__":
    main()
