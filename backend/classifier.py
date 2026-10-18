"""
SAHARA's trained message classifier: the father agent's router (no LLM).

    ClassifierRouter.route(text, ctx) -> Turn       (the same contract as brains.RuleBrain)

1. The classifier (trained in training/router/, saved as backend/models/sahara-router.json) reads the message and
   gives a probability for each of 8 kinds:
       yes, no                answers to the question on screen
       law                    a tax-law question                     -> DRAG search + answer model
       clarify                "what do you mean?"                    -> the law about the question on screen
       greeting, thanks       small talk                             -> a short reply
       offtopic               not about taxes                        -> a short reply
       unclear                "pata nahi", "maybe", "hmm"            -> ask again
   Model: TF-IDF over word unigrams + bigrams and character 2-5-grams (robust to Roman Urdu spellings and typos),
   then multinomial logistic regression. Inference here is plain Python (no scikit-learn needed to run the app);
   training/router/train_router.py checks it gives exactly scikit-learn's probabilities.

2. Answers are recorded only when the classifier is sure: below YES_NO_MIN the keyword rules must agree, otherwise
   the user is asked again. A wrong yes / no is the costliest mistake (a wrong gate answer ends the session).

3. One message can answer several open questions ("I have a car but no plot"): the message is split into clauses,
   each clause that names the topic of an open question is classified on its own, and only clear answers are kept.
   If the clause about the question on screen contradicts the whole message, the user is asked again.

4. Anything the classifier is unsure about (below OTHER_MIN) goes to the keyword rules (RuleBrain).
"""
from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from pathlib import Path
from typing import Optional

from brains import Context, RuleBrain, Turn

log = logging.getLogger("sahara.router")

MODEL_PATH = Path(__file__).resolve().parent / "models" / "sahara-router.json"
YES_NO_MIN = 0.70       # record an answer only above this probability (or when the rules agree)
OTHER_MIN = 0.45        # below this, the keyword rules decide
CLAUSE_MIN = 0.60       # an extra answer from one clause of the message needs this much (yes vs no)
SURE = 0.90             # below this, a yes / no worded as a question goes to the law, and a negated yes is re-asked


# ------------------------------------------------------------------------------------------------------------
# Features (shared with training: train_router.py imports this function, so training and the app can't differ)
# ------------------------------------------------------------------------------------------------------------
def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = t.replace("’", "'").replace("‘", "'").replace("`", "'")
    t = re.sub(r"(.)\1{2,}", r"\1\1", t)          # "yesss" -> "yess", "haaaan" -> "haan"
    return re.sub(r"\s+", " ", t).strip()


def features(text: str) -> list[str]:
    t = normalize(text)
    words = re.findall(r"[a-z0-9']+", t)
    out = [f"w:{w}" for w in words]
    out += [f"b:{a}_{b}" for a, b in zip(words, words[1:])]
    if words:
        out.append(f"first:{words[0]}")
        out.append(f"last:{words[-1]}")
    for w in words:
        p = f" {w} "
        for n in range(2, 6):
            out += [f"c:{p[i:i + n]}" for i in range(len(p) - n + 1)]
    n = len(words)
    out.append("len:0" if n == 0 else "len:1" if n == 1 else "len:2-3" if n <= 3 else "len:4-7" if n <= 7 else "len:8+")
    if "?" in t:
        out.append("p:?")
    if "!" in t:
        out.append("p:!")
    if re.search(r"\d", t):
        out.append("p:digit")
    return out


class TextClassifier:
    """TF-IDF (sublinear tf, smooth idf, L2 norm) + multinomial logistic regression, from the exported JSON."""

    def __init__(self, path: Path = MODEL_PATH):
        m = json.loads(Path(path).read_text(encoding="utf-8"))
        self.labels: list[str] = m["labels"]
        self.intercept: list[float] = m["intercept"]
        self.vocab: dict[str, list[float]] = m["features"]       # feature -> [idf, weight per label ...]
        self.meta: dict = m.get("meta", {})

    def proba(self, text: str) -> dict[str, float]:
        counts: dict[str, int] = {}
        for f in features(text):
            if f in self.vocab:
                counts[f] = counts.get(f, 0) + 1
        vals = {f: (1.0 + math.log(c)) * self.vocab[f][0] for f, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in vals.values())) or 1.0
        scores = list(self.intercept)
        for f, v in vals.items():
            w = self.vocab[f]
            for k in range(len(scores)):
                scores[k] += (v / norm) * w[k + 1]
        top = max(scores)
        exp = [math.exp(s - top) for s in scores]
        total = sum(exp)
        return {lab: e / total for lab, e in zip(self.labels, exp)}


