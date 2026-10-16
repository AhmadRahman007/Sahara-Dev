"""
Training data for the father agent's message classifier.

    python build_data.py

Every chat message the father agent receives is one of 8 kinds:

    yes        answers the question on screen with yes     ("haan ji", "I bought a car in March")
    no         answers it with no                          ("nahi", "never filed one")
    law        a question about tax law                    ("is my bonus taxed?", "plot pe kitna tax lagta hai")
    clarify    asks what the question on screen means      ("what do you mean?", "samajh nahi aaya")
    greeting   hello / how are you / bye                   ("aoa", "kaise ho", "allah hafiz")
    thanks     thanks                                      ("shukriya", "thanks a lot")
    unclear    not an answer: unsure, filler, noise         ("pata nahi", "maybe", "hmm", "asdf")
    offtopic   not about taxes                              ("tell me a joke", "cricket score?")

Where the examples come from:
    law      the law questions generated for the search model (training/retriever/data/train.jsonl: real
             questions about the law, English and Roman Urdu) + written here (questions about
             the intake questions themselves, questions without a question mark)
    others   written here: phrases in English and Roman Urdu combined with fillers, spelling variants, the intake
             questions' own topics ("meri koi gari nahi"), casing, punctuation and small typos

Writes data/train.jsonl and data/val.jsonl ({"text", "label"}), split by phrase family so near-identical
variants of one phrase don't land on both sides. The hand-written test set (test_handwritten.py) is written
separately and never used for training.
"""
from __future__ import annotations

import collections
import hashlib
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
RETRIEVER_DATA = HERE.parent / "retriever" / "data"
SEED = 13
LABELS = ["yes", "no", "law", "clarify", "greeting", "thanks", "unclear", "offtopic"]

# ------------------------------------------------------------------------------------------------------------
# yes / no: plain answers
# ------------------------------------------------------------------------------------------------------------
YES_PLAIN = [
    "yes", "yes I did", "yes I do", "yes I have", "yes I am", "yeah", "yeah I did", "yep", "yup", "ya", "yea",
    "sure", "of course", "absolutely", "definitely", "correct", "that's right", "that is correct", "right",
    "true", "affirmative", "yes sir", "yes please", "indeed", "I did", "I do", "I have", "I am", "yes, once",
    "yes twice", "yes, a few times", "yes of course", "yes definitely", "yes that's right", "y", "yess", "yesss",
    "yes indeed", "for sure", "certainly", "I sure did", "I have, yes", "it is yes", "the answer is yes",
    "yes I did last year", "I did, last year", "yes it is", "yes there is", "yes there are",
    "yes, i think so", "positive",
    # Roman Urdu
    "haan", "han", "haan ji", "han ji", "ji haan", "ji han", "jee haan", "ji", "jee", "jii", "g", "g haan",
    "haan bilkul", "bilkul", "ji bilkul", "bilkul ji", "haan bhai", "han yaar", "haan kiya tha", "haan ki thi",
    "haan hai", "ji hai", "haan hain", "ji hain", "haan mere paas hai", "haan liya tha", "haan diya tha",
    "haanji", "hanji", "ji sir", "jee bilkul", "sahi", "theek hai haan", "haan sahi", "haan aisa hi hai",
    "haan ji kiya", "ji kiya hai", "ji haan kiya tha", "haan 2 dafa", "haan aik dafa", "ha", "haa", "haaan",
    "zaroor", "ji zaroor", "haan na", "han kiya", "ji haan zaroor", "bilkul kiya tha", "haan yaar kiya tha",
]
NO_PLAIN = [
    "no", "nope", "nah", "no I didn't", "no I did not", "no I don't", "no I do not", "no I haven't",
    "no I have not", "no I'm not", "no I am not", "I didn't", "I did not", "I don't", "I do not", "I haven't",
    "I have not", "I'm not", "I am not", "never", "never did", "not at all", "none", "no never", "n", "noo",
    "nooo", "no sir", "negative", "not really", "no, none", "no there isn't", "no there is not", "no not yet",
    "not yet", "nothing like that", "no nothing", "no none of that", "I wasn't", "I was not", "no I wasn't",
    "the answer is no", "no it's not", "no, not this year", "not this year", "nil", "zero", "no, never have",
    "definitely not", "absolutely not", "of course not", "no way",
    # Roman Urdu
    "nahi", "nahin", "nai", "nahi ji", "ji nahi", "ji nahin", "jee nahi", "na", "naa", "nhi", "nahi bhai",
    "nahi yaar", "bilkul nahi", "bilkul nahin", "nahi kiya", "nahi ki", "nahi kiya tha", "nahi ki thi",
    "nahi hai", "ji nahi hai", "nahi hain", "koi nahi", "koi bhi nahi", "kuch nahi", "kuch bhi nahi",
    "mere paas nahi hai", "mere paas koi nahi", "kabhi nahi", "kabhi bhi nahi", "nahi liya", "nahi diya",
    "abhi tak nahi", "is saal nahi", "nahi sir", "naah", "nai ji", "nhi ji", "nahi kiya kabhi", "aisa kuch nahi",
    "aisa nahi hai", "nope nahi", "bilkul bhi nahi", "nahin ji", "nahi yar",
]

