# End-to-end tests: four people, real documents, the real chat

Each test person is answered through the chat, their documents are uploaded to the board (read in the
browser, including one scanned photo read by OCR), the rest is typed, then Check → Confirm and
calculate. The result, the wealth statement and the downloaded IRIS draft are compared with
tax-Calculations.

| Person | What it covers | Expected |
|---|---|---|
| A_golden | one employer, car, plot bought (236K), bank Zakat | refund Rs 47,185 |
| B_two_jobs_kids | two salary certificates (one a scanned photo), 2 children, school fees (s.60D), phone tax | payable Rs 16,750 |
| C_first_time_other_income | first return, rent (s.155), bank tax certificate (final tax + Zakat), donation, car sold, electricity tax (s.235) | payable Rs 164,372 |
| D_high_earner | surcharge, house with home loan (s.63A), donation, pension fund, bank loan, gift from father | refund Rs 26,653 |

Run (backend on :8000 and frontend on :3000, signed in or with sign-in stubbed):

```
pip install reportlab pillow playwright
python cases.py        # expected results -> expected.json
python gen_docs.py     # the documents -> docs/
python run_cases.py    # the browser runs -> report.json, shots/
```