# ------------------------------------------------------------------------------------------------------------
# Several answers in one message
# ------------------------------------------------------------------------------------------------------------
# What each intake question is about. Deliberately narrow: a word here must mean the message talks about THAT
# question ("job" alone doesn't say the user changed jobs).
TOPICS: dict[str, re.Pattern] = {k: re.compile(v, re.I) for k, v in {
    "gates.resident": r"\b(live in pakistan|lived in pakistan|live here|lived here|resident|183|pakistan mein reh\w*|"
                      r"yahan reh\w*|yahin)\b",
    "gates.pensioner": r"\b(retired?|retirement|pensioner|(?<!voluntary )pension(?! fund| scheme| plan))\b",
    "gates.business_or_freelance": r"\b(freelanc\w*|business|karobar|dukaan|upwork|fiverr)\b",
    "gates.foreign_over_limit": r"\b(abroad|foreign|overseas|outside pakistan|bahar)\b",
    "answers.filed_last_year": r"\b(filed|filer|file kiya|file ki|returns?)\b",
    "answers.filed_on_time": r"\b(on time|late|deadline|der se|waqt pe|time pe)\b",
    "answers.changed_jobs": r"\b(change[ds]? (my )?jobs?|switched( jobs?| companies)?|new job|two jobs|two employers|"
                            r"job change|naukri badli|companies)\b",
    "answers.bonus_or_arrears": r"\b(bonus\w*|arrears)\b",
    "answers.married_or_children": r"\b(married|unmarried|single|wife|husband|kids?|children|son|daughter|shadi|"
                                   r"biwi|bachay|bachon|bachche)\b",
    "answers.vehicles": r"\b(cars?|gari|gaari|gadi|bikes?|motorcycles?|motorbikes?|vehicles?|scooty|corolla|"
                        r"civic|alto|cultus|mehran)\b",
    "answers.property": r"\b(property|properties|plots?|house|ghar|makan|flats?|apartments?|zameen|land)\b",
    "answers.other_income": r"\b(rental|rent income|kiraya|dividends?|profit|side income|other income)\b",
    "answers.zakat_donations_pension": r"\b(zakat|donat\w*|charity|sadqa|chanda|pension fund|voluntary pension)\b",
    "answers.loans": r"\b(loans?|qarz|udhaar|udhar|borrow\w*|lent|debts?)\b",
    "answers.gifts": r"\b(gifts?|gifted|gave|given|inherit\w*|wirasat|tohfa)\b",
    "answers.other_assets": r"\b(gold|sona|cash|shares|stocks?|mutual funds?|prize bonds?)\b",
}.items()}
CLAUSE_SPLIT = re.compile(r"\s*(?:[,;.]|\bbut\b|\bhowever\b|\blekin\b|\bmagar\b|\bpar\b|\band\b|\baur\b|"
                          r"\bplus\b)\s*", re.I)
# "I don't know", "pata nahi": never an answer, whatever the model says ("nahi" in "pata nahi" is not a no)
UNSURE = re.compile(r"\b(not sure|unsure|don'?t know|do not know|no idea|idk|dunno|don'?t remember|can'?t remember|"
                    r"cannot remember|not remember|forgot|maybe|perhaps|probably|shayad|pata nahi|nahi pata|"
                    r"malum nahi|maloom nahi|yaad nahi|ho sakta)\b", re.I)
# A "no" must contain a word that says no ("nahi", "never") or limits ("only", "sirf", "single", "late") ...
NO_WORDS = re.compile(r"\b(na|naa|nah|nope\w*|n|nobody|no one|single|unmarried|bachelor|only|just|sirf|same|"
                      r"rent|rented|kiraye|late|after the (deadline|due date)|missed|first time|pehli (baar|dafa)|"
                      r"non[- ]?filer|non[- ]?resident|zero|nil|ilawa|aik hi|ek hi|wohi|still working|abroad|"
                      r"bahar|outside)\b", re.I)
# ... and a question is worded as one
QUESTION_FORM = re.compile(r"\?|^\s*(what|how|why|when|which|who|where|can|could|should|would|is|are|am|does|do|did|"
                           r"will|was|were|has|have|kya|kaise|kab|kyun|kitna|kitni|kitne|kis|kaun|konsa|agar|if)\b"
                           r"(\s+\S+){3,}|\b(agar|if)\b.*\b(kya|to|then|do|does|is|am)\b", re.I)
NEGATION = re.compile(r"\b(no|not|never|none|nothing|nahi|nahin|nai|nhi|didnt|dont|doesnt|havent|hasnt|wasnt|"
                      r"isnt|arent|cant|wont)\b|n't\b", re.I)


