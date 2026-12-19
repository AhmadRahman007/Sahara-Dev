// What the board asks for, section by section.
//
// Every field path is a path in the tax-Calculations form (TaxForm in tax-Calculations/form.py), so
// the board's draft is sent to the backend as it is. A section is shown only when the user answered
// "yes" to its question in the chat (or always, for salary, bills and the wealth statement).
// Keep in step with tax-Calculations/form.py.

export type Obj = Record<string, unknown>;
export type Answers = Record<string, boolean | undefined>;

/** Documents SAHARA's reader can read onto the board (readDoc.ts). */
export type Reader = "salary-certificate" | "bank-statement" | "bank-tax-certificate" | "electricity-bill" | "token-tax-receipt" | "telecom-certificate";

/** Something the return service says is missing or wrong, on a form field ("employers.0.tax_deducted"). */
export interface Issue {
  field: string;
  message: string;
}

export interface Option {
  value: string | number;
  label: string;
}

export interface FieldSpec {
  key: string;
  label: string;
  kind: "amount" | "int" | "text" | "yesno" | "choice";
  hint?: string;
  options?: Option[];
  /** Not required by the checks (left empty = 0 / not used). */
  optional?: boolean;
  /** Shown only when this returns true (item = the object the field belongs to). */
  when?: (item: Obj) => boolean;
  /** Wide field (takes the full row). */
  wide?: boolean;
  /** An amount that may be below zero (net assets when debts were more than assets). */
  signed?: boolean;
  /** Required only when this returns true for the user's answers (overrides `optional`). */
  requiredWhen?: (answers: Answers) => boolean;
}

export interface GroupBlock {
  type: "group";
  /** Path of the object the fields belong to ("" = the top of the form). */
  path: string;
  title?: string;
  note?: string;
  fields: FieldSpec[];
  /** A checkbox that switches the group on and off: on = the value at `toggle.path` exists. */
  toggle?: { path: string; label: string; empty: unknown };
  when?: (draft: Obj) => boolean;
}

export interface ListBlock {
  type: "list";
  path: string;
  itemName: string;
  addLabel: string;
  fields: FieldSpec[];
  /** At least this many items are needed. */
  min?: (draft: Obj, answers: Answers) => number;
  /** Most items allowed. */
  max?: (answers: Answers) => number;
  newItem?: () => Obj;
  /** Each item can be filled by reading this document. */
  reader?: Reader;
  when?: (draft: Obj) => boolean;
  title?: string;
  empty?: string;
}

export interface ActionBlock {
  type: "action";
  id: "assets-from-answers" | "bank-statement" | "bank-tax-certificate" | "nisaab" | "telecom-certificate";
}

export type Block = GroupBlock | ListBlock | ActionBlock;

export interface DocSpec {
  name: string;
  why: string;
  /** SAHARA's reader can read it (upload button), otherwise the user types figures from it. */
  reader?: Reader;
}

export interface SectionSpec {
  id: string;
  title: string;
  intro: string;
  /** Issue paths from the backend that belong to this section. */
  prefixes: string[];
  docs: DocSpec[];
  blocks: Block[];
  show: (answers: Answers) => boolean;
}

// ─────────────────────────────── helpers ───────────────────────────────
const yes = (key: string) => (a: Answers) => a[key] === true;
const always = () => true;
const is = (key: string, ...values: unknown[]) => (o: Obj) => values.includes(o[key]);

const OWNED_BOUGHT_SOLD: Option[] = [
  { value: "owned", label: "Owned before July 2025" },
  { value: "bought", label: "Bought this year" },
  { value: "sold", label: "Sold this year" },
];

export const ASSET_HEADS: Option[] = [
  { value: "cash", label: "Cash / bank account" },
  { value: "property", label: "Property" },
  { value: "motor_vehicle", label: "Motor vehicle" },
  { value: "precious_possession", label: "Gold / jewellery" },
  { value: "investment", label: "Investment (shares, funds, certificates, prize bonds, loans given)" },
  { value: "household_effects", label: "Household effects" },
  { value: "personal_items", label: "Personal items" },
  { value: "equipment", label: "Equipment" },
  { value: "animal", label: "Animal" },
  { value: "in_others_name", label: "In spouse's / children's name" },
  { value: "other", label: "Any other asset" },
];

