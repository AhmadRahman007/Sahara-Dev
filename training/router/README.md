# SAHARA's message router: the father agent's trained classifier

Every chat message reaches the father agent (`backend/agent.py`). The router decides what it is, with **no LLM**:

| Kind | Example | What the father agent does |
|---|---|---|
| `yes` / `no` | "haan ji", "I bought a Corolla", "meri koi gari nahi" | records the answer, asks the next question |
| `law` | "is my bonus taxed?", "plot pe kitna tax lagta hai" | DRAG law search, Gemini writes the answer |
| `clarify` | "what do you mean?", "samajh nahi aaya" | searches the law about the question on screen |
| `greeting` / `thanks` | "aoa", "kaise ho", "shukriya" | a short reply, then back to the question |
| `offtopic` | "tell me a joke", "dollar rate?" | "I can only help with your tax return ..." |
| `unclear` | "pata nahi", "maybe", "hmm" | asks again |

## The model

- **Features** (`backend/classifier.py: features()`): word unigrams and bigrams, the first and last word, character
  2-5-grams inside each word (so "gari / gaari / gadi", "nahi / nahin / nai" and typos land close together), length
  and punctuation cues. TF-IDF with sublinear tf.
- **Classifier**: multinomial logistic regression, balanced class weights. C chosen on validation by macro-F1.
- **In the app**: the weights are exported to `backend/models/sahara-router.json` (2.7 MB, committed) and run in plain
  Python: no scikit-learn on the server, under 1 ms per message. Training checks the exported model gives
  scikit-learn's exact probabilities (largest difference 6e-7) on every validation and test message before saving.

## Safety around the model (`ClassifierRouter`)

A wrong yes / no is the costly mistake: a wrong gate answer ends the session. So an answer is recorded only when:
- the classifier gives it at least 0.70, or the keyword rules give the same answer;
- it isn't worded as a question ("does a motorcycle count?" goes to the law);
- it has no "I don't know" words ("pata nahi" is not a no);
- a "yes" has no negation in it ("I havent") and a "no" contains a word that says no or limits ("nahi", "only",
  "single", "late"); otherwise the user is asked again.

**Several answers in one message**: "I have a car but no property" is split into clauses; each clause naming an
open question's topic is classified on its own. Only lists of several clauses answer other questions (never one
sentence: "my mother gave me gold" answers the gift question, not the gold one), only open questions are answered,
and a message that says yes and no about the same question is asked again.

## Data (`build_data.py`)

5,555 examples (train 4,844 + validation 711):
- **law**: 2,600 real questions from the search model's training data (English, situations, Roman Urdu), plus
  questions about the intake topics from templates ("does my gold count", "kya bike bhi shamil hai").
- **everything else** written in `build_data.py`: yes / no phrases in English and Roman Urdu, answers in each intake
  question's own words ("main filer hoon", "kiraye ke ghar mein rehta hoon"), greetings, thanks, clarifications,
  unsure replies, off-topic requests; with fillers ("ji", "bhai"), casing, punctuation, dropped apostrophes and
  small typos.
- **Split by phrase family**, so the variants of one phrase never sit on both sides: validation measures new
  phrasings.

## Results

Two hand-written test sets (`test_handwritten.py`), messages as users type them with the question on screen.
Never trained on.

**Set 2 (90 messages, the clean score):** written after set 1 had been used to find weak spots, never used to tune
anything. One logic bug it exposed was fixed afterwards (a clause about another question decided the answer to the one on
screen: "no bonus but I did change jobs"). Before that fix: 79 / 90 correct, 1 wrong answer recorded. After it:

| What the father agent does | Keyword rules (before) | SAHARA router |
|---|---|---|
| **correct** | 40 (44.4%) | **80 (88.9%)** |
| WRONG answer recorded | 5 (5.6%) | **0** |
| answer, but asked again (safe) | 30 (33.3%) | 8 (8.9%) |
| wrong route | 14 (15.6%) | 2 (2.2%) |
| missed one of several answers | 1 | 0 |

Classifier alone on set 2: accuracy 0.900, macro-F1 0.906.

**Set 1 (181 messages):** used to find the router's weak spots (fixes were checked on it, so it is optimistic):
rules 54.1% correct with 6 wrong answers, SAHARA router 99.4% with 0. Classifier accuracy 0.983.

**Validation (711 new phrasings, router with the model trained on the training part only):** 92.3% correct,
0.3% wrong answers (2), 5.5% asked again.

**Ablation (validation macro-F1, same model and data):** word features only 0.723, character features only 0.782,
both 0.835.

Run it all again: `python build_data.py && python test_handwritten.py && python train_router.py && python
evaluate_router.py` (about 2 minutes on a laptop). `backend/try_router.py` lets you type messages and see the decision.
