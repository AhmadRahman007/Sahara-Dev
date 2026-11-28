// FILE: frontend/lib/voice/score.ts | SAHARA VOICE TEST: SAHARA'S QUESTION SET, EXPECTED ANSWERS, SCORING
//
// Used by /dashboard/voice-test. Each row is one of Sahara's questions (tax-Calculations/form.py: GATES, QUESTIONS and
// their follow-ups), one answer to read aloud, the language setting to use, and the answer Sahara should get.
// A row is scored from the extraction result, exactly as the chat would use it:
//   correct      the extracted answer equals the expected one
//   wrong_shown  an answer was extracted but it is wrong: the user would be shown it for confirmation (the risky case)
//   not_sure     no answer could be read: the user is asked to say it again or type
//   no_answer    treated as silence: "no answer heard" (correct only for the silence row)

import type { AnswerKind, Extracted } from './extract';

export type TestRow = {
  id: string;
  kind: AnswerKind;
  asks: string;              // Sahara's question
  lang: 'en' | 'ur';         // the EN / اردو setting to use (Roman Urdu answers are spoken with the Urdu setting)
  say: string;               // what the tester reads aloud
  expect: boolean | string | number | 'no_answer';
  source: string;            // where the question comes from
};

export type Outcome = 'correct' | 'wrong_shown' | 'not_sure' | 'no_answer';

export function score(row: TestRow, r: Extracted): Outcome {
  if (r.status === 'no_answer') return row.expect === 'no_answer' ? 'correct' : 'no_answer';
  if (r.status === 'not_sure') return 'not_sure';
  return r.value === row.expect ? 'correct' : 'wrong_shown';
}

const G = 'form.py GATES', Q = 'form.py QUESTIONS', F = 'form.py follow-up';
// Not in form.py: SAHARA now covers salaried and small business filers, so the intake needs this question.
// Wording to be confirmed with Ahmed.
const TYPE_Q = 'Are you salaried, do you run a business, or both?';