export const LIABILITY_HEADS: Option[] = [
  { value: "loan", label: "Loan / borrowing" },
  { value: "mortgage", label: "Mortgage" },
  { value: "payable", label: "Credit card / payable" },
  { value: "advance_received", label: "Advance received" },
];

/** IRIS personal-expense heads (tax-Calculations/wealth.py EXPENSE_HEADS) + family contribution. */
export const EXPENSE_FIELDS: FieldSpec[] = [
  { key: "rent", label: "Rent", kind: "amount" },
  { key: "rates_taxes", label: "Rates, taxes, charges, cess", kind: "amount" },
  { key: "vehicle", label: "Vehicle running and maintenance", kind: "amount", hint: "Fuel, repairs, token tax" },
  { key: "travel", label: "Travelling", kind: "amount" },
  { key: "electricity", label: "Electricity", kind: "amount" },
  { key: "water", label: "Water", kind: "amount" },
  { key: "gas", label: "Gas", kind: "amount" },
  { key: "telephone", label: "Telephone and internet", kind: "amount" },
  { key: "insurance_security", label: "Asset insurance and security", kind: "amount" },
  { key: "medical", label: "Medical", kind: "amount" },
  { key: "education", label: "Education", kind: "amount", hint: "School and university fees" },
  { key: "club", label: "Club", kind: "amount" },
  { key: "functions", label: "Functions and gatherings", kind: "amount", hint: "Weddings, Eid, parties" },
  { key: "annuity_insurance_other", label: "Life insurance, annuity", kind: "amount" },
  { key: "other", label: "Other household expenses", kind: "amount", hint: "Groceries, clothes, everything else" },
  {
    key: "family_contribution",
    label: "Paid for you by family members",
    kind: "amount",
    hint: "If you live with family and they share the costs",
  },
];

const RECEIPT_FIELDS = (gift: boolean): FieldSpec[] => [
  { key: "label", label: gift ? "From whom (for your reference)" : "Lender (for your reference)", kind: "text", optional: true, wide: true },
  { key: "amount", label: "Amount", kind: "amount" },
  ...(gift
    ? [{ key: "from_relative", label: "From a relative?", kind: "yesno", hint: "Parents, grandparents, children, siblings, uncles, aunts, cousins, spouse's family" } as FieldSpec]
    : []),
  { key: "through_bank", label: "By bank transfer, cheque or digital payment?", kind: "yesno" },
  { key: "giver_has_ntn", label: gift ? "Does the giver have an NTN?" : "Does the lender have an NTN? (yes for a bank)", kind: "yesno" },
  ...(gift ? [{ key: "cnic", label: "Giver's CNIC", kind: "text", optional: true, hint: "For IRIS; it looks the name up" } as FieldSpec] : []),
];

/** A property still owned on 30 June 2026 (the wealth statement lists it, with IRIS's property details). */
// Every property goes in IRIS's property register: one still owned, and one sold (its Capital Gain line picks it there)
const IN_REGISTER = (p: Obj) => p.state === "owned" || p.state === "bought" || p.state === "sold";