# Answers in the question's own words, per intake question: (yes phrases, no phrases)
TOPICAL = {
    "gates.resident": (
        ["I live in Pakistan", "I lived here all year", "I was in Pakistan the whole year",
         "I stayed in Pakistan all year", "I'm a resident", "I live in Lahore", "I live in Karachi",
         "main Pakistan mein rehta hoon", "main pura saal Pakistan mein tha", "pura saal yahin tha",
         "main yahan rehti hoon", "main resident hoon", "saal bhar Pakistan mein raha",
         "more than 183 days", "I was here more than 183 days", "I never left Pakistan"],
        ["I live abroad", "I was outside Pakistan most of the year", "I live in Dubai", "I'm not a resident",
         "I was in Saudi Arabia for work", "main bahar rehta hoon", "main Pakistan mein nahi rehta",
         "zyada tar saal bahar tha", "less than 183 days", "I was here only 3 months",
         "main Dubai mein kaam karta hoon", "main non resident hoon"]),
    "gates.pensioner": (
        ["I'm retired", "I am retired", "I get a pension", "I receive a pension", "I retired last year",
         "main retired hoon", "mujhe pension milti hai", "main pension leta hoon", "pension aati hai",
         "I'm a pensioner", "retired government employee"],
        ["I'm not retired", "I don't get a pension", "no pension", "I'm still working", "I still have a job",
         "main retired nahi hoon", "pension nahi milti", "abhi naukri karta hoon", "abhi job kar raha hoon",
         "no I work full time", "not retired yet"]),
    "gates.business_or_freelance": (
        ["I freelance on Upwork", "I do freelancing", "I have a small business", "I run a shop",
         "I have a side business", "I work on Fiverr", "main freelancing karta hoon",
         "meri dukaan hai", "mera chota sa karobar hai", "Upwork pe kaam karta hoon", "I'm a freelancer too",
         "I sell online", "mera business hai"],
        ["only salary", "just my salary", "I only have a job", "no business", "no freelancing",
         "sirf salary hai", "sirf naukri hai", "koi business nahi", "freelancing nahi karta",
         "no side income from business", "salary only", "I'm only salaried"]),
    "gates.foreign_over_limit": (
        ["I have income from abroad", "I have a bank account in the UK", "I own a flat in Dubai",
         "I earn in dollars from abroad", "meri bahar income hai", "bahar mera account hai",
         "I have foreign assets", "I have property abroad"],
        ["nothing abroad", "no foreign income", "no foreign assets", "all my money is in Pakistan",
         "bahar kuch nahi", "foreign income nahi hai", "sab kuch Pakistan mein hai",
         "no assets outside Pakistan", "I don't have anything outside Pakistan"]),
    "answers.filed_last_year": (
        ["I filed last year", "I filed my return", "I'm a filer", "I am on the ATL", "I filed in September",
         "I filed through IRIS", "maine pichle saal return file ki thi", "main filer hoon", "I'm on the active list",
         "pichle saal file kiya tha", "haan return jama karwai thi", "my tax consultant filed it",
         "I file every year", "har saal file karta hoon", "I filed it late but I filed"],
        ["I've never filed", "I never filed a return", "I'm a non filer", "I'm not a filer", "first time filing",
         "this is my first return", "maine kabhi return file nahi ki", "main non filer hoon",
         "pehli dafa file kar raha hoon", "pichle saal file nahi kiya", "I didn't file last year",
         "never filed before", "I forgot to file last year"]),
    "answers.filed_on_time": (
        ["I filed on time", "before the deadline", "I filed in August", "on time", "waqt pe file kiya tha",
         "deadline se pehle", "time pe kiya tha", "I filed before 30 September"],
        ["I filed late", "after the deadline", "late", "it was late", "deadline ke baad kiya",
         "late file kiya tha", "der se kiya tha", "I missed the deadline", "I filed it after the due date",
         "a few weeks late", "I was late", "I filed in December, after the deadline", "late hi kiya tha"]),
    "answers.changed_jobs": (
        ["I changed jobs in January", "I switched jobs", "I had two employers", "I worked at two companies",
         "I moved to a new company", "maine job change ki", "do companies mein kaam kiya",
         "naukri badli thi", "new job in March", "I joined a new company this year", "two jobs"],
        ["same job all year", "same employer", "one employer", "I stayed at the same company",
         "job change nahi ki", "aik hi company", "wohi naukri hai", "only one job", "same company the whole year",
         "I didn't switch jobs"]),
    "answers.bonus_or_arrears": (
        ["I got a bonus", "I received a bonus in June", "I got arrears", "they paid arrears",
         "mujhe bonus mila", "bonus mila tha", "arrears mile the", "performance bonus", "Eid bonus mila",
         "I got two bonuses"],
        ["no bonus", "I didn't get a bonus", "no bonus this year", "no arrears", "bonus nahi mila",
         "koi bonus nahi", "arrears nahi mile", "company ne bonus nahi diya", "no bonus or arrears"]),
    "answers.married_or_children": (
        ["I'm married", "I am married", "I have two kids", "I have a son", "I have children", "married with kids",
         "meri shadi hui hai", "main shadi shuda hoon", "mere do bachay hain", "meri biwi hai", "I have a wife",
         "I have a daughter", "shadi ho chuki hai"],
        ["I'm single", "I am not married", "no kids", "unmarried", "not married", "no children",
         "shadi nahi hui", "main single hoon", "bachay nahi hain", "abhi shadi nahi ki", "bachelor",
         "single, no kids"]),
    "answers.vehicles": (
        ["I have a car", "I own a car", "I bought a car", "I sold my car", "I have a motorcycle", "I own a bike",
         "I bought a Corolla", "I have a Suzuki Alto", "meri gari hai", "meri gaari hai", "mere paas car hai",
         "maine gari khareedi", "maine bike li", "mere paas motorcycle hai", "gari bechi thi", "I have a Honda 125",
         "I bought a new car in March", "we have a car in my name", "car hai meri", "I have a scooty"],
        ["I don't have a car", "no car", "I don't own a vehicle", "no vehicle", "I use public transport",
         "I don't have any vehicle", "meri koi gari nahi", "gari nahi hai", "mere paas koi gari nahi",
         "koi bike nahi", "no car or bike", "I didn't buy or sell any vehicle", "gaari nahi hai meri",
         "I take the bus", "no vehicle in my name"]),
    "answers.property": (
        ["I own a house", "I have a plot", "I bought a plot", "I sold a plot", "I have a flat",
         "I own an apartment", "I have a house in Lahore", "mera ghar hai", "mera plot hai", "maine plot khareeda",
         "maine plot becha", "mera makan hai", "zameen hai meri", "I bought a house", "I have a shop in my name",
         "I inherited a house"],
        ["I don't own any property", "no property", "I rent", "I live in a rented house", "I don't have a plot",
         "no house no plot", "mera koi ghar nahi", "koi plot nahi", "kiraye ke ghar mein rehta hoon",
         "property nahi hai", "zameen nahi hai", "I didn't buy or sell property", "no house in my name"]),
    "answers.other_income": (
        ["I earn rent", "I have rental income", "I get profit from the bank", "I have savings certificates",
         "I get dividends", "I tutor on weekends", "kiraya aata hai", "bank se profit milta hai",
         "mujhe dividend milta hai", "side income hai", "I earn some profit on my savings account",
         "I have income from a rented shop"],
        ["just salary", "only my salary", "nothing else", "no other income", "salary ke ilawa kuch nahi",
         "sirf tankhwah", "aur koi income nahi", "only salary, nothing else", "no rent no profit"]),
    "answers.zakat_donations_pension": (
        ["I paid Zakat", "I donated to a hospital", "I gave donations", "I contributed to a pension fund",
         "maine zakat di", "zakat kati thi", "maine donation di", "chanda diya tha", "I gave to Edhi",
         "zakat was deducted from my account", "I invest in a voluntary pension scheme", "sadqa diya"],
        ["no zakat", "I didn't donate", "no donations", "no pension contribution", "zakat nahi di",
         "donation nahi di", "kuch donate nahi kiya", "nothing like that this year", "no zakat no donations"]),
    "answers.loans": (
        ["I took a loan", "I have a car loan", "I have a home loan", "I borrowed money from my brother",
         "I lent money to a friend", "I repaid a loan", "maine qarz liya", "maine udhaar diya",
         "bank se loan liya", "loan chal raha hai", "I have a personal loan", "qarz wapas kiya"],
        ["no loans", "I didn't take any loan", "no loan", "I don't owe anyone", "koi qarz nahi",
         "loan nahi liya", "udhaar nahi liya", "I have no debts", "koi loan nahi hai"]),
    "answers.gifts": (
        ["I got a gift from my father", "my father gave me money", "I inherited land", "I received an inheritance",
         "I gave my sister a gift", "abbu ne paise diye", "wirasat mein zameen mili", "tohfa mila tha",
         "I got gold as a wedding gift", "I gifted my mother money", "mujhe gift mila"],
        ["no gifts", "no inheritance", "I didn't get any gift", "nothing like that", "koi gift nahi mila",
         "wirasat nahi mili", "tohfa nahi mila", "no gifts given or received"]),
    "answers.other_assets": (
        ["I have some gold", "I have cash at home", "I own shares", "I have prize bonds", "I invest in mutual funds",
         "a few prize bonds", "some gold and some cash", "a little gold", "some shares on PSX", "a bit of cash",
         "mere paas sona hai", "ghar mein cash hai", "shares hain mere", "prize bond hain", "my wife has gold",
         "I have stocks on PSX", "kuch cash ghar pe hai"],
        ["no gold", "no cash at home", "no shares", "nothing like that", "sona nahi hai", "koi shares nahi",
         "prize bond nahi hain", "no investments", "I keep everything in the bank"]),
}

