# SAHARA tax planner (Vakil)

A standalone module that plans legal tax savings over several years for salaried people and sole proprietors.

Three parts:
1. **Calculator** (`sahara_planner/calculator.py`): exact tax for one year, with the law section behind each line. The law
   itself lives in `rules/TY<year>.json`. This is the source of truth.
2. **Agent** (to come): a PPO policy trained from scratch that decides when to contribute to a pension, donate,
   pay Zakat, and sell shares or a plot. Every action it proposes is checked and priced by the calculator.
3. **Exact solver** (to come): finds the true best plan on small cut-down cases, to prove the agent is right.

Run the release tests (no training until they pass):

    cd planner
    python -m pytest tests

The rules and their sources, with what is still unverified: `docs/rules_sheet.md`.
