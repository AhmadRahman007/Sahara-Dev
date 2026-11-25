# SAHARA tax planner (Vakil)

A standalone module that plans legal tax savings over several years for salaried people and sole proprietors.

Three parts:
1. **Calculator** (`sahara_planner/calculator.py`): exact tax for one year, with the law section behind each line. The law
   itself lives in `rules/TY<year>.json`. This is the source of truth.
2. **Simulator** (`sahara_planner/sim.py`): a Gymnasium env, one month per step over five tax years
   (July 2026 to June 2031). It keeps the cash ledger, masks invalid or unaffordable actions, forces Zakat on its due
   month and the donation by its deadline, and closes every tax year with the calculator. Years after TY2027 use the
   TY2027 rules marked "projected, assuming unchanged law". Same seed = same incomes, prices and shocks, so two
   policies can be compared fairly.
3. **Agent** (to come): a PPO policy trained from scratch that decides when to contribute to a pension, donate,
   pay Zakat, and sell shares or a plot. Every action it proposes is checked and priced by the calculator.
4. **Exact solver** (to come): finds the true best plan on small cut-down cases, to prove the agent is right.

Run the release tests (no training until they pass):

    cd planner
    python -m pytest tests

The rules and their sources, with what is still unverified: `docs/rules_sheet.md`.