# ------------------------------------------------------------------------------------------------------------
# the other kinds
# ------------------------------------------------------------------------------------------------------------
CLARIFY = [
    "what do you mean", "what does that mean", "what does this mean", "I don't understand", "I don't get it",
    "I don't understand the question", "can you explain", "can you explain this question", "explain please",
    "explain", "what?", "huh", "huh?", "sorry?", "pardon", "come again", "what do you mean by that",
    "which one", "meaning?", "what is this question", "why are you asking this", "why do you need this",
    "why is this needed", "can you rephrase", "say that again", "I'm confused", "confused", "help",
    "help me", "what should I answer", "what should I say", "how do I answer this", "not clear",
    "the question is not clear", "explain in simple words", "in simple words please", "can you elaborate",
    "kya matlab", "matlab?", "iska matlab kya hai", "samajh nahi aaya", "samajh nahi ayi", "mujhe samajh nahi aaya",
    "sawal samajh nahi aaya", "ye kya poch rahe ho", "kya poocha hai", "dobara batao", "phir se batao",
    "asaan alfaz mein batao", "thoda explain karo", "explain karo", "iska kya matlab", "kya kehna chahte ho",
    "ye kyun pooch rahe ho", "is sawal ka kya matlab hai", "kis cheez ka pooch rahe ho", "kya?", "ji?",
    "samjha nahi", "samjhi nahi", "mujhe nahi pata iska matlab", "urdu mein batao", "urdu mein samjhao",
    "can you say it in urdu", "what counts here", "does this include everything", "what exactly do you need",
    "kis ke baare mein", "ye kis ke liye hai", "why", "kyun",
]
GREETING = [
    "hi", "hello", "hey", "hey there", "hi there", "hello there", "good morning", "good evening",
    "good afternoon", "salam", "salaam", "assalam o alaikum", "assalamualaikum", "asalam o alaikum", "aoa",
    "a.o.a", "slam", "salam bhai", "hello sahara", "hi sahara", "hey sahara", "how are you", "how are you doing",
    "kaise ho", "kaisay ho", "kya haal hai", "kya hal hai", "aap kaise hain", "kaisi ho", "hi how are you",
    "bye", "goodbye", "see you", "allah hafiz", "khuda hafiz", "ok bye", "good night", "take care",
    "walaikum assalam", "wa alaikum salam", "yo", "hiya", "greetings", "salam alaikum", "hello ji", "hi ji",
    "hello how are you", "salam kaise ho", "baad mein baat karte hain", "chalo bye",
]
THANKS = [
    "thanks", "thank you", "thank you so much", "thanks a lot", "many thanks", "thx", "ty", "thanks!",
    "thank u", "tysm", "much appreciated", "appreciate it", "great thanks", "ok thanks", "okay thank you",
    "thanks for the help", "thanks for your help", "that helps thanks", "shukriya", "shukria", "bohat shukriya",
    "bahut shukriya", "shukriya ji", "jazakallah", "jazak allah", "jazakallah khair", "meherbani",
    "aap ka shukriya", "bohat meherbani", "thanks bhai", "thank you sahara", "perfect thanks", "nice thanks",
    "thanks that was helpful", "shukriya bhai", "thank you very much", "cheers",
]
UNCLEAR = [
    "maybe", "not sure", "I'm not sure", "I don't know", "idk", "dunno", "no idea", "I have no idea",
    "possibly", "perhaps", "kind of", "sort of", "hmm", "hmmm", "umm", "uh", "ok", "okay", "k", "kk", "oh",
    "ohh", "ah", "lol", "haha", "hehe", "...", "?!", "asdf", "asdfgh", "qwerty", "test", "testing", "abc",
    "123", "5000", "1", "0", "nothing", "whatever", "fine", "cool", "nice", "great", "alright", "hmm ok",
    "let me think", "wait", "one sec", "hold on", "let me check", "I'll check", "I need to check",
    "pata nahi", "mujhe nahi pata", "shayad", "pata nahi yaar", "malum nahi", "mujhe yaad nahi", "yaad nahi",
    "sochna parega", "dekhta hoon", "check karke batata hoon", "ruko", "aik minute", "acha", "achha", "theek",
    "hmm acha", "wese hi", "kuch kuch", "thora sa", "ho sakta hai", "can't remember", "I forgot",
    "I can't remember", "not sure about this", "depends", "it depends", "half", "partly", "both",
    "ask me later", "skip", "next", "pass", "baad mein", "chhoro", "rehne do", "same", "as before",
    "aaaa", "jjjj", "...?", ":)", "ok ok", "good", "bad", "sahi hai", "hmm theek",
]
OFFTOPIC = [
    "tell me a joke", "what's the weather today", "who won the match yesterday", "what is the dollar rate",
    "write me a poem", "who are you", "are you a robot", "are you human", "what is your name",
    "what can you do", "who made you", "how old are you", "what time is it", "play a song",
    "recommend a movie", "how to make biryani", "best phone under 50000", "what is bitcoin price",
    "help me with my homework", "translate this to english", "what is the capital of france",
    "I'm bored", "talk to me", "do you love me", "you are stupid", "you are useless", "who is the prime minister",
    "cricket score", "pakistan vs india score", "petrol price today", "gold rate today", "how to lose weight",
    "suggest a restaurant in lahore", "how to apply for a passport", "how to get a driving license",
    "mujhe joke sunao", "aaj mausam kaisa hai", "tum kaun ho", "tumhara naam kya hai", "gana sunao",
    "match ka score kya hai", "dollar ka rate kya hai", "biryani kaise banti hai", "mera mobile kharab hai",
    "koi movie batao", "tum insaan ho", "tum bewakoof ho", "ghar ka khana kya banaun", "write code for me",
    "how do I open a bank account", "how to reset my email password", "what is the meaning of life",
    "can you book a ticket", "order pizza", "who is elon musk", "kya tum mujhse shadi karogi",
    "petrol kitne ka hai", "load shedding kab khatam hogi", "how to learn python",
    "how do I cook daal", "how to fix my laptop", "how do I get a UK visa", "how to learn english",
    "how do I lose belly fat", "how to change my sim", "how do I book a flight to karachi", "how to bake a cake",
    "what's a good name for my cat", "which car should I buy", "which university is best", "best biryani in karachi",
    "laptop kaise theek karun", "visa kaise milta hai", "achi movie konsi hai",
    "kal match hai?", "what day is it today", "tell me about the moon", "what is AI", "how tall is K2",
]

