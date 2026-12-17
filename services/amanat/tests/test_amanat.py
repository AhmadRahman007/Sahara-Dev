import io
import json
from types import SimpleNamespace

import pytest

from amanat import DATA, db, tax
from amanat.checks import check_offer, check_scheme
from amanat.planner import Profile, build_savings_plan
from amanat.scrapers import banks, cdns, mufap, property as prop, sbp
from amanat.scrapers.base import Fetcher


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.load_seed(c, DATA / "seed.json")
    return c


# ---------------- CDNS ----------------
SITA_TEXT = """PROFIT RATES - SARWA ISLAMIC TERM ACCOUNT (SITA)
Effective Period Profit Percentage (PKR)
From To 1-Year 3-Year (Bi-annually) 5-Year (Monthly)
18/11/2026 Till date Rate (% p.a) 12.04% 11.98% 12.12%
Profit PKR Rs12,040 Rs5,990 Rs1,010
21/10/2026 17/11/2026 Rate (% p.a) 11.84% 12.10% 12.12%
Profit PKR Rs11,840 Rs6,050 Rs1,010
"""
DSC_TEXT = """DEFENCE SAVINGS CERTIFICATES
21/10/2026 Till date 10% 21% 34% 49% 67% 88% 113% 142% 176% 215%
01/10/2026 20/10/2026 10% 21% 34% 48% 66% 87% 112% 136% 170% 208%"""
SSC_TEXT = "18/11/2026 Till date 11.8% 11.8% 11.8% 11.8% 11.8% 12.8%\n21/10/2026 17/11/2026 12% 12% 12% 12% 12% 12.8%"
NO_TILL = "05/01/2026 22/01/2026 10.44%\n23/01/2026 15/03/2026 9.96%\n16/03/2026 12.12%"


def test_cdns_current_row_tenures():
    eff, vals, _row = cdns.current_row(SITA_TEXT)
    assert eff == "2026-11-18" and vals == [12.04, 11.98, 12.12]
    rows = cdns.rows_for(next(s for s in cdns.SCHEMES if s["code"] == "SITA"), eff, vals, "u")
    assert [r["tenure_months"] for r in rows] == [12, 36, 60]
    assert all(r["shariah"] == 1 and r["category"] == "nss_islamic" for r in rows)


def test_cdns_dsc_cumulative_annualised():
    eff, vals, _row = cdns.current_row(DSC_TEXT)
    r = cdns.rows_for(next(s for s in cdns.SCHEMES if s["code"] == "DSC"), eff, vals, "u")[0]
    assert r["rate"] == pytest.approx(12.16, abs=0.01) and r["tenure_months"] == 120
    assert "315,000" in r["notes"]


# real layouts from the CDNS files of 21 Oct / 18 Nov 2026
DSC_REAL = """01-Oct-26 20-Oct-26 11.80% 110,000 121,000 134,000 149,000 166,000 186,000 209,000 236,000 268,000 305,000
21-Oct-26 Till Date 11.94% 110,000 121,000 134,000 149,000 167,000 188,000 213,000 242,000 276,000 315,000"""
STSC_REAL = """Rate(%p.a.) 11.12% 11.50% 11.72%
21-Oct-26 17-Nov-26
Profit (PKR) 2780 5750 11,720
Rate(%p.a.) 11.56% 11.90% 12.14%
18-Nov-26 Till Date
Profit (PKR) 2890 5950 12,140"""
BSC_REAL = """History of Profit Rates applied on above schemes
w.e.f 01-JUL-2003 till Date
01-Jul-03 30-Jun-05 Rs. 840.00 10.08%
01-Oct-26 20-Oct-26 Rs. 1070.00 12.84%
21-Oct-26 Till Date Rs. 1080.00 12.96%"""


def test_cdns_real_layouts():
    sch = {s["code"]: s for s in cdns.SCHEMES}
    eff, vals, row = cdns.current_row(DSC_REAL)
    d = cdns.rows_for(sch["DSC"], eff, vals, "u", row)[0]
    assert eff == "2026-10-21" and d["rate"] == 11.94 and json.loads(d["schedule"])[-1] == 215
    eff, vals, row = cdns.current_row(STSC_REAL)
    assert eff == "2026-11-18" and vals == [11.56, 11.90, 12.14]
    eff, vals, row = cdns.current_row(BSC_REAL)  # the heading's "till Date" must not be taken
    assert eff == "2026-10-21" and vals == [12.96]


def test_cdns_index_page():
    html = """<div><span>DSC</span><a href="https://savings.gov.pk/wp-content/uploads/2026/10/DSC_211026_update.pdf">Click</a>
    <span>SSC</span><a href="https://savings.gov.pk/wp-content/uploads/2026/11/SSA_SSCR_181126.pdf">Click</a>
    <a href="https://savings.gov.pk/wp-content/uploads/2026/07/SSA-SSC-18-July-2026.docx">Click here to Download Compound Rates</a>
    <span>SA</span><a href="/wp-content/uploads/2026/10/SavingAccount_wef01X26.pdf">Click to Download</a></div>"""
    links = cdns.index_links(html)
    assert links["SSC"].endswith("SSA_SSCR_181126.pdf") and links["SA"].endswith("SavingAccount_wef01X26.pdf")


def test_cdns_ssc_average():
    eff, vals, _row = cdns.current_row(SSC_TEXT)
    r = cdns.rows_for(next(s for s in cdns.SCHEMES if s["code"] == "SSC"), eff, vals, "u")[0]
    assert r["rate"] == pytest.approx(11.97, abs=0.01)


def test_cdns_fallback_latest_date():
    eff, vals, _row = cdns.current_row(NO_TILL)
    assert eff == "2026-03-16" and vals == [12.12]


def test_cdns_code_matching():
    assert cdns._code_in("SITA-180726.pdf", "SITA")
    assert cdns._code_in("18-7-2026-SISA.docx", "SISA")
    assert not cdns._code_in("SISA-29-January.docx", "SA")
    assert not cdns._code_in("SSA-2026.pdf", "SA")
    assert cdns._code_in("SA-2026.pdf", "SA")


def test_cdns_rejects_insane_rate():
    with pytest.raises(Exception):
        cdns.rows_for(next(s for s in cdns.SCHEMES if s["code"] == "RIC"), None, [99.0], "u")


# ---------------- SBP ----------------
def test_sbp_parse():
    text = ("A snapshot of Pakistan's key financial and economic indicators SBP Policy Rate 12.00%p.a. "
            "SBP Overnight Reverse (Repo) Ceiling Rate 13.00%p.a. SBP Overnight Reverse (Floor) Rate 11.00%p.a. "
            "6-M KIBOR 12.15%")
    rows = {r["key"]: r["value"] for r in sbp.parse(text, "u")}
    assert rows["policy_rate"] == 12.0 and rows["repo_ceiling"] == 13.0 and rows["repo_floor"] == 11.0
    assert rows["kibor_6m"] == 12.15


