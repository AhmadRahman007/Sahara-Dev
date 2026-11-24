"""Every document type SAHARA reads: (doc_type, layouts, test layouts, val layouts) and the fields each one has."""
from __future__ import annotations

from . import bank_tax, bills, compose, cpr, dividend, invoice, other, receipts, salary, statement, wht


def _m(mod):
    return (mod.DOC_TYPE, mod.LAYOUTS, mod.TEST, mod.VAL)


TYPES = [
    _m(salary), _m(bank_tax), _m(statement), _m(wht), _m(dividend), _m(cpr), _m(invoice),
    bills.ELECTRICITY, bills.PHONE, bills.TOKEN, receipts.DONATION, receipts.INSURANCE, receipts.WEALTH,
    other.RENT, other.DEED, other.OTHER,
]

# Every type with fields also trains on documents composed from its fields in random layouts (gen/compose.py).
TYPES = [(t, layouts + ([compose.LAYOUTS[t]] if t in compose.LAYOUTS else []), test, val) for t, layouts, test, val in TYPES]

DOC_TYPES = [t[0] for t in TYPES]

# What each label means for each document type (the field the app fills). Types not listed have no fields.
FIELDS = {
    "salary_certificate": {"ISSUER": "employer", "ISSUER_NTN": "employer NTN", "PERIOD": "period", "GROSS": "gross salary",
                           "BASIC": "basic salary", "MEDICAL": "medical allowance", "TAX": "tax deducted"},
    "bank_tax_certificate": {"ISSUER": "bank", "PROFIT": "profit paid", "TAX": "tax deducted on profit", "ZAKAT": "zakat deducted"},
    "bank_statement": {"ISSUER": "bank", "ACCOUNT": "account / IBAN", "PERIOD": "statement period",
                       "OPENING": "opening balance", "CLOSING": "closing balance"},
    "wht_certificate": {"ISSUER": "withholding agent", "ISSUER_NTN": "agent's NTN", "SECTION": "section", "AMOUNT": "gross amount",
                        "TAX": "tax deducted", "PERIOD": "period", "DATE": "payment date"},
    "dividend_certificate": {"ISSUER": "paid by", "AMOUNT": "gross dividend / profit", "TAX": "tax deducted", "ZAKAT": "zakat",
                             "DATE": "payment date", "PERIOD": "period"},
    "tax_payment_receipt": {"SECTION": "section", "TAX": "tax paid", "DATE": "payment date", "REF": "CPR / PSID no.",
                            "AMOUNT": "value taxed"},
    "invoice": {"ISSUER": "seller", "ISSUER_NTN": "seller NTN", "STRN": "seller STRN", "BUYER": "buyer", "BUYER_NTN": "buyer NTN",
                "DATE": "invoice date", "VALUE_EXCL": "value excl. sales tax", "SALES_TAX": "sales tax", "TOTAL": "total"},
    "electricity_bill": {"ISSUER": "company", "REF": "reference no.", "PERIOD": "bill month", "AMOUNT": "bill amount",
                         "TAX": "income tax"},
    "phone_bill": {"ISSUER": "company", "REF": "number / account", "PERIOD": "bill period", "AMOUNT": "bill amount",
                   "TAX": "advance income tax"},
    "token_tax_receipt": {"ISSUER": "excise office", "REF": "vehicle registration no.", "DATE": "payment date",
                          "TAX": "income tax u/s 234", "AMOUNT": "total paid"},
    "donation_receipt": {"ISSUER": "organisation", "ISSUER_NTN": "organisation NTN", "AMOUNT": "donation", "DATE": "date",
                         "PERIOD": "period"},
    "insurance_certificate": {"ISSUER": "insurer / fund", "REF": "policy no.", "AMOUNT": "premium / contribution paid",
                              "PERIOD": "period", "DATE": "date"},
    "wealth_statement": {"TAX_YEAR": "tax year", "NET_ASSETS": "net assets"},
}
