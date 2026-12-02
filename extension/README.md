# SAHARA IRIS extension

Fills the FBR IRIS 2.0 income tax return (114(1), salaried individual, tax year 2026) from SAHARA's filing draft.
The user stays in control: the extension types figures and marks them green; it never presses Save, Submit,
Start Return Filling or Pay.

## Parts

| Folder / file | What it is |
|---|---|
| `autofill/` | The Chrome extension (Manifest V3). `filler.js` is the engine, `panel.js` the panel shown on IRIS, `background.js` receives the plan from the SAHARA web app, `popup.*` loads a plan file. |
| `recorder/` | Read-only helper extension used to capture IRIS screens (fields + HTML) while building the field map. |
| `IRIS_FIELD_MAP.md` | Every IRIS screen, line code, column and "+" picker, captured from the live portal on 21 Nov 2026. |
| `fixtures/` | The captured IRIS pages (personal details and session tokens removed). |
| `tests/` | Engine tests that run against the captured pages in jsdom. |
| `../tax-Calculations/iris_autofill.py` | Turns SAHARA's calculation into the autofill plan (IRIS codes, columns, values). |

## How it works

1. SAHARA calculates the return and builds an **autofill plan**: for each IRIS screen, which row (by its IRIS line
   code, e.g. `1009` pay, `64020004` tax deducted u/s 149) and column gets which value, and which items to add
   through IRIS's "+" pickers (withholding sections, expenses, allowances, credits).
2. The plan reaches the extension ("Send to IRIS" in SAHARA, or the popup's "Load plan file").
3. On IRIS the panel offers **Tick my income sources** (first screen), then **Fill my return** (navigates the left
   menu, adds picker rows, types each value digit by digit) and **Verify** (re-opens every screen and confirms
   IRIS kept each value).
4. Whatever SAHARA did not collect (employer NTN, asset details, withholding agents) is listed under
   "Left for you".

## Install (development)

`chrome://extensions` → Developer mode → **Load unpacked** → select `extension/autofill`.

## Tests

```
cd extension && npm install && npm test          # engine against captured IRIS pages
cd tax-Calculations && python -m pytest -q        # plan generator (checks every code exists on IRIS)
```