def test_sbp_requires_policy_rate():
    with pytest.raises(Exception):
        sbp.parse("nothing here", "u")


# ---------------- MUFAP ----------------
MUFAP_OLD = """<table><tr><th>Fund Name</th><th>Validity Date</th><th>NAV</th><th>YTD</th><th>MTD</th><th>1 Day</th>
<th>15 Days</th><th>30 Days</th><th>90 Days</th><th>180 Days</th><th>270 Days</th><th>365 Days</th></tr>
<tr><td colspan="12">Money Market</td></tr>
<tr><td>JS Money Market Fund</td><td>Dec 04, 2026</td><td>101.2</td><td>11.65</td><td>12.1</td><td>12</td><td>12</td><td>12.42</td><td>11</td><td>11</td><td>11</td><td>11.33</td></tr>
<tr><td>UBL Liquidity Fund</td><td>Dec 04, 2026</td><td>104.2</td><td>11.25</td><td>11</td><td>11</td><td>11</td><td>11.86</td><td>11</td><td>11</td><td>11</td><td>11.17</td></tr>
<tr><td colspan="12">Shariah Compliant Money Market</td></tr>
<tr><td>Atlas Islamic Money Market Fund</td><td>Dec 04, 2026</td><td>50</td><td>11.16</td><td>11</td><td>11</td><td>11</td><td>11.77</td><td>11</td><td>11</td><td>11</td><td>11.18</td></tr>
<tr><td colspan="12">Equity</td></tr>
<tr><td>Some Stock Fund</td><td>Dec 04, 2026</td><td>20</td><td>(3.10)</td><td>1</td><td>0</td><td>0</td><td>2</td><td>1</td><td>1</td><td>1</td><td>(2.58)</td></tr>
<tr><td colspan="12">Voluntary Pension Scheme - Shariah Compliant Debt</td></tr>
<tr><td>AWT Islamic Pension Fund - Debt</td><td>Dec 03, 2026</td><td>200</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11.61</td></tr>
<tr><td>No Return Fund</td><td>Dec 03, 2026</td><td>10</td><td>N/A</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td><td>N/A</td></tr>
</table>"""
MUFAP_NEW = """<table><thead><tr><th>Sector</th><th>Fund</th><th>Category</th><th>Inception Date</th><th>Validity Date</th>
<th>NAV</th><th>YTD</th><th>MTD</th><th>1 Day</th><th>15 Days</th><th>30 Days</th><th>90 Days</th><th>180 Days</th>
<th>270 Days</th><th>365 Days</th><th>2 Years</th><th>3 Years</th></tr></thead><tbody>
<tr><td>Open-End</td><td>NBP Islamic Money Market Fund</td><td>Shariah Compliant Money Market</td><td>2020</td><td>04-Dec-2026</td>
<td>10.1</td><td>11.14</td><td>11</td><td>11</td><td>11</td><td>11.39</td><td>11</td><td>11</td><td>11</td><td>11.00</td><td>14</td><td>16</td></tr>
<tr><td>Open-End</td><td>Pakistan Income Fund</td><td>Income</td><td>2002</td><td>04-Dec-2026</td>
<td>55</td><td>12</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>17.59</td><td>14</td><td>16</td></tr>
</tbody></table>"""


def test_mufap_heading_rows():
    rows = {r["name"]: r for r in mufap.parse_html(MUFAP_OLD, "u")}
    assert rows["JS Money Market Fund"]["category"] == "mf_money_market" and rows["JS Money Market Fund"]["shariah"] == 0
    assert rows["Atlas Islamic Money Market Fund"]["shariah"] == 1
    assert rows["Some Stock Fund"]["rate"] == -2.58 and rows["Some Stock Fund"]["category"] == "mf_equity"
    assert rows["AWT Islamic Pension Fund - Debt"]["category"] == "vps_debt"
    assert "No Return Fund" not in rows
    assert rows["JS Money Market Fund"]["as_of"] == "2026-12-04"


def test_mufap_category_column():
    rows = {r["name"]: r for r in mufap.parse_html(MUFAP_NEW, "u")}
    assert rows["NBP Islamic Money Market Fund"]["category"] == "mf_money_market"
    assert rows["NBP Islamic Money Market Fund"]["shariah"] == 1
    assert rows["Pakistan Income Fund"]["rate"] == 17.59 and rows["Pakistan Income Fund"]["tax_key"] == "mf_debt"


def test_mufap_medians():
    rows = mufap.parse_html(MUFAP_OLD, "u") + mufap.parse_html(MUFAP_NEW, "u")
    meds = {m["key"]: m["value"] for m in mufap.medians(rows, "u")}
    assert meds["median_mf_money_market"] == pytest.approx(11.175, abs=0.01)


# ---------------- banks ----------------
HBL_TEXT = """Indicative and Annualized Rates on Deposits
1 PLS Savings Chequing Account Simple Interest Rate Effective Interest Rate
For balances from Rs. 1/- and above 10.00% 10.25%
HBL Value Account Monthly 10.00% 10.47%
HBL Nisa FCY Savings Account 1.50% 1.51%
HBL Term Deposit 1 Year 10.50% 10.50%
Business Account 5.00%
"""
HM_TEXT = """HABIB METRO Rozana Munafa Savings Account Monthly 10.00% 10.50%
HABIB METRO Saving Plus Account - Individuals only Monthly 10.00% 10.25%
Foreign Currency Savings Account Half Yearly USD 1.00% 1.00%
Special Term Deposit 6 Months At Maturity 10.75% 11.00%"""


def test_bank_sheet_rows():
    bank = next(b for b in banks.BANKS if b["key"] == "habibmetro")
    rows = {r["name"]: r for r in banks.parse_sheet(HM_TEXT, bank, "u")}
    assert rows["HABIB METRO Rozana Munafa Savings Account"]["rate"] == 10.5
    assert rows["Special Term Deposit 6 Months"]["tenure_months"] == 6
    assert rows["Special Term Deposit 6 Months"]["category"] == "bank_term"
    assert not any("Foreign" in n for n in rows)


def test_bank_hbl_skips_fcy_and_business():
    bank = next(b for b in banks.BANKS if b["key"] == "hbl")
    names = [r["name"] for r in banks.parse_sheet(HBL_TEXT, bank, "u")]
    assert "HBL Value Account" in names and "HBL Term Deposit 1 Year" in names
    assert not any("FCY" in n or "Business" in n for n in names)


