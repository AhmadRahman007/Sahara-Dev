"""
The hand-written test set for the father agent's router: messages as users type them, with the question that was
on screen. Written separately from the training data (build_data.py) and never trained on.

    python test_handwritten.py      -> data/test_handwritten.jsonl

Each row: the message, the question on screen, the right kind (label), and for answers the right yes / no for
every question the message answers ("I have a car but no plot" answers two). evaluate_router.py scores the
trained classifier and the old keyword rules on it.
"""
from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

R, P, B, F = "gates.resident", "gates.pensioner", "gates.business_or_freelance", "gates.foreign_over_limit"
FL, OT, CJ, BO = "answers.filed_last_year", "answers.filed_on_time", "answers.changed_jobs", "answers.bonus_or_arrears"
MC, VE, PR, OI = "answers.married_or_children", "answers.vehicles", "answers.property", "answers.other_income"
ZA, LO, GI, OA = "answers.zakat_donations_pension", "answers.loans", "answers.gifts", "answers.other_assets"

# (message, question on screen, label, extra answers {question id: yes/no} beyond the question on screen)
ROWS: list[tuple[str, str, str, dict]] = [
    # --- yes ---------------------------------------------------------------------------------------------------
    ("Yes", R, "yes", {}), ("yes.", FL, "yes", {}), ("YES!", BO, "yes", {}), ("yea", MC, "yes", {}),
    ("ji haan", R, "yes", {}), ("Haanji", FL, "yes", {}), ("han", VE, "yes", {}), ("jee", PR, "yes", {}),
    ("haan bilkul", CJ, "yes", {}), ("yes I did file", FL, "yes", {}), ("yes, in October", FL, "yes", {}),
    ("I filed it myself on IRIS", FL, "yes", {}), ("main filer hoon", FL, "yes", {}),
    ("yes I'm married and have 3 kids", MC, "yes", {}), ("shadi shuda hoon", MC, "yes", {}),
    ("I have a Honda Civic", VE, "yes", {}), ("haan gari hai", VE, "yes", {}),
    ("we bought a plot in DHA last year", PR, "yes", {}), ("haan aik plot hai", PR, "yes", {}),
    ("yes I got my annual bonus", BO, "yes", {}), ("bonus mila tha march mein", BO, "yes", {}),
    ("switched companies in feb", CJ, "yes", {}), ("haan job change ki thi", CJ, "yes", {}),
    ("I paid zakat in ramzan", ZA, "yes", {}), ("haan zakat di thi", ZA, "yes", {}),
    ("yes, I have a car loan from Meezan", LO, "yes", {}), ("my mother gave me gold", GI, "yes", {}),
    ("some prize bonds and a bit of gold", OA, "yes", {}), ("i live in islamabad", R, "yes", {}),
    ("pura saal yahin tha", R, "yes", {}), ("I get rent from a shop", OI, "yes", {}),
    ("yup", OT, "yes", {}), ("on time yes", OT, "yes", {}), ("sure did", FL, "yes", {}),
    ("affirmative", R, "yes", {}), ("correct", R, "yes", {}), ("Ji bilkul sahi", R, "yes", {}),
    ("g", FL, "yes", {}), ("ya i did", CJ, "yes", {}), ("yes twice actually", CJ, "yes", {}),
    # --- no ----------------------------------------------------------------------------------------------------
    ("No", R, "no", {}), ("no.", P, "no", {}), ("NO!!", B, "no", {}), ("nope", F, "no", {}),
    ("nahi", FL, "no", {}), ("Nahin", VE, "no", {}), ("ji nahi", PR, "no", {}), ("nhi", BO, "no", {}),
    ("nai", CJ, "no", {}), ("bilkul nahi", P, "no", {}), ("I'm not retired, I'm 32", P, "no", {}),
    ("still working, no pension", P, "no", {}), ("only my job, no business", B, "no", {}),
    ("sirf salary hai", B, "no", {}), ("nothing outside pakistan", F, "no", {}),
    ("never filed before", FL, "no", {}), ("pehli baar kar raha hoon", FL, "no", {}),
    ("this is my first time", FL, "no", {}), ("same company since 2019", CJ, "no", {}),
    ("aik hi job hai", CJ, "no", {}), ("no bonus this year sadly", BO, "no", {}),
    ("bonus nahi mila", BO, "no", {}), ("I'm single", MC, "no", {}), ("abhi shadi nahi hui", MC, "no", {}),
    ("I don't have a car", VE, "no", {}), ("koi gari nahi hai", VE, "no", {}),
    ("I live on rent", PR, "no", {}), ("apna ghar nahi hai", PR, "no", {}),
    ("no other income", OI, "no", {}), ("salary ke ilawa kuch nahi", OI, "no", {}),
    ("didn't pay zakat", ZA, "no", {}), ("no loans", LO, "no", {}), ("koi qarz nahi liya", LO, "no", {}),
    ("no gifts", GI, "no", {}), ("no gold or shares", OA, "no", {}), ("it was late", OT, "no", {}),
    ("I filed after the deadline", OT, "no", {}), ("never", P, "no", {}), ("not at all", F, "no", {}),
    ("no I did not", FL, "no", {}), ("i didnt", BO, "no", {}), ("nope never", LO, "no", {}),
    ("na", GI, "no", {}), ("not really", OI, "no", {}),
    # --- answers to more than one question ---------------------------------------------------------------------
    ("I have a car but no property", VE, "yes", {PR: False}),
    ("no car, but I own a house", VE, "no", {PR: True}),
    ("gari hai lekin plot nahi", VE, "yes", {PR: False}),
    ("I'm married and I paid zakat", MC, "yes", {ZA: True}),
    ("no loans and no gifts", LO, "no", {GI: False}),
    ("yes, and I also got a bonus", CJ, "yes", {BO: True}),
    ("haan, aur bonus bhi mila", CJ, "yes", {BO: True}),
    ("I live here and I'm not retired", R, "yes", {P: False}),
    ("no, and I don't have a car either", MC, "no", {VE: False}),
    ("nahi, gari bhi nahi hai", PR, "no", {}),          # vehicles was asked before property: not open any more
    # --- law ---------------------------------------------------------------------------------------------------
    ("what counts as a vehicle?", VE, "law", {}), ("does a motorcycle count", VE, "law", {}),
    ("is my wife's jewellery included?", OA, "law", {}), ("do prize bonds count as assets", OA, "law", {}),
    ("what is the ATL", FL, "law", {}), ("how do I check if I'm a filer", FL, "law", {}),
    ("what's the penalty if I filed late?", OT, "law", {}), ("is bonus taxed separately?", BO, "law", {}),
    ("how much tax do i pay on 150k salary", CJ, "law", {}), ("kya bonus pe tax lagta hai?", BO, "law", {}),
    ("gari pe kitna tax lagta hai", VE, "law", {}), ("plot bechne pe kitna tax katega", PR, "law", {}),
    ("zakat se tax kam hota hai kya", ZA, "law", {}), ("donation ka tax credit kitna milta hai", ZA, "law", {}),
    ("is a gift from my brother taxable?", GI, "law", {}), ("inheritance pe tax hai?", GI, "law", {}),
    ("how is rental income taxed", OI, "law", {}), ("tax on bank profit for filers", OI, "law", {}),
    ("Is medical allowance exempt", CJ, "law", {}), ("what is 183 days rule", R, "law", {}),
    ("am I a resident if I worked in Dubai for 4 months?", R, "law", {}),
    ("do freelancers pay less tax", B, "law", {}), ("is pension taxable in pakistan", P, "law", {}),
    ("if I sold my car do I need to show it", VE, "law", {}), ("loan wealth statement mein dikhana hai?", LO, "law", {}),
    ("what is the last date for filing return", FL, "law", {}), ("tell me about tax on property purchase", PR, "law", {}),
    ("explain advance tax on electricity bills", OI, "law", {}), ("non filer pe kitna zyada tax hai", FL, "law", {}),
    ("meri salary 80 hazar hai kitna tax banta hai", CJ, "law", {}), ("can I claim tax back on my kids' school fee", MC, "law", {}),
    ("I have a car, do I pay tax on it every year?", VE, "law", {}),
    ("haan gari hai, uska token tax kitna hai?", VE, "law", {}),
    ("what tax is deducted when I withdraw cash", OA, "law", {}), ("refund kaise milega", FL, "law", {}),
    ("how much is withholding on dividends", OA, "law", {}), ("what is super tax", BO, "law", {}),
    # --- clarify -----------------------------------------------------------------------------------------------
    ("what do you mean?", VE, "clarify", {}), ("i dont understand", R, "clarify", {}),
    ("samajh nahi aya", F, "clarify", {}), ("kya matlab?", FL, "clarify", {}),
    ("can you explain the question", F, "clarify", {}), ("why do you need this?", MC, "clarify", {}),
    ("ye kyun pooch rahe ho", MC, "clarify", {}), ("explain in urdu please", R, "clarify", {}),
    ("huh?", P, "clarify", {}), ("what should I answer here", OI, "clarify", {}),
    ("matlab kya hai iska", ZA, "clarify", {}), ("I'm confused", F, "clarify", {}),
    # --- greeting / thanks -------------------------------------------------------------------------------------
    ("hello", R, "greeting", {}), ("Assalam o Alaikum", R, "greeting", {}), ("hi there!", R, "greeting", {}),
    ("aoa", FL, "greeting", {}), ("kya haal hai", VE, "greeting", {}), ("good morning", R, "greeting", {}),
    ("allah hafiz", OA, "greeting", {}), ("bye", OA, "greeting", {}),
    ("thanks!", VE, "thanks", {}), ("thank you so much", PR, "thanks", {}), ("shukriya", FL, "thanks", {}),
    ("JazakAllah", R, "thanks", {}), ("thx", CJ, "thanks", {}), ("bohat shukriya bhai", OI, "thanks", {}),
    # --- unclear -----------------------------------------------------------------------------------------------
    ("maybe", FL, "unclear", {}), ("not sure", OT, "unclear", {}), ("i dont know", CJ, "unclear", {}),
    ("pata nahi", OT, "unclear", {}), ("mujhe yaad nahi", OT, "unclear", {}), ("hmm", VE, "unclear", {}),
    ("ok", R, "unclear", {}), ("asdfgh", R, "unclear", {}), ("let me check and tell you", LO, "unclear", {}),
    ("shayad", GI, "unclear", {}), ("idk", BO, "unclear", {}), ("...", R, "unclear", {}),
    ("check kar ke batata hoon", OA, "unclear", {}), ("I can't remember", OT, "unclear", {}),
    ("500000", OI, "unclear", {}), ("acha", R, "unclear", {}),
    # --- off topic ---------------------------------------------------------------------------------------------
    ("tell me a joke", R, "offtopic", {}), ("who are you?", R, "offtopic", {}),
    ("what's the weather in lahore", VE, "offtopic", {}), ("dollar rate kya hai aaj", FL, "offtopic", {}),
    ("who won the psl final", CJ, "offtopic", {}), ("how do I cook karahi", MC, "offtopic", {}),
    ("are you chatgpt", R, "offtopic", {}), ("tum kaun ho", R, "offtopic", {}),
]