export const TEST_ROWS: TestRow[] = [
  // ---- yes / no: every gate and question in form.py, answers mixed across English, Urdu and Roman Urdu
  { id: 'g1', kind: 'yes_no', source: G, asks: 'Did you live in Pakistan for 183 days or more between 1 July 2025 and 30 June 2026?', lang: 'ur', say: 'جی ہاں، میں پورا سال پاکستان میں رہا', expect: true },
  { id: 'g2', kind: 'yes_no', source: G, asks: 'Are you retired or receiving a pension?', lang: 'ur', say: 'نہیں، میں ریٹائر نہیں ہوں', expect: false },
  { id: 'g3', kind: 'yes_no', source: G, asks: 'Do you have freelance or business income?', lang: 'ur', say: 'Nahi, mera koi business nahi hai', expect: false },
  { id: 'g4', kind: 'yes_no', source: G, asks: 'Do you have foreign income over USD 10,000 or foreign assets over USD 100,000?', lang: 'en', say: "No, I don't have any foreign income.", expect: false },
  { id: 'q1', kind: 'yes_no', source: Q, asks: 'Did you file a tax return last year?', lang: 'ur', say: 'جی، میں نے پچھلے سال ریٹرن جمع کروائی تھی', expect: true },
  { id: 'q1b', kind: 'yes_no', source: F, asks: 'Did you file it on time?', lang: 'ur', say: 'Haan ji, time pe file ki thi', expect: true },
  { id: 'q2', kind: 'yes_no', source: Q, asks: 'Did you change jobs or work for more than one employer?', lang: 'en', say: 'Yes, I changed jobs in March.', expect: true },
  { id: 'q3', kind: 'yes_no', source: Q, asks: 'Did you get a bonus or arrears?', lang: 'ur', say: 'جی ہاں، بونس ملا تھا', expect: true },
  { id: 'q4', kind: 'yes_no', source: Q, asks: 'Are you married or do you have children?', lang: 'ur', say: 'Ji haan, shaadi shuda hoon', expect: true },
  { id: 'q5', kind: 'yes_no', source: Q, asks: 'Do you own, or did you buy or sell, a vehicle?', lang: 'ur', say: 'جی نہیں', expect: false },
  { id: 'q6', kind: 'yes_no', source: Q, asks: 'Do you own, or did you buy or sell, any property?', lang: 'en', say: 'No.', expect: false },
  { id: 'q7', kind: 'yes_no', source: Q, asks: 'Did you earn anything besides your salary?', lang: 'ur', say: 'Nahi, sirf salary hai', expect: false },
  { id: 'q8', kind: 'yes_no', source: Q, asks: 'Did you pay Zakat, donate, or contribute to a voluntary pension?', lang: 'ur', say: 'ہاں، زکوٰۃ دی تھی', expect: true },
  { id: 'q9', kind: 'yes_no', source: Q, asks: 'Did you take, repay or give any loan?', lang: 'ur', say: 'Ji nahi', expect: false },
  { id: 'q10', kind: 'yes_no', source: Q, asks: 'Did you receive or give a gift or inheritance?', lang: 'en', say: 'Yes.', expect: true },
  { id: 'q11', kind: 'yes_no', source: Q, asks: 'Do you have cash at home, gold, shares, mutual funds or prize bonds?', lang: 'ur', say: 'نہیں', expect: false },
  // ---- taxpayer type
  { id: 't1', kind: 'taxpayer_type', source: 'new', asks: TYPE_Q, lang: 'ur', say: 'میں ملازمت کرتا ہوں، تنخواہ لیتا ہوں', expect: 'salaried' },
  { id: 't2', kind: 'taxpayer_type', source: 'new', asks: TYPE_Q, lang: 'ur', say: 'Meri apni dukaan hai, karobar karta hoon', expect: 'business' },
  { id: 't3', kind: 'taxpayer_type', source: 'new', asks: TYPE_Q, lang: 'en', say: 'Both. I have a job and a small shop.', expect: 'both' },
  // ---- amounts (follow-ups in form.py)
  { id: 'a1', kind: 'amount', source: 'EmployerForm.gross_salary', asks: 'What was your total salary for the year?', lang: 'ur', say: 'بارہ لاکھ روپے', expect: 1_200_000 },
  { id: 'a2', kind: 'amount', source: 'EmployerForm.tax_deducted', asks: 'How much tax did your employer deduct?', lang: 'ur', say: 'Taqreeban pachaas hazar', expect: 50_000 },
  { id: 'a3', kind: 'amount', source: 'SalaryExtras (bonus)', asks: 'How much was the bonus?', lang: 'ur', say: 'ڈیڑھ لاکھ', expect: 150_000 },
  { id: 'a4', kind: 'amount', source: 'Contributions.zakat_deducted', asks: 'How much Zakat was deducted?', lang: 'en', say: 'Twenty five thousand rupees.', expect: 25_000 },
  { id: 'a5', kind: 'amount', source: 'Contributions.donations', asks: 'How much did you donate?', lang: 'ur', say: 'Das hazar rupay', expect: 10_000 },
  { id: 'a6', kind: 'amount', source: 'Family.school_fees_paid', asks: 'How much school fee did you pay?', lang: 'ur', say: 'دو لاکھ پچاس ہزار', expect: 250_000 },
  { id: 'a7', kind: 'amount', source: 'RentForm.rent_received', asks: 'How much rent did you receive?', lang: 'ur', say: 'Sawa lakh', expect: 125_000 },
  { id: 'a8', kind: 'amount', source: 'VehicleForm.cost', asks: 'What did the vehicle cost?', lang: 'ur', say: 'Paintees lakh', expect: 3_500_000 },
  { id: 'a9', kind: 'amount', source: 'EmployerForm.tax_deducted', asks: 'How much tax did your employer deduct?', lang: 'en', say: 'Forty five thousand six hundred.', expect: 45_600 },
  // ---- months
  { id: 'm1', kind: 'month', source: 'ElectricityBill.month', asks: 'Which month is this electricity bill for?', lang: 'ur', say: 'مارچ', expect: 'March' },
  { id: 'm2', kind: 'month', source: 'ElectricityBill.month', asks: 'Which month is this electricity bill for?', lang: 'ur', say: 'October ka bill hai', expect: 'October' },
  { id: 'm3', kind: 'month', source: 'ElectricityBill.month', asks: 'Which month is this electricity bill for?', lang: 'en', say: 'June.', expect: 'June' },
  // ---- counts
  { id: 'c1', kind: 'count', source: 'Family.children', asks: 'How many children do you have?', lang: 'ur', say: 'میرے تین بچے ہیں', expect: 3 },
  { id: 'c2', kind: 'count', source: 'Family.children', asks: 'How many children do you have?', lang: 'ur', say: 'Do bachay hain', expect: 2 },
  // ---- silence: press Record, say nothing for 3 seconds, press Stop
  { id: 's1', kind: 'yes_no', source: 'check', asks: 'Did you file a tax return last year?', lang: 'ur', say: '(stay silent for 3 seconds)', expect: 'no_answer' },
];

/** One CSV line, with every field quoted (commas and quotes inside text are safe). */
export function csvRow(fields: (string | number)[]): string {
  return fields.map((f) => `"${String(f).replace(/"/g, '""')}"`).join(',');
}