ABL_REAL = """Islamic Banking Deposits Oct-26 Sep-26 Aug-26 Jul-26 Jun-26 May-26
Allied Aitbar Khanum Saving Account ٹنؤاکا 8.00% 8.00% 8.00% 8.01% 7.79% 15.50%
Allied Islamic Saving Account FCY - USD 0.10% 0.10% 0.10% 0.10% 0.10% 0.10%"""
BAHL_REAL = """Savings Deposit Schemes Monthly Average Balance of PKR Monthly Average Balance of Above PKR
AL Habib PLS Savings Account 10.00% 9.50%
AL Habib Mahana Munafa Account
1 Year 10.75%
2 Years 9.75%
FCY Fixed Deposits USD GBP EURO SAR AED
7 days 1.50% 1.00% 1.00% - -"""


def test_bank_column_choice_and_sections():
    abl = next(b for b in banks.BANKS if b["key"] == "abl_islamic")
    rows = banks.parse_sheet(ABL_REAL, abl, "u")
    assert [(r["name"], r["rate"]) for r in rows] == [("Allied Aitbar Khanum Saving Account", 8.0)]  # newest month
    bahl = next(b for b in banks.BANKS if b["key"] == "bahl")
    rows = {r["name"]: r for r in banks.parse_sheet(BAHL_REAL, bahl, "u")}
    assert rows["AL Habib PLS Savings Account"]["rate"] == 10.0  # balance up to Rs 10 million
    assert rows["AL Habib Mahana Munafa Account (1 Year)"]["tenure_months"] == 12
    assert rows["AL Habib Mahana Munafa Account (2 Years)"]["rate"] == 9.75
    assert len(rows) == 3  # nothing from the foreign-currency section


def test_hbl_quarter_urls():
    from datetime import date
    u = banks._quarter_hbl(date(2026, 12, 6))
    assert "01_.10.2026_to_31_.12.2026" in u[0] and "01_.07.2026_to_30_.09.2026" in u[1]


# ---------------- property ----------------
CDA_HTML = """<html><body><nav><ul><li>Home</li><li>Tenders</li></ul></nav><main>
<h2>Zone 1</h2><ul><li>Abdullah Town, H-17</li><li>Green Valley, D-14</li></ul>
<h2>Zone 4</h2><ul><li>Gulberg Town (1&amp;2), Lehtrar Road</li><li>Bahria Enclave (Extension), Zone-4</li><li>Koral Town</li></ul>
</main></body></html>"""


def test_cda_zone_list():
    rows = prop.parse_zone_list(CDA_HTML, "u", "CDA", "Islamabad", "illegal")
    names = [r["name"] for r in rows]
    assert names == ["Abdullah Town", "Green Valley", "Gulberg Town (1&2)", "Bahria Enclave (Extension)", "Koral Town"]
    assert rows[0]["location"] == "H-17, Zone 1"


# ---------------- tax ----------------
def test_salary_tax_slabs():
    assert tax._builtin_salary_tax(600_000) == 0
    assert tax._builtin_salary_tax(1_200_000) == 6_000
    assert tax._builtin_salary_tax(2_400_000) == 156_000
    assert tax._builtin_salary_tax(8_000_000) == 1_424_000 + 350_000


@pytest.fixture(autouse=True)
def no_kb(monkeypatch):
    """Tests must not depend on whether kb_api happens to be running on this machine."""
    monkeypatch.setattr(tax, "_kb_calculate", lambda x: None)


def test_salary_tax_prefers_kb(monkeypatch):
    monkeypatch.setattr(tax, "_kb_calculate", lambda x: {"total": 123.0, "sources": {"slab": "ITO p.200"}})
    t, src = tax.salary_tax(1_000_000)
    assert t == 123.0 and "KB" in src


def test_vps_credit_formula():
    c = tax.vps_credit(2_400_000, 600_000)  # contribution above the 20% cap of 480,000
    assert c["cap"] == 480_000 and c["eligible_amount"] == 480_000
    assert c["credit"] == round(156_000 / 2_400_000 * 480_000)
    assert tax.vps_credit(500_000, 50_000)["credit"] == 0


def test_rate_for():
    assert tax.rate_for("bank_profit", True) == 20 and tax.rate_for("bank_profit", False) == 40
    assert tax.rate_for("nss_profit", False) == 30
    assert tax.rate_for("nss_bsc_pba", True) == 10


# ---------------- planner ----------------
def test_plan_emergency_first_and_totals(con):
    p = Profile(monthly_income=150_000, monthly_spare=30_000, savings_now=100_000, goal="long", age=28,
                annual_taxable_salary=2_400_000)
    pl = build_savings_plan(con, p)
    assert pl["ok"]
    assert pl["emergency"]["target"] == 360_000 and pl["emergency"]["gap"] == 260_000
    assert pl["buckets"][0]["key"] == "emergency"
    assert abs(pl["totals"]["monthly"] - 30_000) <= 300  # rounding to Rs 100 per bucket
    later = sum(b["monthly_later"] for b in pl["buckets"])
    assert abs(later - 30_000) <= 300
    eq = [b for b in pl["buckets"] if b["key"] == "mf_equity"]
    assert eq and eq[0]["projection"] is None


def test_plan_shariah_only(con):
    pl = build_savings_plan(con, Profile(monthly_income=200_000, monthly_spare=50_000, savings_now=1_000_000, goal="medium",
                                shariah=True, age=40))
    for b in pl["buckets"]:
        for e in b.get("examples", []):
            assert e["shariah"] == 1
        if b.get("product"):
            assert b["product"]["shariah"] == 1


def test_plan_senior_gets_behbood(con):
    pl = build_savings_plan(con, Profile(monthly_income=90_000, monthly_spare=20_000, savings_now=1_000_000, goal="income",
                                risk="low", age=63))
    assert any((b.get("product") or {}).get("id") == "cdns:bsc" for b in pl["buckets"])


def test_plan_nonfiler_warning(con):
    pl = build_savings_plan(con, Profile(monthly_income=100_000, monthly_spare=20_000, savings_now=500_000, goal="long",
                                filer=False, age=30))
    assert pl["nonfiler_extra_tax"] > 0
    assert any("non-filer" in w for w in pl["warnings"])
    assert not any(b["key"] == "vps" for b in pl["buckets"])


def test_plan_rejects_bad_input(con):
    assert not build_savings_plan(con, Profile(monthly_income=50_000, monthly_spare=80_000))["ok"]


def test_plan_projection_math(con):
    # no emergency gap, short goal: NSS 1-year certificate projection checks against the formula
    pl = build_savings_plan(con, Profile(monthly_income=100_000, monthly_spare=10_000, savings_now=10_000_000,
                                monthly_expenses=50_000, goal="short", age=30))
    b = next(b for b in pl["buckets"] if b["key"] == "nss")
    r, m = b["rate"], 12
    i = r / 1200
    expect = b["monthly"] * ((1 + i) ** m - 1) / i + b["lump"] * (1 + i) ** m - b["contributed"]
    assert abs(b["projection"]["profit_before_tax"] - expect) <= 100


