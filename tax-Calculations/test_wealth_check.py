"""Run with:  python -m pytest -q"""
# pyright: reportArgumentType=false
from wealth_check import Workspace, check

# One salary account for the year: opened at 500,000; net salary 2,400,000 in; spending, Zakat, a donation,
# a car bought for 1,500,000 and its 231B tax. Closing balance = 500,000 + 2,400,000 - all money out.
SPEND = {"exp_electricity": 120000, "exp_telephone": 36000, "exp_other": 600000, "cash_withdrawal": 240000}
OUT = {"zakat": 12500, "donation": 20000, "tax_paid": 30000, "asset_purchase": 1500000}
CLOSING = 500000 + 2400000 - sum(SPEND.values()) - sum(OUT.values())


def ws(**changes):
    base = dict(accounts=[{"name": "Meezan", "opening": 500000, "closing": CLOSING}],
                assets=[{"head": "motor_vehicle", "description": "Car", "opening": 0, "closing": 1500000},
                        {"head": "precious_possession", "description": "Gold", "opening": 300000, "closing": 300000}],
                totals={"salary": 2400000, **SPEND, **OUT})
    base.update(changes)
    return Workspace.model_validate(base)


def test_everything_explained_balances():
    r = check(ws())
    assert r["status"] == "balanced" and r["gap"] == 0
    assert r["opening_net_assets"] == 800000
    assert r["outflows"]["Personal expenses"] == 996000          # cash withdrawn counted as spent
    assert r["handover"]["wealth"]["assets"][0] == {"head": "cash", "description": "Meezan", "opening": 500000,
                                                     "closing": CLOSING}
    assert r["handover"]["wealth"]["expenses"]["other"] == 840000
    assert r["handover"]["found"]["zakat_deducted"] == 12500


def test_bill_tax_moves_from_expenses_to_tax():
    r = check(ws(telecom_tax=6000))
    assert r["status"] == "balanced"
    assert r["handover"]["wealth"]["expenses"]["telephone"] == 30000
    assert r["outflows"]["Tax inside phone and electricity bills"] == 6000


def test_car_not_listed_is_found():
    r = check(ws(assets=[{"head": "precious_possession", "description": "Gold", "opening": 300000, "closing": 300000}]))
    assert r["status"] == "gap" and r["gap"] == -1500000
    kinds = [f["kind"] for f in r["findings"]]
    assert "asset_missing" in kinds and r["handover"] is None
    f = next(f for f in r["findings"] if f["kind"] == "asset_missing")
    assert {s["section"] for s in f["sections"]} >= {"116", "231B"}


def test_unexplained_money_in_is_highlighted_and_not_balanced():
    totals = {"salary": 2400000, **SPEND, **OUT, "unexplained_in": 500000}
    r = check(ws(totals=totals, accounts=[{"name": "Meezan", "opening": 500000, "closing": CLOSING + 500000}],
                 review=[{"id": "t1", "date": "2026-02-10", "description": "IBFT from M Aslam", "amount": 500000,
                          "direction": "in", "category": "unexplained_in"}]))
    assert r["status"] == "needs_explaining"
    f = r["findings"][0]
    assert f["kind"] == "unexplained_in" and f["txn_ids"] == ["t1"]
    assert {s["section"] for s in f["sections"]} == {"111(1)", "39(3)", "111(4)"}
    assert r["gap"] == 500000 and r["gap_after_explaining"] == 0


def test_explained_as_gift_balances():
    totals = {"salary": 2400000, **SPEND, **OUT, "gift_received": 500000}
    r = check(ws(totals=totals, accounts=[{"name": "Meezan", "opening": 500000, "closing": CLOSING + 500000}]))
    assert r["status"] == "balanced" and r["inflows"]["Gifts received"] == 500000
    assert r["handover"]["found"]["gifts_received"] == 500000


def test_typo_in_an_asset_is_spotted():
    r = check(ws(assets=[{"head": "motor_vehicle", "description": "Car", "opening": 0, "closing": 1500000},
                         {"head": "precious_possession", "description": "Gold", "opening": 300000, "closing": 3000000}]))
    assert r["gap"] == 2700000
    assert any(f["kind"] == "typo" and "Gold" in f["detail"] for f in r["findings"])


def test_tips_point_to_the_law():
    r = check(ws())
    sections = {s["section"] for t in r["tips"] for s in t["sections"]}
    assert {"60", "61", "231B", "236K"} <= sections


def test_asset_sold_gain():
    totals = {"salary": 2400000, **SPEND, **OUT, "asset_sale": 400000}
    r = check(ws(totals=totals, accounts=[{"name": "Meezan", "opening": 500000, "closing": CLOSING + 400000}],
                 assets=[{"head": "motor_vehicle", "description": "Car", "opening": 0, "closing": 1500000},
                         {"head": "precious_possession", "description": "Gold", "opening": 300000, "closing": 300000},
                         {"head": "motor_vehicle", "description": "Old bike", "opening": 150000, "closing": 0,
                          "sold_for": 400000}]))
    # gain 250,000 is an inflow; the bike leaving (-150,000) and cash +400,000 balance with it
    assert r["inflows"]["Gain on assets sold"] == 250000
    assert r["status"] == "balanced"