# ------------------------------------------------------------------------------------------------------------
# law questions written here (the rest come from the search model's training questions)
# ------------------------------------------------------------------------------------------------------------
LAW_EXTRA = [
    "what counts as a vehicle", "does a motorbike count as a vehicle", "is a leased car mine",
    "does my wife's gold count", "do prize bonds count as assets", "is gold taxed", "what is a filer",
    "what is the active taxpayers list", "what is ATL", "what is NTN", "how do I get an NTN",
    "what is IRIS", "what is a wealth statement", "who has to file a wealth statement",
    "what happens if I file late", "what is the penalty for late filing", "when is the deadline to file",
    "is my bonus taxed", "how is bonus taxed", "are arrears taxed at old rates", "is medical allowance taxable",
    "is conveyance allowance taxable", "how much tax on 100000 salary", "how much tax on my salary",
    "what is the tax rate for salaried people", "is zakat deductible", "can I claim a donation",
    "how much tax credit for donations", "is pension fund contribution tax free", "what is advance tax",
    "how much advance tax on a car", "what is token tax", "tax on selling a plot", "capital gains on property",
    "is inheritance taxed", "are gifts taxable in pakistan", "do I pay tax on a gift from my father",
    "is profit on savings account taxed", "withholding tax on bank profit", "what is section 149",
    "what is 236K", "explain section 7E", "tax on rent income", "is rental income taxable",
    "what is deemed income", "tax on dividends", "how to claim a refund", "can I get a refund",
    "what is minimum tax", "tax on mobile phone bills", "advance tax on electricity bill",
    "what is super tax", "do non filers pay more tax", "difference between filer and non filer",
    "how do I become a filer", "do I need to file if my salary is below the limit", "what is the taxable limit",
    "tell me about tax on bonus", "explain the tax on property purchase", "i want to know about zakat deduction",
    "tell me how rent is taxed", "explain token tax on cars", "I need to know the late filing penalty",
    "please explain wealth statement", "information about tax credits", "details of advance tax on property",
    # Roman Urdu
    "gari kis ko kehte hain", "kya bike bhi gari mein aati hai", "biwi ka sona bhi count hoga",
    "prize bond asset mein aate hain", "filer kya hota hai", "filer kaise bante hain", "NTN kaise milta hai",
    "late file karne pe kitna jurmana hai", "return ki last date kya hai", "bonus pe tax lagta hai",
    "bonus pe kitna tax hai", "arrears pe tax kaise lagta hai", "medical allowance pe tax hai",
    "salary pe kitna tax hai", "meri salary 2 lakh hai kitna tax lagega", "zakat se tax kam hota hai",
    "donation pe tax credit milta hai", "gari khareedne pe kitna advance tax hai", "token tax kya hai",
    "plot bechne pe tax", "plot khareedne pe kitna tax lagta hai", "wirasat pe tax hai", "gift pe tax lagta hai",
    "abbu ne paise diye to tax lagega", "bank profit pe kitna tax katta hai", "kiraye ki income pe tax",
    "refund kaise milta hai", "non filer ko zyada tax dena parta hai", "filer aur non filer mein kya farq hai",
    "wealth statement kya hoti hai", "bijli ke bill pe advance tax", "mobile bill pe tax kyun katta hai",
    "mujhe zakat ke baare mein batao", "tax credit ke baare mein batao", "property tax samjhao",
    "section 149 kya hai", "236K kya hai", "kitni salary pe tax lagta hai", "taxable income kya hoti hai",
    "income tax return file karna zaroori hai", "agar return file na karoon to kya hoga",
    "freelancer ko kitna tax dena parta hai", "pension pe tax lagta hai", "foreign income pe tax hai",
]