# ---------------- checks ----------------
def test_scheme_match(con):
    r = check_scheme(con, "gulberg town")
    assert r["matches"] and r["matches"][0]["name"].startswith("Gulberg Town")
    r2 = check_scheme(con, "Bahria Town")
    assert not any(m["name"].startswith("Bahria Enclave") for m in r2["matches"])
    r3 = check_scheme(con, "Totally Unknown Heights")
    assert not r3["matches"] and "does NOT mean" in r3["notes"][0]


def test_offer_red_flags(con):
    r = check_offer(con, "Invest 1 lakh and get 8% monthly profit guaranteed, refer 5 friends for bonus. Join our WhatsApp group.")
    text = " ".join(r["red_flags"])
    assert "8% a month" in text and "guaranteed" in text and "referral" in text.lower()


# ---------------- agent loop (fake Claude) ----------------
class FakeClient:
    def __init__(self):
        self.calls = 0
        self.messages = self

    def create(self, **kw):
        self.calls += 1
        if self.calls == 1:
            return SimpleNamespace(content=[SimpleNamespace(type="tool_use", id="t1", name="make_plan",
                                                            input=dict(monthly_income=150000, monthly_spare=30000))])
        if self.calls == 2:
            last = kw["messages"][-1]["content"][0]
            assert last["type"] == "tool_result"
            assert json.loads(last["content"])["ok"] is True
            return SimpleNamespace(content=[SimpleNamespace(type="tool_use", id="t2", name="search_options",
                                                            input=dict(text="behbood"))])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="Here is your plan.")])


def test_agent_loop(con):
    from amanat import agent
    out = agent.answer_savings_question(con, [{"role": "user", "content": "I save 30k"}], client=FakeClient())
    assert out["reply"] == "Here is your plan." and out["plan"]["ok"]
    assert [t["tool"] for t in out["trace"]] == ["make_plan", "search_options"]
    res = agent.run_tool(con, "search_options", {"text": "behbood"})
    assert res["options"][0]["id"] == "cdns:bsc"


# ---------------- refresh: failure keeps old rows as stale ----------------
def test_refresh_offline_failure_keeps_seed(tmp_path, monkeypatch):
    import refresh
    c = db.connect(tmp_path / "r.db")
    rep = refresh.run(["sbp", "cdns"], offline_dir=tmp_path / "nofixtures", con=c, quiet=True)
    assert all(not r["ok"] for r in rep)
    assert c.execute("SELECT COUNT(*) FROM options WHERE source='cdns' AND stale=1").fetchone()[0] >= 10
    assert c.execute("SELECT value FROM benchmarks WHERE key='policy_rate'").fetchone()[0] == 12.0


def test_refresh_offline_success(tmp_path):
    """Full CDNS run through the WordPress media API using generated Word files."""
    import docx
    import refresh
    from amanat.scrapers.base import Fetcher as F
    fx = tmp_path / "fx"
    fx.mkdir()
    media = []
    texts = {"SITA": SITA_TEXT, "DSC": DSC_TEXT, "SSC": SSC_TEXT,
             "RIC": "21/10/2026 Till date 12.12%", "BSC": "21/10/2026 Till date 12.96%",
             "STSC": "18/11/2026 Till date 11.56% 11.90% 12.14%", "SA": "18/11/2026 Till date 10.50%"}
    for code, text in texts.items():
        url = f"https://savings.gov.pk/wp-content/uploads/2026/11/{code}-181126.docx"
        d = docx.Document()
        for line in text.splitlines():
            d.add_paragraph(line)
        buf = io.BytesIO()
        d.save(buf)
        (fx / F._slug(url)).write_bytes(buf.getvalue())
        media.append({"source_url": url, "title": {"rendered": code}, "date": "2026-11-18T10:00:00", "mime_type": "x"})
    key = F._slug("https://savings.gov.pk/wp-json/wp/v2/media?per_page=100&orderby=date&order=desc")
    (fx / key).write_text(json.dumps(media))
    c = db.connect(tmp_path / "s.db")
    rep = refresh.run(["cdns"], offline_dir=fx, con=c, quiet=True)
    assert rep[0]["ok"], rep
    row = c.execute("SELECT rate, stale, source_url FROM options WHERE id='cdns:sita-36m'").fetchone()
    assert row[0] == 11.98 and row[1] == 0 and row[2].endswith("SITA-181126.docx")
    # PBA had no file this time: its snapshot row stays, marked stale (fixed ids are kept)
    assert c.execute("SELECT stale FROM options WHERE id='cdns:pba'").fetchone()[0] == 1


# ---------------- Gemini / OpenAI-compatible path ----------------
class FakeResp:
    def __init__(self, data, code=200):
        self._d, self.status_code = data, code

    def json(self):
        return self._d


def test_agent_gemini_openai_compatible(con):
    from amanat import agent
    sent = []

    def post(url, json=None, headers=None, timeout=None):
        sent.append(json)
        if len(sent) == 1:
            return FakeResp({"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "extra_content": {"google": {"thought_signature": "sig"}},
                 "function": {"name": "search_options", "arguments": "{\"text\": \"behbood\"}"}}]}}]})
        return FakeResp({"choices": [{"message": {"role": "assistant", "content": "Behbood pays 12.96%."}}]})

    cfg = {"provider": "openai", "key": "k", "model": "gemini-x", "reasoning": "minimal",
           "base_url": "https://generativelanguage.googleapis.com/v1beta/openai"}
    out = agent.answer_savings_question(con, [{"role": "user", "content": "behbood?"}], cfg=cfg, post=post)
    assert out["reply"] == "Behbood pays 12.96%." and out["trace"][0]["tool"] == "search_options"
    first, second = sent
    assert first["reasoning_effort"] == "minimal" and first["tools"][0]["type"] == "function"
    assert first["messages"][0]["role"] == "system"
    # the assistant turn goes back unchanged (Gemini thought signature kept), then the tool result
    assert second["messages"][-2]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "sig"
    assert second["messages"][-1]["role"] == "tool" and "cdns:bsc" in second["messages"][-1]["content"]


def test_agent_reports_provider_error(con):
    from amanat import agent
    cfg = {"provider": "openai", "key": "k", "model": "m", "reasoning": "minimal", "base_url": "https://x/v1"}
    with pytest.raises(RuntimeError, match="429"):
        agent.answer_savings_question(con, [{"role": "user", "content": "hi"}], cfg=cfg,
                   post=lambda *a, **k: FakeResp([{"error": {"message": "quota"}}], 429))


