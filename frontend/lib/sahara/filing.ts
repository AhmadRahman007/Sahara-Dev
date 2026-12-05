// FILE: frontend/lib/sahara/filing.ts | SAHARA'S QUESTIONS FOR THE TAX YEAR 2026 RETURN
// The yes / no questions asked before the board opens, each with why Sahara asks it. They are the questions of the
// tax-Calculations form (GATES and QUESTIONS in tax-Calculations/form.py), so the board, the checks and the
// calculator never disagree. Plain functions, no browser code: tested in tests/sahara.test.mjs.
// Tax year 2026 = 1 July 2025 to 30 June 2026, the return IRIS files now. Salaried people only, for now.

export const TAX_YEAR = 2026;

export interface Question {
  /** "gates.resident" or "answers.vehicles": where the answer goes in the form. */
  id: string;
  ask: string;
  why: string;
  /** Only asked when this is true (the follow-up "filed on time?"). */
  showIf?: (s: Intake) => boolean;
  /** A gate: this answer means Sahara can't file this return yet. */
  stopWhen?: boolean;
  stopReason?: string;
}

export interface Intake {
  gates: Record<string, boolean>;
  answers: Record<string, boolean>;
}

export const emptyIntake = (): Intake => ({ gates: {}, answers: {} });

const SORRY = 'please consult a tax adviser. You can still balance your wealth with Nisaab and ask Vakil about the law.';

export const QUESTIONS: Question[] = [
  { id: 'gates.resident', ask: 'Did you live in Pakistan for 183 days or more between 1 July 2025 and 30 June 2026?',
    why: 'Residents and non-residents file different returns. Sahara prepares the resident return.',
    stopWhen: false, stopReason: `You were not resident in Pakistan for the tax year. Non-resident returns are not covered yet; ${SORRY}` },
  { id: 'gates.pensioner', ask: 'Are you retired or receiving a pension?',
    why: 'Pension is taxed under its own rules, which Sahara does not cover yet.',
    stopWhen: true, stopReason: `Pension income is not covered yet; ${SORRY}` },
  { id: 'gates.business_or_freelance', ask: 'Do you have freelance or business income?',
    why: 'Business and freelance income need their own accounts in the return. Sahara prepares salaried returns for now.',
    stopWhen: true, stopReason: `Business and freelance income are not covered yet; ${SORRY}` },
  { id: 'gates.foreign_over_limit', ask: 'Do you have foreign income over USD 10,000 or foreign assets over USD 100,000?',
    why: 'Above these limits a separate foreign assets statement (section 116A) is needed.',
    stopWhen: true, stopReason: `Foreign income or assets above these limits need a separate foreign assets statement (s.116A), which is not covered yet; ${SORRY}` },
  { id: 'answers.filed_last_year', ask: 'Did you file a tax return last year?',
    why: "Your wealth on 30 June 2025 must match last year's wealth statement, and late filers pay a penalty." },
  { id: 'answers.filed_on_time', ask: "Did you file last year's return on time?", showIf: (s) => s.answers.filed_last_year === true,
    why: 'A late return can mean a penalty and losing Active Taxpayer status.' },
  { id: 'answers.changed_jobs', ask: 'Did you change jobs or work for more than one employer?',
    why: 'Each employer gives a salary certificate. Salaries from two employers are added up, which can push you into a higher slab.' },
  { id: 'answers.bonus_or_arrears', ask: 'Did you get a bonus or arrears?',
    why: 'A bonus is part of your salary. Arrears (pay for an earlier year) can be taxed at that year\'s rates, which may be lower.' },
  { id: 'answers.married_or_children', ask: 'Are you married or do you have children?',
    why: "Parents earning under Rs 1.5 million can deduct part of their children's school fees (section 60D)." },
  { id: 'answers.vehicles', ask: 'Do you own, or did you buy or sell, a vehicle?',
    why: 'Tax paid at registration (231B) and with the token tax (234) counts towards your tax, and the vehicle goes in your wealth statement.' },
  { id: 'answers.property', ask: 'Do you own, or did you buy or sell, any property?',
    why: 'Tax paid when buying (236K) or selling (236C) counts towards your tax, and property goes in your wealth statement.' },
  { id: 'answers.other_income', ask: 'Did you earn anything besides your salary, or sell shares or mutual fund units?',
    why: 'Rent, bank profit, savings certificates, dividends and gains on shares or funds each have their own tax, often already deducted.' },
  { id: 'answers.zakat_donations_pension', ask: 'Did you pay Zakat, donate, or contribute to a voluntary pension?',
    why: 'Zakat deducted by your bank lowers your taxable income; donations (s.61) and pension contributions (s.63) give a tax credit.' },
  { id: 'answers.loans', ask: 'Did you take, repay or give any loan?',
    why: 'Loans change your wealth statement, and markup on a home loan can give a tax credit.' },
  { id: 'answers.gifts', ask: 'Did you receive or give a gift or inheritance?',
    why: 'Gifts and inheritance must be shown in your wealth statement; some gifts are taxed as income.' },
  { id: 'answers.other_assets', ask: 'Do you have cash at home, gold, shares, mutual funds or prize bonds?',
    why: 'Everything you own goes in your wealth statement at what you paid for it.' },
];

function valueOf(s: Intake, id: string): boolean | undefined {
  const [section, key] = id.split('.') as ['gates' | 'answers', string];
  return s[section][key];
}

/** Questions that apply, given the answers so far. */
export function applicable(s: Intake): Question[] {
  return QUESTIONS.filter((q) => !q.showIf || q.showIf(s));
}

/** The next unanswered question, or null when all are answered. */
export function nextQuestion(s: Intake): Question | null {
  return applicable(s).find((q) => valueOf(s, q.id) === undefined) ?? null;
}

/** Why Sahara can't file this return, when a gate answer rules it out. */
export function stopReason(s: Intake): string | null {
  for (const q of QUESTIONS) if (q.stopWhen !== undefined && valueOf(s, q.id) === q.stopWhen) return q.stopReason ?? null;
  return null;
}

/** Record one answer; a follow-up that no longer applies is dropped ("filed on time?" after "didn't file"). */
export function record(s: Intake, id: string, value: boolean): Intake {
  const [section, key] = id.split('.') as ['gates' | 'answers', string];
  const next: Intake = { gates: { ...s.gates }, answers: { ...s.answers } };
  next[section][key] = value;
  for (const q of QUESTIONS) {
    if (q.showIf && !q.showIf(next)) {
      const [sec, k] = q.id.split('.') as ['gates' | 'answers', string];
      delete next[sec][k];
    }
  }
  return next;
}

/** Go back to a question: it and every later answer are cleared. */
export function changeFrom(s: Intake, id: string): Intake {
  const next: Intake = emptyIntake();
  for (const q of QUESTIONS) {
    if (q.id === id) break;
    const v = valueOf(s, q.id);
    if (v !== undefined) {
      const [sec, k] = q.id.split('.') as ['gates' | 'answers', string];
      next[sec][k] = v;
    }
  }
  return next;
}

export const answered = (s: Intake) => applicable(s).filter((q) => valueOf(s, q.id) !== undefined);
export const answerOf = valueOf;