# Set 2: written after the first evaluation (which was used to find the router's weak spots), before the fixes were
# scored on it. It is the clean measure of the final router.
ROWS_2: list[tuple[str, str, str, dict]] = [
    # yes
    ("yes ma'am", R, "yes", {}), ("haan jee", P, "yes", {}), ("yeah sure", FL, "yes", {}),
    ("Yes, through a consultant", FL, "yes", {}), ("i am a filer since 2020", FL, "yes", {}),
    ("filed it in august", OT, "yes", {}), ("got arrears from my old employer", BO, "yes", {}),
    ("bonus aya tha december mein", BO, "yes", {}), ("married hoon", MC, "yes", {}),
    ("we have one daughter", MC, "yes", {}), ("a Suzuki Cultus", VE, "yes", {}),
    ("bike hai aik", VE, "yes", {}), ("I own a 5 marla house", PR, "yes", {}),
    ("haan ek flat hai", PR, "yes", {}), ("i earn profit on my savings", OI, "yes", {}),
    ("gave zakat this ramadan", ZA, "yes", {}), ("I owe my uncle 2 lakh", LO, "yes", {}),
    ("dad gave me 5 lakh", GI, "yes", {}), ("ghar mein thora cash hai", OA, "yes", {}),
    ("I do some freelance work", B, "yes", {}), ("I've been here all year", R, "yes", {}),
    ("Ji, retire ho chuka hoon", P, "yes", {}), ("yesss", CJ, "yes", {}), ("right", R, "yes", {}),
    # no
    ("no ma'am", R, "no", {}), ("nahi jee", P, "no", {}), ("nopes", FL, "no", {}),
    ("im not a filer", FL, "no", {}), ("i havent changed jobs", CJ, "no", {}),
    ("didnt get any bonus", BO, "no", {}), ("unmarried", MC, "no", {}),
    ("dont own a car", VE, "no", {}), ("koi property nahi", PR, "no", {}),
    ("no rent or profit", OI, "no", {}), ("no zakat this year", ZA, "no", {}),
    ("haven't borrowed anything", LO, "no", {}), ("nobody gave me anything", GI, "no", {}),
    ("no gold, no shares", OA, "no", {}), ("I just have a job", B, "no", {}),
    ("everything I have is in Pakistan", F, "no", {}), ("not retired", P, "no", {}),
    ("filed late unfortunately", OT, "no", {}), ("nah", CJ, "no", {}), ("bilkul bhi nahi", GI, "no", {}),
    # several answers
    ("car yes, property no", VE, "yes", {PR: False}),
    ("no bonus but I did change jobs", CJ, "yes", {BO: False}),
    ("I'm married, no kids, and I don't own a car", MC, "yes", {VE: False}),
    ("koi loan nahi, lekin abbu se gift mila", LO, "no", {GI: True}),
    ("no property and no other income", PR, "no", {OI: False}),
    # law
    ("does a rickshaw count as a vehicle?", VE, "law", {}), ("is my car loan an asset or liability", LO, "law", {}),
    ("do I show my wife's car in my wealth statement", VE, "law", {}), ("how is gold valued", OA, "law", {}),
    ("what tax do non filers pay on property", PR, "law", {}), ("bonus pe tax kaise calculate hota hai", BO, "law", {}),
    ("plot ka capital gain tax kitna hai", PR, "law", {}), ("kya zakat wealth statement mein jati hai", ZA, "law", {}),
    ("how much tax will I pay on 2 lakh salary", CJ, "law", {}), ("what is the late filing penalty", OT, "law", {}),
    ("can a freelancer file as salaried", B, "law", {}), ("inherited property ka kya karna hai", GI, "law", {}),
    ("Do I need to declare prize bonds", OA, "law", {}), ("what's the tax on profit from a savings account", OI, "law", {}),
    # clarify
    ("I don't get what you're asking", R, "clarify", {}), ("kya poochna chahte ho", F, "clarify", {}),
    ("what does this include", OA, "clarify", {}), ("could you explain that", OI, "clarify", {}),
    ("sawal dobara samjhao", ZA, "clarify", {}), ("why does it matter", MC, "clarify", {}),
    # greeting, thanks
    ("hey!", R, "greeting", {}), ("salam alaikum", R, "greeting", {}), ("how r u", FL, "greeting", {}),
    ("khuda hafiz", OA, "greeting", {}), ("thanks a ton", VE, "thanks", {}), ("shukriya ji", PR, "thanks", {}),
    ("thank you!", R, "thanks", {}),
    # unclear
    ("not sure tbh", FL, "unclear", {}), ("hmm let me think", VE, "unclear", {}), ("yaad nahi aa raha", OT, "unclear", {}),
    ("ok sure whatever", R, "unclear", {}), ("lol", MC, "unclear", {}), ("2", CJ, "unclear", {}),
    ("pata nahi bhai", OI, "unclear", {}), ("can I skip this", LO, "unclear", {}),
    # off topic
    ("what is the time", R, "offtopic", {}), ("recommend me a phone", VE, "offtopic", {}),
    ("how to make chai", MC, "offtopic", {}), ("who is the best batsman", CJ, "offtopic", {}),
    ("tumhe kis ne banaya", R, "offtopic", {}), ("sing me a song", R, "offtopic", {}),
]


def write(rows, path: Path) -> None:
    seen = set()
    with open(path, "w", encoding="utf-8") as f:
        for text, pending, label, extra in rows:
            assert text.lower() not in seen, f"duplicate test message: {text}"
            seen.add(text.lower())
            answers = {pending: label == "yes", **extra} if label in ("yes", "no") else {}
            f.write(json.dumps({"text": text, "pending": pending, "label": label, "answers": answers},
                               ensure_ascii=False) + "\n")


def main() -> None:
    DATA.mkdir(exist_ok=True)
    write(ROWS, DATA / "test_handwritten.jsonl")
    write(ROWS_2, DATA / "test_handwritten_2.jsonl")
    overlap = {r[0].lower() for r in ROWS} & {r[0].lower() for r in ROWS_2}
    assert not overlap, overlap
    print(f"{len(ROWS)} messages -> data/test_handwritten.jsonl, {len(ROWS_2)} -> data/test_handwritten_2.jsonl")


if __name__ == "__main__":
    main()
