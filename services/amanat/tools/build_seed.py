"""Builds data/seed.json: the snapshot Claude collected on 6 Dec 2026 from the web
(news reports of the CDNS notification, SBP's indicator snapshot, MUFAP-based fund
tables on finhisaab.com, bank rate sheets, CDA's list page).

Seed rows load only when a source has no data yet, and are marked stale, so the app
always shows them as a snapshot. The first successful `python refresh.py` replaces
them with official data."""
import json
from pathlib import Path

from amanat.scrapers.base import slug
from amanat.scrapers.property import split_name_location

SNAP = "2026-12-06"
BLOOM = "https://bloompakistan.com/?p=191993"
NOTE_CDNS = "Snapshot from a news report of the CDNS notification; replaced by CDNS's own file on refresh."

def cdns(id_, name, rate, tenure, payout, tax, as_of, cat="nss", kind="fixed", **kw):
    return dict(id=f"cdns:{id_}", source="cdns", provider="National Savings (CDNS)", name=name, category=cat,
                shariah=int(cat == "nss_islamic"), rate=rate, rate_kind=kind, tenure_months=tenure, payout=payout,
                tax_key=tax, source_url=BLOOM, as_of=as_of, notes=kw.pop("notes", NOTE_CDNS), **kw)

options = [
    cdns("dsc", "Defence Savings Certificate", 12.16, 120, "at maturity (profit compounds)", "nss_profit", "2026-10-21",
         kind="annualised_10y", min_amount=500, eligibility="Any Pakistani",
         schedule=json.dumps([10, 21, 34, 49, 67, 88, 113, 142, 176, 215]),
         notes="Profit compounds; Rs 100 grows by 215% over 10 years (about 12.16% a year if held to maturity). "
               "Encashing early pays much less (year 1: 10%). " + NOTE_CDNS),
    cdns("ssc", "Special Savings Certificate", 11.97, 36, "six-monthly", "nss_profit", "2026-11-18", min_amount=500,
         eligibility="Any Pakistani",
         notes="Six-monthly profits at 11.8% for payments 1-5 and 12.8% for the last one; 11.97% is the average over 3 years. " + NOTE_CDNS),
    cdns("ric", "Regular Income Certificate", 12.12, 60, "monthly", "nss_profit", "2026-10-21", min_amount=50000,
         eligibility="Any Pakistani"),
    cdns("bsc", "Behbood Savings Certificate", 12.96, 120, "monthly", "nss_bsc_pba", "2026-10-21", min_amount=5000,
         max_amount=7_500_000, eligibility="Widows, senior citizens (60+), and persons with disabilities"),
    cdns("pba", "Pensioners' Benefit Account", 12.96, 120, "monthly", "nss_bsc_pba", "2026-10-21", min_amount=10000,
         eligibility="Retired government / armed forces / semi-government pensioners"),
    cdns("sfwa", "Shuhada Family Welfare Account", 12.96, 120, "monthly", "nss_sfwa", "2026-10-21",
         eligibility="Families of shuhada (martyrs)"),
    cdns("stsc-3m", "Short Term Savings Certificate (3 months)", 11.56, 3, "at maturity", "nss_profit", "2026-11-18",
         min_amount=10000, eligibility="Any Pakistani"),
    cdns("stsc-6m", "Short Term Savings Certificate (6 months)", 11.90, 6, "at maturity", "nss_profit", "2026-11-18",
         min_amount=10000, eligibility="Any Pakistani"),
    cdns("stsc-12m", "Short Term Savings Certificate (1 year)", 12.14, 12, "at maturity", "nss_profit", "2026-11-18",
         min_amount=10000, eligibility="Any Pakistani"),
    cdns("sa", "National Savings Account", 10.50, 0, "credited yearly on 30 June (lowest monthly balance)", "nss_profit",
         "2026-11-18", min_amount=100, eligibility="Any Pakistani"),
    cdns("sisa", "Sarwa Islamic Savings Account", 12.04, 0, "monthly", "nss_profit", "2026-11-18", cat="nss_islamic",
         kind="expected", min_amount=10000, eligibility="Any Pakistani"),
    cdns("sita-12m", "Sarwa Islamic Term Account (1 year)", 12.04, 12, "at maturity", "nss_profit", "2026-11-18",
         cat="nss_islamic", kind="expected", min_amount=10000, eligibility="Any Pakistani"),
    cdns("sita-36m", "Sarwa Islamic Term Account (3 years)", 11.98, 36, "six-monthly", "nss_profit", "2026-11-18",
         cat="nss_islamic", kind="expected", min_amount=10000, eligibility="Any Pakistani"),
    cdns("sita-60m", "Sarwa Islamic Term Account (5 years)", 12.12, 60, "monthly", "nss_profit", "2026-10-21",
         cat="nss_islamic", kind="expected", min_amount=10000, eligibility="Any Pakistani"),
]