def test_config_reads_frontend_env(tmp_path, monkeypatch):
    from amanat import config
    env = tmp_path / ".env.local"
    env.write_text("SAHARA_LLM_PROVIDER=openai\nSAHARA_LLM_API_KEY=abc\nSAHARA_LLM_MODEL=gemini-3.6-flash\n"
                   "SAHARA_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai\n")
    monkeypatch.setattr(config, "FRONTEND_ENV", env)
    for k in config.KEYS:
        monkeypatch.delenv(k, raising=False)
    assert config.load() == "frontend/.env.local"
    c = config.llm()
    assert c["provider"] == "openai" and c["key"] == "abc" and c["model"] == "gemini-3.6-flash"


def test_mufap_from_saved_file(tmp_path):
    rows_html = "".join(
        f"<tr><td>Fund {i}</td><td>Dec 04, 2026</td><td>10</td><td>11</td><td>11</td><td>11</td><td>11</td>"
        f"<td>11</td><td>11</td><td>11</td><td>11</td><td>{10 + i / 100:.2f}</td></tr>" for i in range(35))
    page = MUFAP_OLD.replace("</table>", rows_html.replace("<tr><td>Fund", "<tr><td>MM Fund") + "</table>")
    f = tmp_path / "mufap.html"
    f.write_text(page, encoding="utf-8")
    out = mufap.from_file(str(f))
    assert len(out["options"]) >= 30 and "saved copy" in out["options"][0]["notes"]
    # a live MUFAP list replaces the snapshot's renamed funds instead of keeping them as stale duplicates
    c = db.connect(tmp_path / "m.db")
    db.load_seed(c, DATA / "seed.json")
    db.merge_source(c, "options", "mufap", out["options"], drop_seed=True)
    assert c.execute("SELECT COUNT(*) FROM options WHERE source='mufap' AND stale=1").fetchone()[0] == 0
    with pytest.raises(Exception):
        mufap.from_file(str(tmp_path / "missing.html"))


# ---------------- refused sites ----------------
def test_refused_site_keeps_imported_rows(tmp_path, monkeypatch):
    import refresh
    from amanat.scrapers import base
    c = db.connect(tmp_path / "x.db")
    db.load_seed(c, DATA / "seed.json")
    db.merge_source(c, "options", "mufap", [dict(id="mufap:x", provider="AMC", name="X Fund", category="mf_money_market",
                                                 shariah=0, rate=11.0, tax_key="mf_debt")], drop_seed=True)

    def refused(fetcher):
        raise base.Refused("https://www.mufap.com.pk/x: HTTP 403")
    monkeypatch.setattr(mufap, "scrape", refused)
    rep = refresh.run(["mufap"], con=c, quiet=True)
    assert rep[0].get("skipped") and not rep[0]["ok"]
    assert c.execute("SELECT stale FROM options WHERE id='mufap:x'").fetchone()[0] == 0


class CrawlFetcher:
    """Home page -> scheme pages -> rate files; the WordPress API answers 401."""
    def __init__(self, pages, files):
        self.pages, self.files = pages, files

    def json(self, url, params=None):
        from amanat.scrapers.base import Refused
        raise Refused(f"{url}: HTTP 401")

    def get(self, url, params=None):
        from amanat.scrapers.base import Fetched, ScrapeError
        if url in self.pages:
            html, links = self.pages[url]
            return Fetched(url=url, content=b"", content_type="text/html", html=html, links=links)
        if url in self.files:
            return Fetched(url=url, content=b"", content_type="application/pdf", text=self.files[url])
        raise ScrapeError(f"{url}: 404")


def test_cdns_crawl_fallback():
    up = "https://savings.gov.pk/wp-content/uploads/2026/"
    pages = {
        "https://savings.gov.pk/": ("", [("https://savings.gov.pk/sarwa-islamic-term-account/", "Sarwa Islamic Term Account"),
                                         ("https://savings.gov.pk/defence-savings-certificates/", "Defence Savings"),
                                         ("https://savings.gov.pk/careers/", "Careers"),
                                         (up + "11/RIC-181126.pdf", "RIC rates")]),
        "https://savings.gov.pk/sarwa-islamic-term-account/": ("", [(up + "08/SITA-180726.pdf", "old"),
                                                                     (up + "11/SITA-181126.pdf", "new")]),
        "https://savings.gov.pk/defence-savings-certificates/": ("", [(up + "10/DSC-211026.pdf", "DSC")]),
    }
    files = {up + "11/SITA-181126.pdf": SITA_TEXT, up + "08/SITA-180726.pdf": "18/07/2026 Till date 1% 1% 1%",
             up + "10/DSC-211026.pdf": DSC_TEXT, up + "11/RIC-181126.pdf": "21/10/2026 Till date 12.12%"}
    out = cdns.scrape(CrawlFetcher(pages, files))
    rows = {r["id"]: r for r in out["options"]}
    assert rows["cdns:sita-36m"]["rate"] == 11.98  # newest upload folder wins over the July file
    assert rows["cdns:dsc"]["rate"] == pytest.approx(12.16, abs=0.01) and rows["cdns:ric"]["rate"] == 12.12
    assert any("public pages" in e for e in out["errors"])


def test_refused_bank_keeps_its_rows(tmp_path):
    c = db.connect(tmp_path / "b.db")
    db.load_seed(c, DATA / "seed.json")
    fresh = [dict(id="bank_bahl:x", provider="Bank AL Habib", name="X Savings Account", category="bank_savings",
                  shariah=0, rate=10.0, tax_key="bank_profit")]
    db.merge_source(c, "options", "banks", fresh, drop_seed=True, keep_prefixes=("bank_hbl:",))
    hbl = c.execute("SELECT stale FROM options WHERE id LIKE 'bank_hbl:%'").fetchall()
    assert hbl and hbl[0][0] == 1  # HBL refused: its snapshot row stays, marked stale
    assert not c.execute("SELECT 1 FROM options WHERE id LIKE 'bank_habibmetro:%'").fetchall()  # replaced list


def test_block_page_is_a_refusal():
    from amanat.scrapers.base import is_block_page
    hbl = b'<html style="height:100%"><head><META NAME="ROBOTS" CONTENT="NOINDEX, NOFOLLOW"><script src="/_Incapsula_Resource?x=1"></script>'
    assert is_block_page("https://www.hbl.com/assets/documents/Rate_Sheet_.pdf", hbl)
    assert not is_block_page("https://www.hbl.com/a.pdf", b"%PDF-1.7 ...")
    assert not is_block_page("https://www.hbl.com/page", hbl)  # an HTML page URL is not a file