# Questions ABOUT a topic of the intake questions are law questions, not answers ("does a motorbike count?").
TOPIC_NOUNS = ["car", "motorbike", "rickshaw", "leased car", "company car", "plot", "house", "flat", "file",
               "inherited house", "gold", "jewellery", "prize bonds", "shares", "mutual funds", "cash", "loan",
               "car loan", "gift", "inheritance", "bonus", "arrears", "pension", "zakat", "donation", "rent",
               "bank profit", "dividends", "freelance income", "foreign account", "salary", "allowance"]
TOPIC_LAW_TEMPLATES = [
    "does a {n} count", "does my {n} count", "is a {n} included", "is my {n} included", "do I need to declare my {n}",
    "do I have to show my {n}", "do I show the {n} in the wealth statement", "is {n} taxable", "is my {n} taxed",
    "how is {n} taxed", "what about my {n}", "what if I sold my {n}", "do I pay tax on my {n}",
    "how much tax on {n}", "where do I put my {n}", "should I mention my {n}", "does {n} come under this",
    "I have a {n}, do I need to pay tax on it", "I have a {n}, is it taxable", "I sold my {n}, is there any tax",
    "kya {n} bhi count hota hai", "{n} count hota hai", "kya {n} shamil hai", "{n} pe tax lagta hai",
    "{n} pe kitna tax hai", "{n} ka kya karna hai", "{n} ko kahan dikhana hai", "kya {n} declare karna parega",
    "meri {n} hai, tax lagega", "maine {n} becha, tax lagega",
]
LAW_SITUATIONS = [
    "am I a resident if I worked in Dubai for 4 months", "am I a filer if I filed late",
    "am I retired if I took early retirement", "is it a business if I sell clothes online",
    "how do I check if I'm on the ATL", "how do I check my filer status", "how can I see my last return",
    "what if I filed my return late", "what if I didn't file last year", "what happens if I don't declare my gold",
    "if I sold my car do I need to show it", "if my wife has gold do I declare it",
    "agar maine gari bechi to kya dikhana hai", "agar return late file ki to kya hoga",
    "main dubai mein 5 mahine tha to resident hoon", "kya main filer hoon agar late file kiya",
]