FIN = "https://finhisaab.com/mutual-funds/best/"
NOTE_FIN = "Snapshot of MUFAP data via finhisaab.com; replaced by MUFAP's own table on refresh."

def fund(name, amc, cat, shariah, r1y, tax, page, as_of, extra=""):
    return dict(id=f"mufap:{slug(name)}", source="mufap", provider=amc, name=name, category=cat, shariah=shariah,
                rate=r1y, rate_kind="trailing_1y", tenure_months=0 if not cat.startswith("vps") else None,
                payout="reinvested / on redemption", tax_key=tax, source_url=FIN + page, as_of=as_of,
                notes=(extra + " " + NOTE_FIN).strip())

mm = [("Alfalah Money Market Fund - II", "Alfalah Asset Management", 0, 11.45, "30-day 11.44%, FYTD 11.30%"),
      ("JS Money Market Fund", "JS Investments", 0, 11.33, "30-day 12.42%, FYTD 11.65%"),
      ("Alfalah Cash Fund - II", "Alfalah Asset Management", 0, 11.19, "30-day 12.00%, FYTD 11.53%"),
      ("UBL Liquidity Fund", "UBL Fund Managers", 0, 11.17, "30-day 11.86%, FYTD 11.25%"),
      ("AKD Cash Fund", "AKD Investment Management", 0, 11.16, "30-day 11.65%, FYTD 11.09%"),
      ("NIT Money Market Fund", "National Investment Trust", 0, 11.11, "30-day 11.70%, FYTD 11.21%"),
      ("AWT Islamic Money Market Fund", "AWT Investments", 1, 11.29, "30-day 11.29%, FYTD 11.35%"),
      ("Atlas Islamic Money Market Fund", "Atlas Asset Management", 1, 11.18, "30-day 11.77%, FYTD 11.16%"),
      ("Pak Qatar Cash Plan", "Pak-Qatar Asset Management", 1, 11.14, "30-day 11.88%, FYTD 11.28%"),
      ("NBP Islamic Money Market Fund", "NBP Fund Management", 1, 11.00, "30-day 11.39%, FYTD 11.14%"),
      ("Al Ameen Islamic Cash Plan I", "UBL Fund Managers", 1, 10.94, "30-day 11.15%, FYTD 10.83%")]
options += [fund(n, a, "mf_money_market", s, r, "mf_debt", "money-market-funds", "2026-12-04", e) for n, a, s, r, e in mm]

inc = [("Pakistan Income Fund", "MCB Investment Management", 0, 17.59),
       ("NIT - Income Fund", "National Investment Trust", 0, 16.08),
       ("HBL Islamic Income Fund", "HBL Asset Management", 1, 10.91),
       ("Al Ameen Islamic Income Fund", "UBL Fund Managers", 1, 10.67),
       ("AWT Islamic Income Fund", "AWT Investments", 1, 10.53)]
options += [fund(n, a, "mf_income", s, r, "mf_debt", "income-funds", "2026-12-04") for n, a, s, r in inc]

