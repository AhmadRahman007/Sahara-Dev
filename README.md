# SAHARA — AI tax assistant for Pakistan (final, consolidated)

Branch `AmanatFIrst`: the cleaned-up app, built on `Final_Ahmed_Rehman` with Amanat added and dev leftovers removed.
Originally `Final_Ahmed_Rehman`, the one branch the whole app runs from. Brought together on 2 Dec 2026 from
`Ahmed-Rehman-Rebuild` (accounts, Sahara, Nisaab, Vakil, planner, tax calculator, Modal reader), `laiba-voice`
(on-device voice, already merged into the rebuild) and `laiba-kb` (the law knowledge base, `DRAG/sqlite_build`).
Those branches are unchanged.

## The four assistants

| | What it does | Code |
|---|---|---|
| **Sahara** | Files the TY2026 return: yes/no questions (each with why, read aloud, answered by tap or by voice in English or Urdu; a question about the question is answered from the law), then the board where SAHARA's reader reads each document, then the tax, the wealth check and the plan for the IRIS extension | `frontend/app/dashboard/chat`, `services/sahara_return`, `tax-Calculations` |
| **Nisaab** | Balances the wealth statement from bank statements (CSV or PDF). Postings the rules can't sort get AI suggestions from the Modal reader. Once it balances it is sent to Sahara automatically and fills Sahara's wealth section | `frontend/app/dashboard/wealth`, `services/nisaab`, `nisaab/` |
| **Vakil** | A chat about Pakistani tax law, answered from Laiba's knowledge base (the provisions are always shown, with Finance Act 2026 / SRO changes), plus the 5-year tax planner (PPO trained from scratch) | `frontend/app/dashboard/vakil`, `frontend/app/api/vakil/chat`, `frontend/lib/llm.ts`, `DRAG/sqlite_build`, `planner/`, `services/planner` |
| **Amanat** | Savings and investment guide. Re-checks National Savings, SBP, bank rate sheets, PSX and the CDA list every morning (MUFAP fund returns imported weekly), explains each option (return, risk, lock-in, Shariah, tax) and builds a personal plan from income and what the user can spare; code computes every number, the model (same as Vakil's) only explains. Also checks housing schemes and investment offers | `frontend/app/dashboard/amanat`, `services/amanat` (see its README) |

Voice (Laiba): `frontend/lib/voice`, `components/VoiceButton.tsx`, `components/SpeakButton.tsx`; details in
`frontend/lib/voice/README.md`. The audio never leaves the browser.

## What runs where

| Part | Port | Start |
|---|---|---|
| Web app (Next.js) | 3000 | `cd frontend; npm run dev` |
| Law knowledge base (`kb_api.py`, reads `sahara.db`) | 8010 | `cd DRAG\sqlite_build; python kb_api.py --port 8010` |
| Planner (TY2027 calculator + PPO model) | 8002 | `cd services\planner; uvicorn app:app --port 8002` |
| Nisaab | 8003 | `cd services\nisaab; uvicorn app:app --port 8003` |
| Sahara's return service (TY2026) | 8004 | `cd services\sahara_return; uvicorn app:app --port 8004` |
| Amanat's service (savings guide) | 8005 | `cd services\amanat; uvicorn app:app --port 8005` |
| Document reader (Qwen3-VL-8B) | Modal | `services/reader_vlm/modal_app.py`, already deployed as `sahara-reader` |

`.\start-all.ps1` starts the six local parts, each in its own window.

## First-time setup (Windows)

1. **Web app**: `cd frontend`, `npm install`, then copy `.env.example` to `.env.local` and fill in the Supabase keys
   and `SAHARA_READER_TOKEN` (the Modal secret). For voice: `npm run voice:models` (Whisper, ~1.7 GB) and
   `npm run tts:models` (read-aloud voices).
2. **Python** (one venv for all services):
   ```
   pip install -r DRAG\sqlite_build\requirements.txt sentence-transformers
   pip install -r services\planner\requirements.txt -r services\nisaab\requirements.txt -r services\sahara_return\requirements.txt
   pip install -e nisaab
   ```
3. **The law database**: `sahara.db` is not in git. Copy Laiba's built `sahara.db` into `DRAG\sqlite_build\`, or
   build it from the PDFs in `DRAG\source_docs2026-08\` with the stages in `DRAG\sqlite_build\README.md`. Then
   `python 05_build_dense.py` (meaning-based search for Urdu) and `python 03_check_retrieval.py` (the gate).
4. **Vakil's written answers**: add a language model to `frontend/.env.local` (see `frontend/lib/llm.ts`), e.g. Claude:
   `SAHARA_LLM_PROVIDER=anthropic`, `SAHARA_LLM_API_KEY=...`, `SAHARA_LLM_MODEL=claude-sonnet-5-5`.
   Without one, Vakil shows the law itself.
5. **Modal reader**: already deployed. To redeploy: `cd services\reader_vlm`, `modal deploy modal_app.py`.
   `python services\nisaab\check_ai.py` checks that Nisaab reaches it.

## Tests

```
cd frontend; npm test                                   # voice, Sahara, statements, document ownership
cd tax-Calculations; python -m pytest -q
cd services\sahara_return; python -m pytest -q
cd services\reader_vlm; python -m pytest -q
cd planner; python -m pytest -q
cd DRAG\sqlite_build; python -m pytest -q tests         # the real-data tests need sahara.db
cd nisaab; python -m pytest -q
```

## Not in this branch

- On `Ahmed-Rehman-Rebuild`: `extension/`, the IRIS autofill extension (Sahara already produces the plan file it reads).
- On `Ahmed-Rehman-Rebuild`: `training/documents`, the old field-tagger experiments (replaced by the Modal reader), and the
  `/dashboard/reader` and `/dashboard/evaluate` test pages.
- `planner/results`: only the deployed model (`run_v3_s2/best.zip`) and the final scores (`baselines_vs_exact.json`,
  `search_test.json/.txt`) are kept; every run's logs and learning curves are on `Final_Ahmed_Rehman`, the other
  seeds' checkpoints on the rebuild branch.
- Experiments that were switched off or replaced, also kept on `Final_Ahmed_Rehman`: the KB reranker
  (`DRAG/sqlite_build/reranker`, left off; its RESULTS.md says why), the planner's pilot / expert-iteration /
  small-model scripts, the old Python wealth check (Nisaab does it now) and Amanat's bare test page.