# ------------------------------------------------------------------------------------------------------------
# variation
# ------------------------------------------------------------------------------------------------------------
YES_PREFIX = ["", "", "", "", "yes ", "haan ", "ji ", "yeah ", "han ji ", "yes, ", "haan, "]
NO_PREFIX = ["", "", "", "", "no ", "nahi ", "ji nahi ", "no, ", "nope ", "nahi, "]
SUFFIX = ["", "", "", "", "", " bhai", " sir", " ji", " yaar", " please", " thanks"]
LAW_PREFIX = ["", "", "", "", "", "sir ", "ok ", "acha ", "wait ", "one question ", "aik sawal ", "btw ",
              "also ", "quick question ", "bhai "]


def typo(t: str, rng: random.Random) -> str:
    """A small typing slip: a dropped, doubled or swapped letter (never in words of 3 letters or fewer)."""
    words = t.split(" ")
    idx = [i for i, w in enumerate(words) if len(w) > 3 and w.isalpha()]
    if not idx:
        return t
    i = rng.choice(idx)
    w = words[i]
    j = rng.randrange(1, len(w) - 1)
    op = rng.choice(["drop", "double", "swap"])
    if op == "drop":
        w = w[:j] + w[j + 1:]
    elif op == "double":
        w = w[:j] + w[j] + w[j:]
    else:
        w = w[:j] + w[j + 1] + w[j] + w[j + 2:]
    words[i] = w
    return " ".join(words)