eq = [("MCB Pakistan Stock Market Fund", "MCB Investment Management", 0, 9.39),
      ("Atlas Stock Market Fund", "Atlas Asset Management", 0, 3.20),
      ("AL Habib Stock Fund", "AL Habib Asset Management", 0, 2.09),
      ("UBL Stock Advantage Fund", "UBL Fund Managers", 0, 0.42),
      ("Alhamra Islamic Stock Fund", "MCB Investment Management", 1, 4.22),
      ("Al Ameen Shariah Stock Fund", "UBL Fund Managers", 1, 1.05),
      ("NBP Islamic Stock Fund", "NBP Fund Management", 1, 0.87),
      ("Al Meezan Mutual Fund", "Al Meezan Investment Management", 1, -0.66)]
options += [fund(n, a, "mf_equity", s, r, "mf_equity", "equity-funds", "2026-12-03") for n, a, s, r in eq]

vps = [("ABL Pension Fund - Money Market", "ABL Asset Management", "vps_money_market", 0, 10.95),
       ("Atlas Pension Fund - Money Market", "Atlas Asset Management", "vps_money_market", 0, 10.92),
       ("AWT Islamic Pension Fund - Money Market", "AWT Investments", "vps_money_market", 1, 11.25),
       ("NIT Islamic Pension Fund - Money Market", "National Investment Trust", "vps_money_market", 1, 10.76),
       ("ABL Pension Fund - Debt", "ABL Asset Management", "vps_debt", 0, 11.94),
       ("Atlas Pension Fund - Debt", "Atlas Asset Management", "vps_debt", 0, 10.95),
       ("AWT Islamic Pension Fund - Debt", "AWT Investments", "vps_debt", 1, 11.61),
       ("Atlas Pension Islamic Fund - Debt", "Atlas Asset Management", "vps_debt", 1, 10.74),
       ("HBL Pension Fund - Equity", "HBL Asset Management", "vps_equity", 0, 18.73),
       ("Pakistan Pension Fund - Equity", "MCB Investment Management", "vps_equity", 0, 8.93),
       ("HBL Islamic Pension Fund - Equity", "HBL Asset Management", "vps_equity", 1, 10.94),
       ("Alhamra Islamic Pension Fund - Equity", "MCB Investment Management", "vps_equity", 1, 5.28)]
options += [fund(n, a, c, s, r, "vps", "pension-funds", "2026-12-03") for n, a, c, s, r in vps]

options += [
    dict(id="bank_hbl:pls-savings-chequing-account", source="banks", provider="HBL", name="PLS Savings Chequing Account",
         category="bank_savings", shariah=0, rate=10.25, rate_kind="fixed", tenure_months=0, tax_key="bank_profit",
         notes="10.00% simple / 10.25% effective, rate sheet for 1 Jul - 30 Sep 2026; SBP raised the policy rate on 27 Oct, so check the current sheet.",
         source_url="https://www.hbl.com/assets/documents/Indicative_and_Annualized_Rates_on_Deposits_w.e_.f_._01_.07.2026_to_30_.09.2026_-_Rate_Sheet_.pdf",
         as_of="2026-07-01"),
    dict(id="bank_habibmetro:habib-metro-rozana-munafa-savings-account", source="banks", provider="HabibMetro",
         name="HABIB METRO Rozana Munafa Savings Account", category="bank_savings", shariah=0, rate=10.00,
         rate_kind="fixed", tenure_months=0, tax_key="bank_profit", payout="monthly",
         notes="Rate sheet effective 1 Sep 2026 (for balances up to Rs 10 million).",
         source_url="https://www.habibmetro.com/habibmetro/2026/09/Profit-Rate-Sheet-Website-01.09.2026.pdf",
         as_of="2026-09-01"),
]