def test_list_source_drops_rows_from_older_runs(tmp_path):
    c = db.connect(tmp_path / "o.db")
    row = dict(provider="ABL", category="bank_savings", shariah=1, tax_key="bank_profit")
    db.merge_source(c, "options", "banks", [dict(row, id="bank_abl_islamic:old-name", name="Old", rate=15.5),
                                            dict(row, id="bank_hbl:pls", name="PLS", rate=10.25)], drop_seed=True)
    db.merge_source(c, "options", "banks", [dict(row, id="bank_abl_islamic:new-name", name="New", rate=8.0)],
                    drop_seed=True, keep_prefixes=("bank_hbl:",))
    ids = {r[0]: r[1] for r in c.execute("SELECT id, stale FROM options")}
    assert "bank_abl_islamic:old-name" not in ids and ids["bank_abl_islamic:new-name"] == 0
    assert ids["bank_hbl:pls"] == 1  # HBL refused this time: kept, marked stale


# ---------------- change tracking and schedule ----------------
def test_rate_change_recorded_between_live_runs(tmp_path):
    c = db.connect(tmp_path / "c.db")
    db.load_seed(c, DATA / "seed.json")
    row = dict(id="cdns:ric", provider="National Savings (CDNS)", name="Regular Income Certificate", category="nss",
               shariah=0, tax_key="nss_profit")
    db.merge_source(c, "options", "cdns", [dict(row, rate=12.30, as_of="2026-12-01")])  # snapshot -> live: not a change
    assert db.recent_changes(c) == []
    db.merge_source(c, "options", "cdns", [dict(row, rate=12.30, as_of="2026-12-01")])  # same rate: nothing
    db.merge_source(c, "options", "cdns", [dict(row, rate=12.12, as_of="2026-12-18")])  # live -> live change
    ch = db.recent_changes(c)
    assert len(ch) == 1 and ch[0]["old_value"] == 12.30 and ch[0]["new_value"] == 12.12 and ch[0]["as_of"] == "2026-12-18"
    from amanat import agent
    assert agent.run_tool(c, "recent_changes", {"source": "cdns"})["count"] == 1


def test_schedule_due_and_next_run(tmp_path):
    from datetime import datetime, timedelta, timezone
    from amanat import scheduler
    c = db.connect(tmp_path / "s.db")
    assert set(scheduler.due(c)) == set(scheduler.SCHEDULE)  # never run: everything is due
    now = datetime.now(timezone.utc)
    for src, hours in (("cdns", 3), ("sbp", 30), ("banks", 3), ("psx", 3), ("gold", 3), ("property", 48)):
        c.execute("INSERT INTO source_runs (source, ran_at, ok, rows) VALUES (?,?,1,1)",
                  (src, (now - timedelta(hours=hours)).isoformat(), ))
    c.commit()
    assert scheduler.due(c, now) == ["sbp"]  # only sbp is older than a day; property is weekly
    assert set(scheduler.due(c, now, daily_run=True)) == {"cdns", "sbp", "banks", "psx", "gold"}
    assert scheduler.next_run(datetime(2026, 12, 6, 6, 30), 7) == datetime(2026, 12, 6, 7, 0)
    assert scheduler.next_run(datetime(2026, 12, 6, 16, 0), 7) == datetime(2026, 12, 7, 7, 0)
    f = {s["source"]: s for s in scheduler.freshness(c)}
    assert not f["cdns"]["overdue"] and f["mufap"]["overdue"] and f["mufap"]["mode"] == "weekly import by hand"


def test_status_endpoint(monkeypatch):
    monkeypatch.setenv("AMANAT_AUTO_REFRESH", "0")
    from fastapi.testclient import TestClient
    import app as amanat_app
    with TestClient(amanat_app.app) as client:
        j = client.get("/api/status").json()
        assert {s["source"] for s in j["sources"]} >= {"cdns", "banks", "mufap"}
        assert j["refresh"]["auto"] is False and "changes" in j
        assert client.post("/api/mufap-import", content=b"tiny").status_code == 400


def test_plan_button_explains_the_form_plan(con):
    """The chat must explain the plan computed from the form, not one the model re-derives."""
    from amanat import agent
    sent = []

    def post(url, json=None, headers=None, timeout=None):
        sent.append(json)
        return FakeResp({"choices": [{"message": {"role": "assistant", "content": "Here is your plan."}}]})

    cfg = {"provider": "openai", "key": "k", "model": "m", "reasoning": "minimal", "base_url": "https://x/v1"}
    prof = dict(monthly_income=150000, monthly_spare=30000, savings_now=100000, age=28, goal="long", risk="medium",
                shariah=True, filer=False)
    out = agent.explain_plan(con, [{"role": "user", "content": "Explain my savings plan."}], prof, cfg=cfg, post=post)
    assert out["plan"]["ok"] and any(b["key"] == "mf_equity" for b in out["plan"]["buckets"])
    last = sent[0]["messages"][-1]["content"]
    assert "Do not call make_plan again" in last and "Equity (stock) fund (Shariah)" in last


def test_plan_parts_add_up_exactly(con):
    for spare, now in ((30_000, 100_000), (27_350, 0), (12_345, 1_234_567)):
        pl = build_savings_plan(con, Profile(monthly_income=150_000, monthly_spare=spare, savings_now=now, goal="long", age=28,
                                    shariah=True, filer=False))
        assert sum(b["monthly"] for b in pl["buckets"]) == round(spare)
        assert sum(b["lump"] for b in pl["buckets"]) == round(now)
        if pl["phases"]["months_after"]:
            assert sum(b["monthly_later"] for b in pl["buckets"]) == round(spare)


# ---------------- more banks (layouts taken from the published sheets) ----------------
JS_TEXT = """JS Bank Limited
Profit Payout Rates
PKR Savings Product Profit Rate (per annum)
JS Asaan Savings Account 10.00%
Freelance Digital Account Savings 10.00%
Term Deposit Rates (per annum)
With effect from September 01, 2026
Up to 1 Month 3 month 6 month 1 Year 2 Year 3 Year 5 Year
At Maturity 8.49% 9.43% 9.62% 10.45% 9.62% 9.66% 9.65%
Semi Annual Profit Payment 10.11% 9.18% 9.17% 9.13%
Quarterly Profit Payment 9.31% 9.95% 9.11% 9.13% 9.10%
Monthly Profit Intervals 9.04% 9.11% 9.84% 9.07% 9.10% 9.08%
At Maturity 8.74% 9.68% 9.87% 10.70% 9.87% 9.91% 9.90%
Monthly Profit Intervals 9.29% 9.36% 10.09% 9.32% 9.35% 9.33%
For Institutional/Corporate Customers
"""


