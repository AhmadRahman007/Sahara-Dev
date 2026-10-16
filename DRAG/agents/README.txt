DRAG/agents/ - SAHARA's law agents

The working orchestrator and the three law agents are in backend/orchestrator.py (they run inside the app):

  father agent (backend/agent.py)
    └─ a law question ─► orchestrator: SAHARA's trained classifier picks the agent
                          (training/orchestrator/, model backend/models/sahara-orchestrator.json)
                            ├─ salaried agent     ┐ all search DRAG with SAHARA's search model + reranker
                            ├─ business agent     │ (DRAG/search/retriever.py), each seeing only the law the
                            ├─ freelancer agent   │ pipelines tagged for its taxpayer (DRAG/search/audience.py)
                            └─ general agent      ┘ then the answer model writes for that taxpayer

legacy/   the first version of these agents (keyword routing, Ollama era). Not runnable and not used: kept for
          reference. Its keyword routing is the baseline the trained orchestrator is compared with
          (training/orchestrator/train_orchestrator.py).