SIR = "https://www.sbp.org.pk/Ecodata/sir.pdf"
benchmarks = [
    dict(id="sbp:policy_rate", source="sbp", key="policy_rate", label="SBP policy rate", value=12.00, unit="% p.a.",
         source_url=SIR, as_of="2026-10-27"),
    dict(id="sbp:repo_ceiling", source="sbp", key="repo_ceiling", label="SBP overnight reverse repo (ceiling)",
         value=13.00, unit="% p.a.", source_url=SIR, as_of="2026-10-27"),
    dict(id="sbp:repo_floor", source="sbp", key="repo_floor", label="SBP overnight repo (floor)", value=11.00,
         unit="% p.a.", source_url=SIR, as_of="2026-10-27"),
]
for key, label, val, n, page, d in [
        ("median_mf_money_market", "Median 1-year return, money market funds", 10.61, 67, "money-market-funds", "2026-12-04"),
        ("median_mf_income", "Median 1-year return, income funds", 9.75, None, "income-funds", "2026-12-04"),
        ("median_mf_equity", "Median 1-year return, equity funds", 0.36, None, "equity-funds", "2026-12-03"),
        ("median_vps_money_market", "Median 1-year return, VPS money market sub-funds", 10.32, 27, "pension-funds", "2026-12-03"),
        ("median_vps_equity", "Median 1-year return, VPS equity sub-funds", 2.38, 27, "pension-funds", "2026-12-03")]:
    benchmarks.append(dict(id=f"mufap:{key}", source="mufap", key=key, label=label + (f" ({n} funds)" if n else ""),
                           value=val, unit="%", source_url=FIN + page, as_of=d))

