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
3. **Baselines** (`sahara_planner/baselines.py`): do nothing, greedy (every deduction at once) and a rule of thumb
   frozen on 25 Nov 2026 before any testing.
4. **Agent** (to come): a PPO policy trained from scratch that decides when to contribute to a pension, donate,
   pay Zakat, and sell shares or a plot. Every action it proposes is checked and priced by the calculator.
5. **Exact solver** (`sahara_planner/exact.py`): the true best plan on small, fully known cases (3 tax years,
   decisions every 3 months, coarse amounts), by search with dominance pruning; checked against brute force.

Baselines vs the exact optimum on 100 small cases: `python planner/scripts/compare_small.py` (results in
`results/baselines_vs_exact.json`).

Run the release tests (no training until they pass):

    cd planner
    python -m pytest tests

The rules and their sources, with what is still unverified: `docs/rules_sheet.md`.