def surface(t: str, rng: random.Random, question_mark: bool = False) -> str:
    """Casing, punctuation and typos the way people type in a chat."""
    if "'" in t and rng.random() < 0.35:            # "didn't" -> "didnt", "I'm" -> "Im"
        t = t.replace("'", "")
    if rng.random() < 0.12:
        t = typo(t, rng)
    r = rng.random()
    if r < 0.45:
        t = t.lower()
    elif r < 0.85:
        t = t[:1].upper() + t[1:]
    elif r < 0.92:
        t = t.upper()
    end = rng.random()
    if question_mark:
        t = t.rstrip("?") + ("?" if end < 0.6 else "??" if end < 0.65 else "")
    elif not t.endswith("?"):
        t += "." if end < 0.15 else "!" if end < 0.22 else "!!" if end < 0.25 else ""
    return t


def family(text: str) -> str:
    """Phrase family for the split: the phrase without fillers, so its variants stay on one side."""
    t = re.sub(r"[^a-z0-9 ]", "", text.lower())
    for f in ("yes", "haan", "han ji", "ji nahi", "nahi", "no", "nope", "yeah", "ji", "sir", "bhai", "yaar",
              "please", "thanks", "ok", "acha", "wait", "btw", "also", "one question", "aik sawal",
              "quick question"):
        t = re.sub(rf"\b{f}\b", " ", t)
    return re.sub(r"\s+", " ", t).strip() or text.lower()