CDA_URL = "https://cda.gov.pk/illegal-housing-schemes"
CDA = {
 "Zone I": "Abdullah Town, H-17; Ammar Town, H-17; Buraq Valley, H-17; Capital Hills Residencia, D-14; Chinnar Town, H-17; Civic Center, H-17; Fazal-e-Rabbi, H-17; Green Valley, D-14; Gulshan-e-Taleem, H-15; Jhangi Sayedaan Homes, H-15; Karam Elahi Town, H-13; Margalla View Valley, D-14; Paradise Valley, D-14; Peral Orchard, H-17; Qamar Garden, H-15; Sher Zaman Garden, H-17; Shifa International Housing Society, H-17; Talha Farms, H-17; Tayyab Garden, H-15; Zammar Valley, H-17",
 "Zone II": "Faisal Margalla City, A-17; Islamabad Farming Scheme, D-17; Khayaban-e-Kashmir-I (Extension), Sector G-15; Margalla North Housing Scheme, C-17; Ministry of Interior Employees Housing Scheme (Extension), Sector G-16; Smart Vilas Housing Scheme, D-17; Top View Housing Scheme, D-17",
 "Zone III": "786 Residentia; Al-Rayan Residency, Shah Allah Ditta; Ali Town; Arcadia City, Murree Road; Aryan Enclave Korang Road, Banni Gala; Babar Enclave; Bani Gala Hill View Road, Bani Galla; Bani Gala Hills; Green Hills; Green Meadows (North Ridge), Shah Allah Ditta; Karsaz Villas, Shah Allah Ditta; Lake View Lane, Bani Gala; Major Makhdoom Society, Shah Allah Ditta; Mid Margalla, Shah Allah Ditta; OGDCL Town, Chattar; Yar Muhammad Society, Banni Gala",
 "Zone IV": "Abdullah Garden, Kurri Road; Abu Bakar Town, adjacent to Ghouri Town; Adil Valley/Farms, Simly Dam Road; Al Mustafa Valley, Murree Road; Al-Amin Garden, Karor/Lehtrar Road; Al-Huda Town, Lehtrar Road; Al-Rehman City View, Lehtrar Road; Al-Syed Avenue, Park Road; Ali Model Town; Ameen Town; Ameer Khan Enclave; Arslan Town, Lehtrar Road; Asian Ranches Villas, Lehtrar/Simly Dam Link Road; Babar Enclave, Jinnah Avenue Mohra Noor; Badar Farms, Simly Dam Road; Bahria Enclave (Extension), Zone-4; Bahria Enclave Farm Housing Scheme (Extension), Zone-4; Belgium Town, Murree Road; Bhara Kahu Enclave, Murree Road; Bilal Town, Khanna Chowk; Blue Enclave, Lehtrar Simly Dam Link Road; Canterbury Enclave, Park Road; Capital Gardens, Lehtrar Road; Capital Hills, Lehtrar Road; Chaman zar Hill, Barakahu Murree Road; City View Near Nilore; Country Farms, Simly Dam Road; Dhanyal Town, Hurno Thanda Pani; Doctors Enclave, Park Road; Dream Land City, Lehtrar Road; Federal Town, Lehtrar Road; Friends Enter Prizes, Pind Bagwal; Ghaznavi Homes; Ghouri Gardens, Lehtrar Road; Ghouri Towns (ALL Phases); Green Avenue-2 Housing Schemes, Kurri Road; Green Avenue, Park Road; Green Fields/Lands, Simly Dam Road; Green Hills, Simly Dam Road; Green Homes, Karor Road; Green Residencia, Lehtrar Road; Green Valley (1&2), Simly Dam Road; Green Valley, Karor Road; Gulberg Town (1&2), Lehtrar Road; Gulf Residencia-2 (Baqar Shah), Lehtrar Road; Gulf Residencia, Lehtrar Road; Gulf Residencia, Phase-2, Lehtrar Road; Hill View Houses, Simly Dam Road; Ideal Residencia, adjacent to Park Enclave-I; Iqbal Town, Islamabad Expressway; Islamabad Green Paradise, Koral Road; Islamabad Green Paradise, rear side of Ghouri Town; Islamabad Saif Garden, Kirpa/Lehtrar Road; Islamabad Villas, rear side of Park Enclave; Ittefaq Town, Old Kirpa Road; Japan Valley, Kahuta/Lehtrar Link; Kashmir Gardens (Extension), Zone-4; Kiani Town, Kirpa Road, Off Lehtrar Road; Kohsar Enclave, Simly Dam Road; Koral Town; Korang Valley, Barakahu Murree Road; Madina Enclave, Mouza Tumair/Lehtrar Road; Madina Enclave Phase-I, Lehtrar-Simly Dam Link Road; Madina Town, Khanna Dak/Islamabad Expressway",
 "Zone V": "Bahria Garden City (Extension), Zone-5; Bahria Phase-1,2,3,5&6 (Extension), Zone-5; Bahria Phases 3-E&4 (Extension), Zone-5; Bahria Safari Villas-II Housing Scheme; Jinnah Garden-I (Extension), Zone-5; KRL EHS, Kallar Sayedaan Road [Partial]; National Police Foundation, O-9; Naval Anchorage (Extension), Zone-5; Pak PWD Employees Housing Scheme; Pakistan Town, Phase-II; Rawat Enclave, Kallar Sayedaan Road; Shakil Satti, Tanveer Khokhar Town, Japan Road; Soan Gardens Housing Scheme (Extension), Zone-5",
}
schemes = []
for zone, blob in CDA.items():
    for item in blob.split("; "):
        name, loc = split_name_location(item)
        schemes.append(dict(id=f"cda:{slug(name + ' ' + (loc or ''))}", source="property", authority="CDA",
                            city="Islamabad", kind="housing", name=name, location=", ".join(x for x in [loc, zone] if x),
                            status="illegal", source_url=CDA_URL))

seed = dict(snapshot_taken=SNAP,
            note="Partial CDA list (120 of 165 schemes; the rest load on refresh). Fund rows are the top funds only; "
                 "category medians are in benchmarks.",
            options=options, benchmarks=benchmarks, schemes=schemes)
out = Path(__file__).resolve().parent.parent / "data" / "seed.json"
out.write_text(json.dumps(seed, indent=1, ensure_ascii=False), encoding="utf-8")
print(f"seed: {len(options)} options, {len(benchmarks)} benchmarks, {len(schemes)} schemes -> {out}")
