// FILE: frontend/lib/extract/schema.ts | THE DOCUMENTS SAHARA READS AND THE FIELDS OF EACH
// Mirrors training/documents/gen/registry.py (the training data); keep the two in step.

export const DOC_TYPES = [
  'salary_certificate', 'bank_tax_certificate', 'bank_statement', 'wht_certificate', 'dividend_certificate',
  'tax_payment_receipt', 'invoice', 'electricity_bill', 'phone_bill', 'token_tax_receipt', 'donation_receipt',
  'insurance_certificate', 'wealth_statement', 'rent_agreement', 'property_deed', 'other',
] as const;
export type DocType = (typeof DOC_TYPES)[number];

export const DOC_NAMES: Record<DocType, string> = {
  salary_certificate: 'Salary certificate',
  bank_tax_certificate: 'Bank tax certificate (profit and tax u/s 151)',
  bank_statement: 'Bank statement',
  wht_certificate: 'Withholding tax certificate (u/s 153)',
  dividend_certificate: 'Dividend / National Savings certificate',
  tax_payment_receipt: 'Tax payment receipt (CPR / PSID)',
  invoice: 'Sales tax invoice',
  electricity_bill: 'Electricity bill',
  phone_bill: 'Phone / internet bill',
  token_tax_receipt: 'Vehicle token tax receipt',
  donation_receipt: 'Donation receipt',
  insurance_certificate: 'Insurance / pension certificate',
  wealth_statement: "Last year's wealth statement",
  rent_agreement: 'Rent agreement',
  property_deed: 'Property deed',
  other: 'Not a tax document',
};

/** The 24 fields the tagger marks (same order as training/documents/gen/common.py LABELS). */
export const LABELS = [
  'ISSUER', 'ISSUER_NTN', 'BUYER', 'BUYER_NTN', 'STRN', 'PERIOD', 'DATE', 'SECTION', 'ACCOUNT', 'REF', 'TAX_YEAR',
  'GROSS', 'BASIC', 'MEDICAL', 'TAX', 'PROFIT', 'ZAKAT', 'OPENING', 'CLOSING', 'AMOUNT', 'VALUE_EXCL', 'SALES_TAX',
  'TOTAL', 'NET_ASSETS',
] as const;
export type Label = (typeof LABELS)[number];

export const AMOUNT_LABELS = new Set<Label>(['GROSS', 'BASIC', 'MEDICAL', 'TAX', 'PROFIT', 'ZAKAT', 'OPENING', 'CLOSING',
  'AMOUNT', 'VALUE_EXCL', 'SALES_TAX', 'TOTAL', 'NET_ASSETS']);

/** What each field means on each kind of document (the name shown to the user). Types not listed have no fields. */
export const FIELDS: Partial<Record<DocType, Partial<Record<Label, string>>>> = {
  salary_certificate: { ISSUER: 'Employer', ISSUER_NTN: 'Employer NTN', PERIOD: 'Period', GROSS: 'Gross salary',
    BASIC: 'Basic salary', MEDICAL: 'Medical allowance', TAX: 'Tax deducted' },
  bank_tax_certificate: { ISSUER: 'Bank', PROFIT: 'Profit paid', TAX: 'Tax deducted on profit', ZAKAT: 'Zakat deducted' },
  bank_statement: { ISSUER: 'Bank', ACCOUNT: 'Account / IBAN', PERIOD: 'Statement period', OPENING: 'Opening balance',
    CLOSING: 'Closing balance' },
  wht_certificate: { ISSUER: 'Withholding agent', ISSUER_NTN: "Agent's NTN", SECTION: 'Section', AMOUNT: 'Gross amount',
    TAX: 'Tax deducted', PERIOD: 'Period', DATE: 'Payment date' },
  dividend_certificate: { ISSUER: 'Paid by', AMOUNT: 'Gross dividend / profit', TAX: 'Tax deducted', ZAKAT: 'Zakat',
    DATE: 'Payment date', PERIOD: 'Period' },
  tax_payment_receipt: { SECTION: 'Section', TAX: 'Tax paid', DATE: 'Payment date', REF: 'CPR / PSID no.', AMOUNT: 'Value taxed' },
  invoice: { ISSUER: 'Seller', ISSUER_NTN: 'Seller NTN', STRN: 'Seller STRN', BUYER: 'Buyer', BUYER_NTN: 'Buyer NTN',
    DATE: 'Invoice date', VALUE_EXCL: 'Value excl. sales tax', SALES_TAX: 'Sales tax', TOTAL: 'Total' },
  electricity_bill: { ISSUER: 'Company', REF: 'Reference no.', PERIOD: 'Bill month', AMOUNT: 'Bill amount', TAX: 'Income tax' },
  phone_bill: { ISSUER: 'Company', REF: 'Number / account', PERIOD: 'Bill period', AMOUNT: 'Bill amount', TAX: 'Advance income tax' },
  token_tax_receipt: { ISSUER: 'Excise office', REF: 'Vehicle registration no.', DATE: 'Payment date', TAX: 'Income tax u/s 234',
    AMOUNT: 'Total paid' },
  donation_receipt: { ISSUER: 'Organisation', ISSUER_NTN: 'Organisation NTN', AMOUNT: 'Donation', DATE: 'Date', PERIOD: 'Period' },
  insurance_certificate: { ISSUER: 'Insurer / fund', REF: 'Policy no.', AMOUNT: 'Premium / contribution paid', PERIOD: 'Period',
    DATE: 'Date' },
  wealth_statement: { TAX_YEAR: 'Tax year', NET_ASSETS: 'Net assets' },
};
