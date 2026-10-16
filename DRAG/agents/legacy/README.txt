DRAG/agents/legacy/ - the first specialist agents, kept for reference. NOT used by the app (see ../README.txt).

  orchestrator.py        sends a question to the right specialist(s) using keyword rules
  salaried_agent.py      specialist for salaried people
  business_agent.py      specialist for business / AOP / company taxpayers
  freelancer_agent.py    specialist for freelancers
  test_repair_sections.py  an older copy of DRAG/pipelines/ordinance/test_repair_sections.py

NOT RUNNABLE AS THEY ARE: they import base_agent.py, schemas.py and income_calc.py, which were removed
(with calculators.py, gemini_llm.py, server.py, start_agents.ps1, the old retriever.py copy and the tests).
Their removed helpers are in git history:   git show 6b38b8f:DRAG/agents/<file>
The law search they would use now lives in DRAG/search/retriever.py; the tax maths in tax-Calculations/.