def topics_in(text: str, open_ids) -> list[str]:
    return [q for q in open_ids if q in TOPICS and TOPICS[q].search(text)]


# ------------------------------------------------------------------------------------------------------------
# Replies and the law search for "what do you mean?"
# ------------------------------------------------------------------------------------------------------------
CLARIFY_QUERY = {
    "gates.resident": "Who is a resident individual for tax: being in Pakistan for 183 days or more in the tax year?",
    "gates.pensioner": "How is the pension of a retired person taxed?",
    "gates.business_or_freelance": "How is income from a business or from freelancing taxed for an individual?",
    "gates.foreign_over_limit": "How are the foreign income and foreign assets of a resident individual taxed and declared?",
    "answers.filed_last_year": "Who has to file an income tax return, and what is the active taxpayers list?",
    "answers.filed_on_time": "What is the due date for filing the income tax return, and the penalty for filing late?",
    "answers.changed_jobs": "How is salary taxed when an employee works for more than one employer in a tax year?",
    "answers.bonus_or_arrears": "How are bonus and arrears of salary taxed?",
    "answers.married_or_children": "Do the assets of a spouse and minor children go in the wealth statement?",
    "answers.vehicles": "What tax applies when buying, selling or owning a motor vehicle, and is it declared in the "
                        "wealth statement?",
    "answers.property": "What tax applies when buying or selling immovable property, and is it declared in the "
                        "wealth statement?",
    "answers.other_income": "How is income other than salary taxed: profit on bank deposits, rent and dividends?",
    "answers.zakat_donations_pension": "How do Zakat, charitable donations and voluntary pension contributions "
                                       "reduce income tax?",
    "answers.loans": "How are loans taken or given declared in the wealth statement?",
    "answers.gifts": "Are gifts and inheritance taxable, and how are they declared in the wealth statement?",
    "answers.other_assets": "Which assets go in the wealth statement: cash, gold, shares, mutual funds, prize bonds?",
}
HELP_REPLY = ("I ask a few yes / no questions about your year, then help you fill in your return. You can ask me "
              "about the tax law at any time, for example \"is my bonus taxed?\"")
OFFTOPIC_REPLY = ("I can only help with your income tax return and Pakistani tax law. Ask me anything about those, "
                  "for example \"what is a filer?\"")
URDU_HINT = re.compile(r"\b(salam|salaam|assalam|aoa|a\.o\.a|kaise|kaisay|kya haal|kya hal|allah hafiz|"
                       r"khuda hafiz|walaikum)\b", re.I)


def greeting_reply(text: str) -> str:
    t = normalize(text)
    if re.search(r"\b(bye|goodbye|allah hafiz|khuda hafiz|good night|take care|see you)\b", t):
        return "Allah Hafiz! Your answers stay in this browser; come back any time to carry on."
    if re.search(r"\b(how are you|kaise|kaisay|kaisi|kya haal|kya hal)\b", t):
        return "I'm well, thank you! Let's get your return done."
    if re.search(r"\b(salam|salaam|assalam|aoa|a\.o\.a|asalam|slam|walaikum|wa alaikum)\b", t):
        return "Wa alaikum assalam!"
    return "Hello!"


