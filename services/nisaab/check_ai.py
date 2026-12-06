"""
Checks that Nisaab can reach the Qwen reader on Modal and gets sensible categories back.

    cd services\nisaab
    python check_ai.py          (uses the reader set in frontend/.env.local; see reader_env.py)

The first call can take 2-3 minutes while Modal wakes the GPU.
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "nisaab"))
sys.path.insert(0, str(HERE))
import reader_env  # noqa: E402

reader_env.load()

from nisaab.ai_suggest import checked, remote_suggester  # noqa: E402
from nisaab.ledger import Transaction  # noqa: E402

suggest = remote_suggester(timeout=600)
if suggest is None:
    sys.exit("No reader configured: put SAHARA_READER_URL and SAHARA_READER_TOKEN in frontend/.env.local.")

rows = [Transaction("1", "A", "2026-07-10", "PAYPRO BEACONHOUSE SCHOOL FEE", 18000, 0),
        Transaction("2", "A", "2026-07-15", "POS IMTIAZ SUPER MARKET", 14500, 0),
        Transaction("3", "A", "2026-08-02", "RAAST FROM FAISAL KHAN", 0, 30000)]
print(f"Asking {os.environ['NISAAB_AI_URL']} about {len(rows)} postings...")
t0 = time.time()
raw = suggest(rows)
print(f"Answered in {time.time() - t0:.0f}s\n")
if not raw:
    sys.exit("No answer. Check: the reader is redeployed with /classify (modal deploy modal_app.py), the password in "
             "frontend/.env.local matches the Modal secret, and the URL has no trailing slash.")
for t in rows:
    s = checked(t, raw.get(t.id))
    print(f"  {t.narration:<32} -> " + (f"{s['category']} ({s['confidence']:.2f}), else {s['alternative']}" if s else "no usable answer"))
print("\nAI suggestions work. Start Nisaab with start-all.ps1 from the repo root")