def test_bank_grid_js():
    js = next(b for b in banks.BANKS if b["key"] == "js")
    rows = {r["name"]: r for r in banks.parse_sheet(JS_TEXT, js, "u")}
    assert rows["JS Term Deposit 1 Year (profit at maturity)"]["rate"] == 10.45   # first (smallest) balance block
    assert rows["JS Term Deposit 1 Year (profit at maturity)"]["tenure_months"] == 12
    assert rows["JS Term Deposit 3 month (monthly profit)"]["rate"] == 9.04      # 6 figures right-aligned from 3 months
    assert rows["JS Term Deposit 5 Year (monthly profit)"]["rate"] == 9.08
    assert rows["JS Asaan Savings Account"]["category"] == "bank_savings"
    assert not any("Semi" in n or "Quarterly" in n for n in rows)


NBP_TEXT = """Indicative Profit Rates on Remunerative Deposits w.e.f. 01st August 2026
Checking Saving Accounts
PLS Savings Account
Profit Rate (Half Yearly) Effective Annual Rate
10.00% p.a. 10.25% p.a.
TSA Tagged Non – MDR Remunerative Checking Deposits
8.01% p.a. 8.17% p.a.
Term Deposits
NBP Premium Aamdani Certificates
Tenor Profit Rate (Monthly) Effective Annual Rate
Year 1 9.80% p.a. 10.25% p.a.
Year 5 10.00% p.a. 10.47% p.a.
"""


def test_bank_nbp_year_n_and_stated_rate():
    nbp = next(b for b in banks.BANKS if b["key"] == "nbp")
    rows = {r["name"]: r for r in banks.parse_sheet(NBP_TEXT, nbp, "u")}
    assert rows["PLS Savings Account"]["rate"] == 10.00
    assert rows["NBP Premium Aamdani Certificates (1 Year)"]["rate"] == 9.80
    assert rows["NBP Premium Aamdani Certificates (5 Year)"]["tenure_months"] == 60
    assert not any("MDR" in n for n in rows)


BOK_TEXT = """Revised PLS Deposit Profit Rates Effective from 01-05-2026
PLS DEPOSITS Revised Rates
PLS Saving Account 10.00%
Special Deposits Account (SDA) 10.00%
Deposit from Financial Institutions, Public Sector Entities & Public Limited Companies 7.00%
TERM DEPOSITS Revised Rates
3 Months TDR 6.25%
1 Year TDR 6.50%
5 Years TDR 6.75%
"""


def test_bank_term_in_product_name():
    bok = next(b for b in banks.BANKS if b["key"] == "bok")
    rows = {r["name"]: r for r in banks.parse_sheet(BOK_TEXT, bok, "u")}
    assert rows["3 Months TDR"]["rate"] == 6.25 and rows["3 Months TDR"]["tenure_months"] == 3
    assert rows["5 Years TDR"]["tenure_months"] == 60
    assert rows["PLS Saving Account"]["rate"] == 10.00
    assert not any("Financial" in n or "PLS Saving Account (" in n for n in rows)


SONERI_HTML = """<html><body><table>
<tr><td>Deposit Category</td><td>Profit Rates (% p.a.)</td></tr>
<tr><td>Saving Deposits</td></tr>
<tr><td>PLS Savings Account / Pensioner's Saving Account</td><td>10.00</td></tr>
<tr><td>Soneri Roshan Savings Account</td><td>10.10</td></tr>
<tr><td>Profit rate on Saving Deposits from Financial Institutions will be at 7.50%</td></tr>
<tr><td>Soneri Monthly Munafa Account (Term Deposit offering monthly profit payments)</td><td>Profit Rates (% p.a.)</td></tr>
<tr><td>1 Year</td><td>10.70</td></tr>
<tr><td>3 Years</td><td>9.75</td></tr>
</table></body></html>"""


def test_bank_html_table_soneri():
    son = next(b for b in banks.BANKS if b["key"] == "soneri")
    rows = {r["name"]: r for r in banks.parse_sheet(banks.html_lines(SONERI_HTML), son, "u")}
    assert rows["PLS Savings Account / Pensioner's Saving Account"]["rate"] == 10.00
    assert not any("Roshan" in n for n in rows)  # Roshan accounts are for overseas Pakistanis
    mm = [r for n, r in rows.items() if n.startswith("Soneri Monthly Munafa Account")]
    assert {r["rate"] for r in mm} == {10.70, 9.75} and {r["tenure_months"] for r in mm} == {12, 36}
    assert not any("Financial" in n for n in rows)


def test_bank_month_patterns_cover_recent_months():
    from datetime import date
    ubl = next(b for b in banks.BANKS if b["key"] == "ubl")
    urls = ubl["patterns"](date(2026, 1, 3))
    assert urls[0].endswith("Projected-Rate-Sheet-January-2026.pdf") and urls[1].endswith("December-2025.pdf")
    mcb = next(b for b in banks.BANKS if b["key"] == "mcb")
    assert mcb["patterns"](date(2026, 11, 20))[0].endswith("14-Provisional-Rates-A4-Nov.pdf")


def test_bank_index_page_finds_newest_sheet(tmp_path):
    from amanat.scrapers.base import Fetcher
    page = ('<a href="https://prodbaf.blob.core.windows.net/data/BAFL%20-%20Deposit%20Rate%20Sheet%20-%203rd%20November'
            '%202026.pdf">Download</a><a href="https://x/BAFL%20-%20Deposit%20Rate%20Sheet%20-%20old.pdf">Download</a>')
    (tmp_path / Fetcher._slug("https://bankalfalah.com/personal-banking/rate-sheet/")).write_text(page)
    alf = next(b for b in banks.BANKS if b["key"] == "alfalah")
    urls = banks.candidates(Fetcher(offline_dir=tmp_path, delay=0), alf)
    assert "November%202026" in urls[0]


# ---------------- gold ----------------
def test_gold_tola_price_from_table_and_text():
    from amanat.scrapers import gold
    html = ("<table><tr><th>Karat</th><th>Per tola</th><th>Per 10 g</th><th>Per gram</th></tr>"
            "<tr><td>24 karat</td><td>Rs 401,936</td><td>Rs 344,595</td><td>Rs 34,460</td></tr>"
            "<tr><td>22 karat</td><td>Rs 368,441</td><td>Rs 315,879</td><td>Rs 31,588</td></tr></table>")
    assert gold.tola_price(html, "") == 401936
    # gold.pk (6 Dec 2026): the figure above its label, and a sentence naming every karat
    text = "Rs. 408800.00\n24 Karat Gold Rate\n(1 Tola)\nRs. 350490.00\n24 Karat Gold Rate\n(10 Gram)"
    assert gold.tola_price("<p>x</p>", text) == 408800
    sentence = ("1 tola Gold Rate in Pakistan for 24 karat is Rs. 408800, 22 Karat Gold price for today is Rs. 374731, "
                "21 karat rate for per tola is Rs. 357700")
    assert gold.tola_price("<p>x</p>", sentence) == 408800       # never the 21-karat figure
    assert gold.tola_price("<p>x</p>", "21 karat per tola Rs. 357700") is None
    assert gold.tola_price("<p>x</p>", "Gold rate 24k per gram Rs 34,460") is None  # gram price is not a tola