// ─────────────────────────────── the sections ───────────────────────────────
export const SECTIONS: SectionSpec[] = [
  {
    id: "salary",
    title: "Salary",
    intro: "Your annual salary certificate from each employer, for July 2025 to June 2026.",
    prefixes: ["employers"],
    docs: [{ name: "Salary certificate", why: "Gross salary, basic, medical allowance and tax deducted", reader: "salary-certificate" }],
    show: always,
    blocks: [
      {
        type: "list",
        path: "employers",
        itemName: "Employer",
        addLabel: "Add another employer",
        reader: "salary-certificate",
        min: (_d, a) => (a.changed_jobs ? 2 : 1),
        max: (a) => (a.changed_jobs ? 6 : 1),
        newItem: () => ({}),
        fields: [
          { key: "label", label: "Employer name (for your reference)", kind: "text", optional: true, wide: true },
          { key: "gross_salary", label: "Gross salary for the year", kind: "amount", hint: "Includes bonus and leave encashment" },
          { key: "basic_salary", label: "Basic salary for the year", kind: "amount" },
          { key: "medical_allowance", label: "Medical allowance for the year", kind: "amount", hint: "0 if none" },
          { key: "tax_deducted", label: "Tax deducted by employer", kind: "amount" },
          { key: "ntn", label: "Employer's NTN", kind: "text", optional: true, hint: "On the salary certificate; IRIS asks for it" },
          {
            key: "medical_reimbursed",
            label: "Does the employer also pay your medical bills?",
            kind: "yesno",
            hint: "Free treatment or reimbursement, on top of the allowance",
            when: (e) => typeof e.medical_allowance === "number" ? e.medical_allowance > 0 : !!(e.medical_allowance && (e.medical_allowance as Obj).value),
          },
        ],
      },
    ],
  },
  {
    id: "arrears",
    title: "Bonus and arrears",
    intro: "A bonus is already in your gross salary. Arrears (salary for an earlier year) can be taxed at that year's rates.",
    prefixes: ["salary_extras"],
    docs: [{ name: "Employer's arrears breakdown", why: "Which year each arrear belongs to" }],
    show: yes("bonus_or_arrears"),
    blocks: [
      {
        type: "group",
        path: "salary_extras",
        fields: [{ key: "arrears_received", label: "Was any of this year's salary for an earlier year?", kind: "yesno" }],
      },
      {
        type: "list",
        path: "salary_extras.arrears",
        itemName: "Arrear",
        addLabel: "Add an arrear",
        when: (d) => (d.salary_extras as Obj | undefined)?.arrears_received === true,
        min: () => 1,
        newItem: () => ({}),
        fields: [
          {
            key: "tax_year",
            label: "Tax year it belongs to",
            kind: "choice",
            options: [
              { value: 2025, label: "2025" },
              { value: 2024, label: "2024" },
              { value: 2023, label: "2023" },
            ],
          },
          { key: "amount", label: "Amount", kind: "amount" },
          { key: "that_year_taxable_income", label: "Your taxable income that year (without the arrears)", kind: "amount", hint: "From that year's return" },
        ],
      },
    ],
  },
  {
    id: "family",
    title: "Family",
    intro: "Parents earning under Rs 1.5 million can deduct part of their children's school fees.",
    prefixes: ["family"],
    docs: [{ name: "School fee receipts", why: "Tuition fees paid this year (with the school's NTN)" }],
    show: yes("married_or_children"),
    blocks: [
      {
        type: "group",
        path: "family",
        fields: [
          { key: "children", label: "Number of children", kind: "int" },
          {
            key: "school_fees_paid",
            label: "School tuition fees you paid this year",
            kind: "amount",
            hint: "Only one parent can claim them",
            when: (f) => typeof f.children === "number" && f.children > 0,
          },
        ],
      },
    ],
  },
  {
    id: "vehicles",
    title: "Vehicles",
    intro: "Each car or motorcycle you owned, bought or sold between July 2025 and June 2026.",
    prefixes: ["vehicles"],
    docs: [
      { name: "Registration book or transfer papers", why: "What you paid" },
      { name: "Excise challan", why: "Advance tax on registration or transfer (231B)" },
      { name: "Token tax receipt", why: "Income tax paid with token tax (234)", reader: "token-tax-receipt" },
    ],
    show: yes("vehicles"),
    blocks: [
      {
        type: "list",
        path: "vehicles",
        itemName: "Vehicle",
        addLabel: "Add a vehicle",
        reader: "token-tax-receipt",
        min: () => 1,
        newItem: () => ({}),
        fields: [
          { key: "label", label: "Make and model (for your reference)", kind: "text", optional: true, wide: true },
          {
            key: "kind",
            label: "Type",
            kind: "choice",
            options: [
              { value: "car", label: "Car" },
              { value: "motorcycle", label: "Motorcycle" },
              { value: "other", label: "Other" },
            ],
          },
          { key: "state", label: "During the year", kind: "choice", options: OWNED_BOUGHT_SOLD, wide: true },
          { key: "cost", label: "What you paid for it", kind: "amount" },
          { key: "sale_price", label: "What you sold it for", kind: "amount", when: is("state", "sold") },
          { key: "advance_tax_231b", label: "Advance tax on registration or transfer (231B)", kind: "amount", when: is("state", "bought") },
          {
            key: "token_tax_234",
            label: "Income tax paid with token tax (234)",
            kind: "amount",
            hint: "On the token tax receipt; 0 if none",
            when: (v) => v.kind === "car" && (v.state === "owned" || v.state === "bought"),
          },
          // For IRIS only: the extension fills its Motor Vehicle dialog and picks the 231B line from these
          { key: "reg_no", label: "Registration number", kind: "text", optional: true, hint: "For IRIS, e.g. LEA-1234",
            when: (v) => v.state === "owned" || v.state === "bought" || !!v.token_tax_234 },
          { key: "make", label: "Make", kind: "text", optional: true, hint: "For IRIS, e.g. Honda",
            when: (v) => v.state === "owned" || v.state === "bought" },
          { key: "model", label: "Model", kind: "text", optional: true, hint: "For IRIS, e.g. City 1.5 Aspire",
            when: (v) => v.state === "owned" || v.state === "bought" },
          { key: "engine_cc", label: "Engine size (cc)", kind: "int", optional: true, hint: "From the registration book",
            when: is("state", "bought") },
        ],
      },
    ],
  },
  {
    id: "property",
    title: "Property",
    intro: "Each plot, house or flat you owned, bought or sold between July 2025 and June 2026.",
    prefixes: ["properties"],
    docs: [
      { name: "Transfer deed or allotment letter", why: "Cost, including registry and stamp duty" },
      { name: "Tax challans", why: "Advance tax on purchase (236K) or sale (236C)" },
    ],
    show: yes("property"),
    blocks: [
      {
        type: "list",
        path: "properties",
        itemName: "Property",
        addLabel: "Add a property",
        min: () => 1,
        newItem: () => ({}),
        fields: [
          { key: "label", label: "Location (for your reference)", kind: "text", optional: true, wide: true },
          {
            key: "kind",
            label: "Type",
            kind: "choice",
            options: [
              { value: "plot", label: "Plot" },
              { value: "house", label: "House" },
              { value: "flat", label: "Flat" },
              { value: "other", label: "Other" },
            ],
          },
          { key: "state", label: "During the year", kind: "choice", options: OWNED_BOUGHT_SOLD, wide: true },
          { key: "cost", label: "What you paid, with registry and stamp duty", kind: "amount" },
          { key: "advance_tax_236k", label: "Advance tax on purchase (236K)", kind: "amount", when: is("state", "bought") },
          { key: "sale_price", label: "What you sold it for", kind: "amount", when: is("state", "sold") },
          { key: "advance_tax_236c", label: "Advance tax on sale (236C)", kind: "amount", when: is("state", "sold") },
          { key: "bought_this_year", label: "Did you also buy it after 1 July 2025?", kind: "yesno", when: is("state", "sold") },
          { key: "sold_on", label: "Date sold", kind: "text", optional: true, hint: "DD/MM/YYYY, from the transfer deed", when: is("state", "sold") },
          { key: "on_atl_at_sale", label: "Were you on the Active Taxpayers List on the date of sale?", kind: "yesno", optional: true,
            hint: "Check by SMS: ATL <CNIC> to 9966. Not on it: a property bought after 1 July 2024 is taxed at your slab rate (at least 15%). Left empty: yes if last year's return was filed on time",
            when: is("state", "sold") },
          // Date bought: sets the tax on the gain of a property sold (s.37(1A)); the rest is for IRIS's Property Information dialog
          { key: "iris_type", label: "Property type", kind: "choice", optional: true, when: IN_REGISTER, wide: true,
            options: [
              { value: "Residential Property", label: "Residential" },
              { value: "Commercial Property", label: "Commercial" },
              { value: "Agricultural Property", label: "Agricultural" },
              { value: "Industrial Property", label: "Industrial" },
            ] },
          { key: "acquired_on", label: "Date bought", kind: "text", optional: true, hint: "DD/MM/YYYY; for a sale it sets the tax on the gain", when: IN_REGISTER },
          { key: "area", label: "Land area", kind: "text", optional: true, hint: "e.g. 10", when: IN_REGISTER },
          { key: "area_unit", label: "Area unit", kind: "choice", optional: true, when: IN_REGISTER, wide: true,
            options: ["Marla", "Kanal", "Acre", "Square Foot", "Square Yard", "Square Meter"].map((u) => ({ value: u, label: u })) },
          { key: "plot_no", label: "Plot / house / flat no.", kind: "text", optional: true, when: IN_REGISTER },
          { key: "sector", label: "Sector / mohalla / block", kind: "text", optional: true, when: IN_REGISTER },
          { key: "city", label: "City", kind: "text", optional: true, when: IN_REGISTER },
          { key: "district", label: "District", kind: "text", optional: true, when: IN_REGISTER },
          { key: "province", label: "Province / territory", kind: "choice", optional: true, when: IN_REGISTER, wide: true,
            options: [
              { value: "Punjab", label: "Punjab" },
              { value: "Sindh", label: "Sindh" },
              { value: "Khyber Pakhtunkhwa", label: "KP" },
              { value: "Balochistan", label: "Balochistan" },
              { value: "ICT", label: "Islamabad (ICT)" },
              { value: "AJK", label: "AJK" },
              { value: "Gilgit Baltistan", label: "GB" },
            ] },
        ],
      },
    ],
  },
  {
    id: "other_income",
    title: "Other income",
    intro: "Tick each kind of income you had besides your salary.",
    prefixes: ["other_income"],
    docs: [
      { name: "Bank annual tax certificate", why: "Profit paid and tax deducted on it", reader: "bank-tax-certificate" },
      { name: "Tenancy agreement and tenant's tax certificate", why: "Rent received and tax deducted" },
      { name: "Savings certificate or dividend statements", why: "Profit and tax deducted" },
      { name: "NCCPL capital gains certificate or fund statement", why: "Gain on shares or fund units sold, and the tax deducted" },
    ],
    show: yes("other_income"),
    blocks: [
      { type: "action", id: "bank-tax-certificate" },
      {
        type: "group",
        path: "other_income.rent",
        toggle: { path: "other_income.rent", label: "Rent from property", empty: {} },
        fields: [
          { key: "property", label: "Which property do you rent out?", kind: "text", optional: true, wide: true, hint: "Its name as in your Property section, e.g. House F-10. IRIS asks which one the rent is for." },
          { key: "rent_received", label: "Rent received this year", kind: "amount" },
          { key: "tax_deducted_by_tenant", label: "Tax deducted by tenant", kind: "amount", hint: "0 if none" },
          { key: "property_tax", label: "Property tax paid", kind: "amount", optional: true },
          { key: "insurance", label: "Insurance on the property", kind: "amount", optional: true },
          { key: "loan_profit", label: "Profit on a loan for the property", kind: "amount", optional: true },
          { key: "admin_costs", label: "Collection and admin costs", kind: "amount", optional: true },
          { key: "other_deductions", label: "Other allowed costs", kind: "amount", optional: true },
        ],
      },
      {
        type: "group",
        path: "other_income.bank_profit",
        toggle: { path: "other_income.bank_profit", label: "Profit on bank accounts or deposits", empty: {} },
        fields: [
          { key: "amount", label: "Profit received", kind: "amount" },
          { key: "tax_deducted", label: "Tax deducted by the bank", kind: "amount" },
        ],
      },
      {
        type: "group",
        path: "other_income.savings_certificates",
        toggle: { path: "other_income.savings_certificates", label: "National savings certificates", empty: {} },
        fields: [
          { key: "amount", label: "Profit received", kind: "amount" },
          { key: "tax_deducted", label: "Tax deducted", kind: "amount" },
        ],
      },
      {
        type: "group",
        path: "other_income.dividends",
        toggle: { path: "other_income.dividends", label: "Dividends", empty: {} },
        fields: [
          { key: "amount", label: "Dividends received", kind: "amount" },
          { key: "tax_deducted", label: "Tax deducted", kind: "amount" },
        ],
      },
      {
        type: "group",
        path: "other_income.securities_sold",
        toggle: { path: "other_income.securities_sold", label: "Shares or mutual fund units sold", empty: {} },
        fields: [
          { key: "gain", label: "Capital gain", kind: "amount", hint: "From the NCCPL capital gains certificate or the fund's statement" },
          { key: "tax_deducted", label: "Tax deducted by NCCPL or the fund", kind: "amount", hint: "0 if none" },
        ],
      },
      {
        type: "group",
        path: "other_income",
        toggle: { path: "other_income.remittances", label: "Money sent by family abroad", empty: null },
        fields: [{ key: "remittances", label: "Total received from abroad", kind: "amount", hint: "Not taxed; needed for your wealth statement" }],
      },
      {
        type: "list",
        path: "other_income.capital_losses",
        itemName: "Capital loss",
        addLabel: "Add a capital loss from an earlier year",
        title: "Capital losses from earlier years (s.59: carried six years, against capital gains only)",
        newItem: () => ({}),
        fields: [
          {
            key: "tax_year",
            label: "Tax year of the loss",
            kind: "choice",
            options: [2025, 2024, 2023, 2022, 2021].map((y) => ({ value: y, label: String(y) })),
          },
          { key: "amount", label: "Loss not yet set off", kind: "amount", hint: "From last year's return: Capital Gain → Adjustments" },
        ],
      },
    ],
  },
  {
    id: "contributions",
    title: "Zakat, donations and pension",
    intro: "Zakat deducted by your bank lowers your taxable income; donations and pension contributions give a tax credit.",
    prefixes: ["contributions"],
    docs: [
      { name: "Bank Zakat certificate", why: "Zakat deducted (also on the bank tax certificate)" },
      { name: "Donation receipts", why: "Approved charities, paid by bank or cheque" },
      { name: "Pension fund certificate", why: "Voluntary pension contributions" },
    ],
    show: yes("zakat_donations_pension"),
    blocks: [
      {
        type: "group",
        path: "contributions",
        fields: [
          { key: "zakat_deducted", label: "Zakat deducted by your bank", kind: "amount", hint: "Zakat paid privately doesn't count" },
          { key: "donations", label: "Donations to approved charities", kind: "amount", hint: "Paid by bank or cheque" },
          { key: "donations_to_associate", label: "Of which, to an associate", kind: "amount", optional: true },
          { key: "vps_contribution", label: "Voluntary pension contributions", kind: "amount" },
        ],
      },
    ],
  },
  {
    id: "loans",
    title: "Loans",
    intro: "Loans you took this year, and markup on a home loan. Loans you repaid or gave go in your wealth statement.",
    prefixes: ["loans"],
    docs: [
      { name: "Loan agreement or bank statement", why: "Amount and how it was received" },
      { name: "Bank markup certificate", why: "Markup paid on a home loan" },
    ],
    show: yes("loans"),
    blocks: [
      {
        type: "list",
        path: "loans.loans_taken",
        itemName: "Loan taken",
        addLabel: "Add a loan you took",
        newItem: () => ({}),
        empty: "No loans taken this year? Leave this empty.",
        fields: RECEIPT_FIELDS(false),
      },
      {
        type: "group",
        path: "loans",
        fields: [
          { key: "has_home_loan", label: "Did you pay markup on a loan for your house or flat?", kind: "yesno" },
          { key: "home_loan_markup", label: "Markup paid this year", kind: "amount", when: (l) => l.has_home_loan === true },
        ],
      },
    ],
  },
  {
    id: "gifts",
    title: "Gifts and inheritance",
    intro: "A gift from someone who isn't a relative, or not received through a bank, can be taxed as income.",
    prefixes: ["gifts"],
    docs: [{ name: "Gift deed and bank transfer proof", why: "Who gave it and how" }],
    show: yes("gifts"),
    blocks: [
      {
        type: "list",
        path: "gifts.gifts_received",
        itemName: "Gift received",
        addLabel: "Add a gift you received",
        newItem: () => ({}),
        empty: "No gifts received? Leave this empty.",
        fields: RECEIPT_FIELDS(true),
      },
      {
        type: "group",
        path: "gifts",
        fields: [
          { key: "inheritance", label: "Inheritance received", kind: "amount", hint: "0 if none" },
          { key: "gifts_given", label: "Gifts you gave", kind: "amount", hint: "0 if none" },
        ],
      },
    ],
  },
  {
    id: "bills",
    title: "Phone and electricity",
    intro: "Tax taken on your phone, internet and electricity bills counts towards the tax you've already paid.",
    prefixes: ["bills", "other_tax_paid"],
    docs: [
      { name: "Mobile operator tax certificate", why: "Advance tax on calls, internet and top-ups", reader: "telecom-certificate" },
      { name: "Electricity bills", why: "Only if income tax was charged on them", reader: "electricity-bill" },
    ],
    show: always,
    blocks: [
      { type: "action", id: "telecom-certificate" },
      {
        type: "group",
        path: "bills",
        fields: [
          { key: "telecom_tax_paid", label: "Tax on mobile and internet", kind: "amount", hint: "From your operator's tax certificate; 0 if none" },
          { key: "phone_number", label: "Mobile number the tax was taken on", kind: "text", optional: true, hint: "For IRIS",
            when: (b) => typeof b.telecom_tax_paid === "number" ? b.telecom_tax_paid > 0 : !!b.telecom_tax_paid },
          {
            key: "electricity_tax_charged",
            label: "Was income tax charged on your home electricity bills?",
            kind: "yesno",
            hint: "Only people not on the Active Taxpayers List are charged",
          },
          { key: "electricity_ref", label: "Electricity reference / consumer no.", kind: "text", optional: true,
            hint: "On the bill; IRIS asks for it", when: (b) => b.electricity_tax_charged === true },
        ],
      },
      {
        type: "list",
        path: "bills.electricity_bills",
        itemName: "Electricity bill",
        addLabel: "Add a month",
        reader: "electricity-bill",
        when: (d) => (d.bills as Obj | undefined)?.electricity_tax_charged === true,
        min: () => 1,
        max: () => 12,
        newItem: () => ({}),
        fields: [
          { key: "month", label: "Month", kind: "text", wide: true },
          { key: "bill", label: "Bill amount", kind: "amount" },
          { key: "tax", label: "Income tax on the bill", kind: "amount" },
        ],
      },
      {
        type: "group",
        path: "",
        title: "Any other tax you paid",
        fields: [{ key: "other_tax_paid", label: "Other advance tax paid by challan", kind: "amount", optional: true }],
      },
    ],
  },
  {
    id: "wealth",
    title: "Wealth statement",
    intro: "Everything you owned and owed on 30 June 2025 and 30 June 2026, at what you paid, and your household spending. It has to balance with your income.",
    prefixes: ["wealth"],
    docs: [
      { name: "Your balanced wealth statement from Nisaab", why: "Nisaab balances it from your bank statements and sends it here" },
      { name: "Bank statements, July 2025 to June 2026", why: "Balances on both dates, for every account", reader: "bank-statement" },
      { name: "Last year's wealth statement", why: "Its net assets figure is where IRIS starts this year's statement" },
    ],
    show: always,
    blocks: [
      { type: "action", id: "nisaab" },
      { type: "action", id: "bank-statement" },
      { type: "action", id: "assets-from-answers" },
      {
        type: "group",
        path: "wealth",
        title: "Last year's wealth statement",
        note: "IRIS starts this year's wealth statement from last year's net assets (line 703002), so it must be the figure you declared. Your 30 June 2025 values below are checked against it. Didn't file last year? Leave it empty: your 30 June 2025 values are your first declaration.",
        fields: [
          {
            key: "previous_net_assets",
            label: "Net assets on 30 June 2025, as on last year's wealth statement",
            kind: "amount",
            signed: true,
            requiredWhen: (a) => a.filed_last_year === true,
            wide: true,
            hint: "IRIS: last year's return → Wealth Statement → Net Assets Current Year. Below zero if your debts were more than your assets.",
          },
        ],
      },
      {
        type: "list",
        path: "wealth.assets",
        title: "What you own",
        itemName: "Asset",
        addLabel: "Add an asset",
        min: () => 1,
        newItem: () => ({}),
        fields: [
          { key: "head", label: "Kind", kind: "choice", options: ASSET_HEADS, wide: true },
          { key: "description", label: "Description", kind: "text", optional: true, wide: true },
          { key: "opening", label: "On 30 June 2025", kind: "amount", hint: "0 if you got it this year" },
          { key: "closing", label: "On 30 June 2026", kind: "amount", hint: "0 if sold or given away" },
        ],
      },
      {
        type: "list",
        path: "wealth.liabilities",
        title: "What you owe",
        itemName: "Liability",
        addLabel: "Add a loan or amount you owe",
        newItem: () => ({}),
        empty: "Nothing owed on either date? Leave this empty.",
        fields: [
          { key: "head", label: "Kind", kind: "choice", options: LIABILITY_HEADS, wide: true },
          { key: "description", label: "Description", kind: "text", optional: true, wide: true },
          { key: "opening", label: "Owed on 30 June 2025", kind: "amount" },
          { key: "closing", label: "Owed on 30 June 2026", kind: "amount" },
        ],
      },
      {
        type: "group",
        path: "wealth.expenses",
        title: "Household spending, July 2025 to June 2026",
        note: "Enter 0 where you spent nothing. Tax, Zakat, donations and pension contributions are added for you.",
        fields: EXPENSE_FIELDS,
      },
    ],
  },
];

/** Sections shown for these answers. */
export function sectionsFor(answers: Answers): SectionSpec[] {
  return SECTIONS.filter((s) => s.show(answers));
}