def law_from_retriever(rng: random.Random, n: int) -> list[str]:
    p = RETRIEVER_DATA / "train.jsonl"          # the v1 file (in git): the same data on every machine
    if not p.exists():
        raise SystemExit("training/retriever/data/train.jsonl not found (the law questions come from there)")
    rows = [json.loads(l) for l in p.open(encoding="utf-8")]
    by_style = collections.defaultdict(list)
    for r in rows:
        if len(r["question"]) <= 200:
            by_style[r.get("style", "plain")].append(r["question"])
    out = []
    share = {"plain": 0.4, "scenario": 0.25, "roman_urdu": 0.35}
    for style, qs in by_style.items():
        rng.shuffle(qs)
        out += qs[:int(n * share.get(style, 0.1))]
    return out


def build(rng: random.Random) -> list[dict]:
    rows: list[tuple[str, str]] = []

    def add(label: str, text: str, copies: int, **kw) -> None:
        for _ in range(copies):
            rows.append((label, surface(text, rng, **kw)))

    for base in YES_PLAIN:
        add("yes", base, 3)
        add("yes", base + rng.choice(SUFFIX), 1)
    for base in NO_PLAIN:
        add("no", base, 3)
        add("no", base + rng.choice(SUFFIX), 1)
    for yes, no in TOPICAL.values():
        for base in yes:
            add("yes", base, 2)
            add("yes", rng.choice(YES_PREFIX) + base, 2)
        for base in no:
            add("no", base, 2)
            add("no", rng.choice(NO_PREFIX) + base, 2)
    for base in CLARIFY:
        add("clarify", base, 4)
    for base in GREETING:
        add("greeting", base, 4)
    for base in THANKS:
        add("thanks", base, 4)
    for base in UNCLEAR:
        add("unclear", base, 4)
    for base in OFFTOPIC:
        add("offtopic", base, 3)
        add("offtopic", base, 1, question_mark=True)
    for base in LAW_EXTRA:
        add("law", base, 2, question_mark=rng.random() < 0.5)
        add("law", rng.choice(LAW_PREFIX) + base, 1, question_mark=rng.random() < 0.5)
    for _ in range(420):
        n = rng.choice(TOPIC_NOUNS)
        add("law", rng.choice(TOPIC_LAW_TEMPLATES).format(n=n), 1, question_mark=rng.random() < 0.5)
    for base in LAW_SITUATIONS:
        add("law", base, 2, question_mark=rng.random() < 0.6)
    for q in law_from_retriever(rng, 2600):
        # the generated questions all end with "?" and start with a capital: vary that like real typing
        add("law", rng.choice(LAW_PREFIX) + q.rstrip("?") if rng.random() < 0.3 else q.rstrip("?"), 1,
            question_mark=rng.random() < 0.55)

    seen, out = set(), []
    for label, text in rows:
        k = (label, text.lower().strip())
        if text.strip() and k not in seen:
            seen.add(k)
            out.append({"text": text, "label": label})
    # a text that ended up under two labels (e.g. "na" typo'd) is dropped from both
    labels_of = collections.defaultdict(set)
    for r in out:
        labels_of[r["text"].lower().strip(" .!?")].add(r["label"])
    return [r for r in out if len(labels_of[r["text"].lower().strip(" .!?")]) == 1]


def main() -> None:
    rng = random.Random(SEED)
    rows = build(rng)
    train, val = [], []
    for r in rows:
        h = int(hashlib.md5(family(r["text"]).encode()).hexdigest(), 16) % 100
        (val if h < 12 else train).append(r)
    DATA.mkdir(exist_ok=True)
    for name, part in (("train", train), ("val", val)):
        with open(DATA / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    for name, part in (("train", train), ("val", val)):
        c = collections.Counter(r["label"] for r in part)
        print(f"{name}: {len(part)}  " + ", ".join(f"{k} {c[k]}" for k in LABELS))


if __name__ == "__main__":
    main()