def test_gold_scrape_falls_back_to_second_source(tmp_path):
    from amanat.scrapers import gold
    from amanat.scrapers.base import Fetcher
    html = "<table><tr><td>24 karat</td><td>Per tola</td><td>Rs 401,936</td></tr></table>"
    (tmp_path / Fetcher._slug(gold.SOURCES[1][0])).write_text(html)
    out = gold.scrape(Fetcher(offline_dir=tmp_path, delay=0))
    b = {r["key"]: r for r in out["benchmarks"]}
    assert b["gold_tola_24k"]["value"] == 401936 and "UrduPoint" in b["gold_tola_24k"]["label"]
    assert b["gold_10g_24k"]["value"] == round(401936 * 10 / 11.6638)
    assert out["errors"]  # the first source was tried and reported


def test_refused_bank_rows_stay_as_they_are(tmp_path):
    c = db.connect(tmp_path / "u.db")
    row = dict(provider="X", category="bank_savings", shariah=0, tax_key="bank_profit")
    db.merge_source(c, "options", "banks", [dict(row, id="bank_hbl:pls", name="PLS Savings", rate=10.0),
                                            dict(row, id="bank_bahl:a", name="A Savings", rate=9.5)], drop_seed=True)
    db.merge_source(c, "options", "banks", [dict(row, id="bank_bahl:a", name="A Savings", rate=9.75)],
                    drop_seed=True, untouched_prefixes=("bank_hbl:",))
    ids = {r[0]: r[1] for r in c.execute("SELECT id, stale FROM options")}
    assert ids["bank_hbl:pls"] == 0  # refused, not failed: kept as it is, not marked old


def test_bank_file_import_changes_only_that_bank(tmp_path):
    import refresh
    c = db.connect(tmp_path / "i.db")
    row = dict(provider="X", category="bank_savings", shariah=0, tax_key="bank_profit")
    db.merge_source(c, "options", "banks", [dict(row, id="bank_bahl:a", name="A Savings", rate=9.5),
                                            dict(row, id="bank_hbl:old", name="Old HBL", rate=11.0)], drop_seed=True)
    f = tmp_path / "hbl.txt"
    f.write_text(HBL_TEXT * 20)  # long enough to look like a real file
    rep = refresh.run(["banks"], con=c, quiet=True, bank_file=("hbl", str(f)))
    assert rep[0]["ok"] and rep[0]["fresh"] >= 2
    ids = {r[0]: r[1] for r in c.execute("SELECT id, stale FROM options")}
    assert ids["bank_bahl:a"] == 0                      # other banks untouched
    assert "bank_hbl:old" not in ids                     # HBL's list replaced by the imported sheet
    notes = c.execute("SELECT notes FROM options WHERE id LIKE 'bank_hbl:%' LIMIT 1").fetchone()[0]
    assert "Imported by hand" in notes
    with pytest.raises(Exception):
        __import__("amanat.scrapers.banks", fromlist=["x"]).from_file("nobank", str(f))


# ---------------- real sheets (text extracted from the files the banks published, Nov 2026) ----------------
from pathlib import Path
REAL = Path(__file__).parent / "fixtures" / "banks"


def _real(key):
    bank = next(b for b in banks.BANKS if b["key"] == key)
    return {r["name"]: r for r in banks.parse_sheet((REAL / f"{key}.txt").read_text(), bank, "u")}


@pytest.mark.parametrize("key,name,rate", [
    ("ubl", "UBL Savings Account (balance up to Rs 10 million)", 10.50),           # individual column, MDR tier
    ("ubl", "UBL Mahana Aamdani Term Deposit (1 year)", 9.50),                     # name printed over two lines
    ("ubl", "UBL Certificate of Deposit, profit at maturity (10 years)", 7.31),    # effective, not 5.50% simple
    ("ubl", "UBL Certificate of Deposit, monthly profit (1 year)", 9.50),
    ("mcb", "PLS Savings Account", 10.50),                                         # newest period, serial number gone
    ("mcb", "MCB Term Deposit (Rs 100,000 to 499,999) (12 Months, profit at maturity)", 7.66),  # 3-decimal rates
    ("nbp", "NBP Asaan Savings Account (MDR)", 10.00),
    ("nbp", "PLS TDR (3 years)", 8.65),                                             # "Three years"
    ("nbp", "NBP Plus Term Deposit Certificate (profit at maturity) (10 Year)", 7.49),  # effective annual rate
    ("alfalah", "Alfalah Kifayat Account (5 Mn - 10 Mn)", 10.80),                  # right half of the page
    ("alfalah", "Alfalah Term Deposit (profit at maturity) (1 Year)", 11.25),
    ("alfalah", "Alfalah Mahana Amdan (1 Year)", 10.95),
    ("alfalah", "Alfalah Weekly Profit Term Deposit (1 Year)", 10.95),
    ("js", "JS Savings Accounts (PLS, Asaan, Her, digital) (Up to Rs 10 million)", 10.00),
    ("js", "JS Term Deposit 1 Year (profit at maturity)", 10.45),
    ("soneri", "Soneri Term Deposit (profit at maturity) (1 Year)", 10.75),
    ("soneri", "Soneri Monthly Munafa Account (1 Year)", 10.75),
    ("bok", "1 Year TDR", 6.50),
    ("bahl_islamic", "AL Habib Savings Deposit", 7.50),                            # newest month (Nov 2026) first
])
def test_real_sheets(key, name, rate):
    rows = _real(key)
    assert name in rows, sorted(rows)[:15]
    assert rows[name]["rate"] == rate


def test_real_sheets_leave_out_the_wrong_rows():
    names = " | ".join(n for k in ("ubl", "mcb", "nbp", "alfalah", "js", "soneri", "bok") for n in _real(k))
    for bad in ("Institutional", "Roshan", "Remittance", "Non-MDR", "Checking", "Negotiated", "Floating Term",
                "LOCAL CURRENCY", "Deposit Accounts (", "None (", "USD", "Sarmaya"):
        assert bad not in names, bad
    mcb = _real("mcb")
    assert not any("Semi" in n or "Quarterly" in n for n in mcb)    # MCB: maturity and monthly payouts only
    assert _real("ubl")["UBL Savings Account (balance up to Rs 10 million)"]["as_of"] == "2026-11-01"
    assert _real("bok")["1 Year TDR"]["as_of"] == "2026-05-01"        # an old sheet says so