# ------------------------------------------------------------------------------------------------------------
class ClassifierRouter:
    name = "sahara-router"

    def __init__(self, path: Path = MODEL_PATH, fallback: Optional[RuleBrain] = None):
        self.model = TextClassifier(path)
        self.rules = fallback or RuleBrain()
        self.last: dict = {}                     # the last decision, for logs and tests

    def route(self, text: str, ctx: Context) -> Turn:
        t = (text or "").strip()
        if not re.search(r"[a-z0-9]", t, re.I):          # empty, emoji, punctuation only
            if "?" in t and ctx.pending:
                return self._clarify(ctx)
            return Turn("unclear")
        p = self.model.proba(t)
        label = max(p, key=lambda k: p[k])
        self.last = {"label": label, "p": round(p[label], 3)}

        if label in ("yes", "no"):
            return self._answer(t, label, p[label], ctx)
        if p[label] < OTHER_MIN:
            self.last["by"] = "rules"
            rules = self.rules.route(t, ctx)
            # an answer is never recorded on the rules' word alone: the classifier didn't think it was one
            return Turn("unclear") if rules.kind == "answer" else rules
        if label == "law":
            return Turn("law", law_question=t[:500])
        if label == "clarify":
            return self._clarify(ctx)
        if label == "greeting":
            return Turn("chat", reply=greeting_reply(t))
        if label == "thanks":
            return Turn("chat", reply="You're welcome.")
        if label == "offtopic":
            return Turn("chat", reply=OFFTOPIC_REPLY)
        return Turn("unclear")

    # ---------------------------------------------------------------------------------------------------------
    def _clarify(self, ctx: Context) -> Turn:
        if ctx.pending:
            q = CLARIFY_QUERY.get(ctx.pending["id"]) or f"What does this mean: {ctx.pending['text']}"
            return Turn("law", law_question=q)
        return Turn("chat", reply=HELP_REPLY)

    def _clause_value(self, clause: str) -> Optional[bool]:
        p = self.model.proba(clause)
        yes, no = p["yes"], p["no"]
        if yes + no >= 0.5 and max(yes, no) / (yes + no) >= CLAUSE_MIN:
            return yes > no
        if NEGATION.search(clause):
            return False
        return None

    def _answer(self, text: str, label: str, prob: float, ctx: Context) -> Turn:
        if not ctx.pending:                              # no question on screen (the board is open)
            return Turn("unclear")
        pending = ctx.pending["id"]
        value = label == "yes"
        clauses = [c for c in CLAUSE_SPLIT.split(text) if c and c.strip()]

        # worded as a question ("does a motorcycle count?", "am I retired if ..."): a law question, not an answer
        if prob < SURE and QUESTION_FORM.search(text):
            self.last["by"] = "question form"
            return Turn("law", law_question=text[:500])
        # a "yes" with a negation in it ("i havent", "never filed"): too risky to record
        if value and len(clauses) == 1 and NEGATION.search(text):
            self.last["by"] = "negated yes"
            return Turn("unclear")
        # a "no" without a single word that says no ("naukri badli thi"): too risky to record
        if not value and not (NEGATION.search(text) or NO_WORDS.search(text)):
            self.last["by"] = "unmarked no"
            return Turn("unclear")
        if UNSURE.search(text):
            self.last["by"] = "unsure words"
            return Turn("unclear")

        # what each clause says about the open questions it names
        found: dict[str, bool] = {}
        direct: Optional[bool] = None                    # a bare "yes" / "nahi" clause with no topic
        for i, clause in enumerate(clauses):
            hits = topics_in(clause, ctx.open_questions)
            v = self._clause_value(clause)
            if not hits:
                if i == 0 and v is not None:
                    direct = v
                continue
            if v is not None:
                for q in hits:
                    found.setdefault(q, v)
        several = len(clauses) > 1
        pending_named = pending in TOPICS and TOPICS[pending].search(text)
        if not several and found and pending not in found and not pending_named:
            # one sentence about ANOTHER question ("I have a car" while asked about filing): not an answer to this one
            self.last["by"] = "about another question"
            return Turn("unclear")

        if pending in found:
            own = found[pending]
            lists_others = any(q != pending for q in found)
            if several and lists_others and own is not value and (direct is None or direct is own):
                # "gari hai lekin plot nahi": the clause about the question on screen answers it
                value = own
                self.last["by"] = "own clause"
            elif own is not value or (direct is not None and direct is not own):
                self.last["by"] = "contradiction"    # the message says both yes and no about it: ask again
                return Turn("unclear")
        elif several and any(q != pending for q in found):
            # "no bonus but ...": the whole message's yes / no came from a clause about ANOTHER question, so it
            # says nothing about the one on screen. Keep the other answers; the question on screen is asked again.
            extra = {q: v for q, v in found.items() if q != pending}
            if direct is None:
                self.last["by"] = "only other questions"
                return Turn("answer", answers=extra)
            value = direct
        if prob < YES_NO_MIN and not (several and (pending in found or direct is not None)):
            # not sure enough: the keyword rules must give the same answer, or the user is asked again
            rules = self.rules.route(text, ctx)
            if rules.kind != "answer" or rules.answers.get(pending) is not value:
                self.last["by"] = "unsure"
                return Turn("unclear")
            self.last["by"] = "classifier+rules"
        # extra answers only when the user lists several things ("a car but no plot"), never from one sentence
        extra = {q: v for q, v in found.items() if q != pending} if several else {}
        return Turn("answer", answers={pending: value, **extra})


def load_router(path: Path = MODEL_PATH):
    """The trained router if its file is there, else None (router.py then uses the keyword rules)."""
    if not Path(path).exists():
        return None
    try:
        return ClassifierRouter(path)
    except Exception as e:                       # a damaged file must not stop the app
        log.warning("router model %s could not be loaded, using the keyword rules: %s", path, e)
        return None
