# SAHARA's orchestrator: which law agent answers a question

The father agent sends every law question to the orchestrator (`backend/orchestrator.py`), which picks one of four
law agents. All four search DRAG with SAHARA's search model and reranker; each only sees the law the pipelines
tagged for its taxpayer (`DRAG/search/audience.py`), and the answer model writes for that taxpayer.

| Agent | For questions about | Hidden from its search |
|---|---|---|
| salaried | salary, allowances, bonus, employer deductions | company-only law |
| business | shops, traders, companies, AOPs, turnover | salary-only law |
| freelancer | freelancing, IT / services export, YouTube, Upwork | salary-only and company-only law |
| general | everyone's law: filing, filer status, property, vehicles, bank profit | nothing |

The business and freelancer agents add a note: SAHARA prepares returns for salaried people only.

## The classifier

Same model as the father agent's router (`training/router/`): TF-IDF over word, word-pair and character 2-5-gram
features, multinomial logistic regression with balanced class weights, C chosen on validation by macro-F1, run in
plain Python in the app (`backend/models/sahara-orchestrator.json`, checked equal to scikit-learn). Below 0.50
confidence the general agent answers.

## Data: weak supervision (`labels.py`, `build_data.py`)

Nobody labelled the 7,800 training questions by hand. They are the law questions generated for the search model,
labelled automatically:
1. from their own words when they name exactly one kind of taxpayer ("salary", "shop", "Upwork");
2. otherwise from the pipeline TAGS of the chunk of law each question was written for: company-only or
   business-only law -> business, salary-only law -> salaried, anything else -> general;
3. questions naming two kinds are left out.

The generated questions rarely mention freelancing (the law has few sections on it), so templated questions in
English and Roman Urdu are added, mostly for the freelancer agent. Split 88 / 12 by chunk / template.

## Results (84 hand-labelled questions, `test_handwritten.py`, written before training)

| System | Accuracy | Macro-F1 |
|---|---|---|
| Original DRAG orchestrator (keyword rules, `DRAG/agents/legacy/`) | 0.631 | 0.629 |
| The weak-labelling keyword rules alone | 0.762 | 0.766 |
| **SAHARA orchestrator (trained)** | **0.869** | **0.874** |

The model beats the very keyword rules that labelled most of its data: it also learned from the questions labelled
by the pipelines' tags, and from character n-grams (Roman Urdu, typos). Most of its mistakes send a salaried
question to the general agent, which costs nothing (the general agent sees everything). 3 of 84 questions go to
the business agent wrongly (e.g. "my company pays my children's school fees").

## Do the agents' filters hurt the search?

The tags are not perfect. Checked on the 60 hand-written salaried questions (their right chunks are known): hiding
company-only law loses none of them; also hiding business-only or turnover-tagged law would lose 3 (s.7B profit on
savings is tagged business-only, s.63A house-loan markup carries a turnover condition). So only the reliable tags
are used. Measure the salaried agent's search on the laptop (needs the trained models):

    cd training/retriever
    python evaluate.py --system drag --agent salaried --name drag_salaried_agent --tests handwritten
    python evaluate.py --compare

Run it all again: `python build_data.py && python test_handwritten.py && python train_orchestrator.py` (1 minute).
