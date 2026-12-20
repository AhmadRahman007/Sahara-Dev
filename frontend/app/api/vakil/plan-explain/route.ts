// FILE: frontend/app/api/vakil/plan-explain/route.ts | "WHAT THIS PLAN DOES FOR YOU" UNDER VAKIL'S FIVE-YEAR PLAN
// Turns a plan from services/planner (and the profile it was made for) into plain facts and asks the configured
// language model (lib/llm.ts, e.g. Gemini) to explain them: what was decided, when, and how it helps this person.
// The model gets only these facts and may not add figures. No model set up, or it fails: a short explanation is
// written here from the same facts, so the box is never empty.

import { explainPlan } from '@/lib/llm';

interface Act { what: string; amount: number | null }
interface Year { tax_year: number; projected: boolean; total_tax: number; vps_credit: number; donation_credit: number;
  share_tax: number; plot_tax: number }
interface Plan { starts: string; ends: string; plan: { month: string; actions: Act[]; cash_after: number }[]; years: Year[];
  totals: { tax: number; shortfall_months: number }; compare: { do_nothing: { tax: number } }; saving_vs_doing_nothing: number }
interface Asset { acquired: string; cost: number; value: number; sell_by?: string | null }
interface Input { kind: string; income: number; cash: number; monthly_expense: number; raise_percent: number;
  donation_total?: number; donation_deadline?: string; zakat_amount?: number; zakat_due?: string; zakat_early_months?: number;
  shares?: Asset; plot?: Asset; expenses?: { date: string; amount: number }[] }

const rs = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');
const month = (ym: string) => { const [y, m] = ym.split('-').map(Number); return new Date(y, m - 1, 1).toLocaleString('en-GB', { month: 'short', year: 'numeric' }); };
const day = (d: string) => new Date(d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
const ACT: Record<string, string> = { vps: 'pay into the pension fund (VPS)', donation: 'pay the donation', zakat: 'pay Zakat',
  sell_shares: 'sell the shares', sell_plot: 'sell the plot' };

function facts(i: Input, p: Plan): string {
  const who = [
    `${i.kind === 'business' ? 'Business owner, yearly profit' : 'Salaried, yearly salary'} ${rs(i.income)}, rising about ${i.raise_percent}% a year.`,
    `Cash today ${rs(i.cash)}; ordinary spending ${rs(i.monthly_expense)} a month.`,
    ...(i.expenses ?? []).map((e) => `Big bill: ${rs(e.amount)} on ${day(e.date)}.`),
    i.zakat_amount ? `Zakat ${rs(i.zakat_amount)} a year, next due ${day(i.zakat_due!)}; may pay up to ${i.zakat_early_months ?? 0} months early.` : '',
    i.donation_total ? `Donation of ${rs(i.donation_total)} to an approved charity, to be paid by ${day(i.donation_deadline!)}.` : '',
    i.shares ? `Listed shares bought ${day(i.shares.acquired)} for ${rs(i.shares.cost)}, worth ${rs(i.shares.value)} now.` : '',
    i.plot ? `Open plot bought ${day(i.plot.acquired)} for ${rs(i.plot.cost)}, worth ${rs(i.plot.value)} now${i.plot.sell_by ? `, to be sold by ${day(i.plot.sell_by)}` : ''}.` : '',
  ].filter(Boolean);
  const steps = p.plan.map((x) => `${month(x.month)}: ${x.actions.map((a) => ACT[a.what] + (a.amount ? ` ${rs(a.amount)}` : '')).join('; ')} (cash after: ${rs(x.cash_after)})`);
  const years = p.years.map((y) => `Tax year ${y.tax_year}${y.projected ? ' (law assumed unchanged)' : ''}: tax ${rs(y.total_tax)}`
    + (y.vps_credit ? `, pension credit ${rs(y.vps_credit)}` : '') + (y.donation_credit ? `, donation credit ${rs(y.donation_credit)}` : '')
    + (y.share_tax ? `, tax on the share gain ${rs(y.share_tax)}` : '') + (y.plot_tax ? `, tax on the plot gain ${rs(y.plot_tax)}` : ''));
  return [
    'The person:', ...who.map((w) => '- ' + w), '',
    `The plan covers ${month(p.starts)} to ${month(p.ends)}. Total tax with the plan ${rs(p.totals.tax)}; without acting ${rs(p.compare.do_nothing.tax)};`
      + ` saving ${rs(p.saving_vs_doing_nothing)}. Months short of cash: ${p.totals.shortfall_months}.`, '',
    'What to do, and when:', ...steps.map((x) => '- ' + x), '',
    'Tax each year:', ...years.map((x) => '- ' + x),
  ].join('\n');
}

/** Written here when no language model is set up: the same facts, said plainly. */
function fallback(i: Input, p: Plan): string {
  const out = [`This plan lowers your tax by ${rs(p.saving_vs_doing_nothing)} over five years`
    + (p.totals.shortfall_months ? `, with ${p.totals.shortfall_months} months short of cash.` : ' and keeps you from running short of cash.')];
  const vps = p.plan.filter((x) => x.actions.some((a) => a.what === 'vps'));
  if (vps.length) out.push(`- It pays into your pension fund (VPS) in ${vps.length} month${vps.length === 1 ? '' : 's'}, starting ${month(vps[0].month)}, for the s.63 tax credit each year`
    + ((i.expenses ?? []).length ? ', timed around your big bills so your cash lasts.' : '.'));
  for (const x of p.plan) for (const a of x.actions) {
    if (a.what === 'sell_plot') out.push(`- It sells the plot in ${month(x.month)}, timed for the holding period so the gain is taxed less.`);
    if (a.what === 'sell_shares') out.push(`- It sells the shares in ${month(x.month)}, timed for the holding period.`);
    if (a.what === 'donation') out.push(`- It pays the donation in ${month(x.month)}, by its deadline, for the s.61 credit.`);
  }
  const z = p.plan.find((x) => x.actions.some((a) => a.what === 'zakat'));
  if (z) out.push(`- It pays Zakat when due (first in ${month(z.month)}), so the money stays with you longer, and it is deducted from your income (s.60).`);
  out.push('Later years assume the law stays the same: make a new plan if anything changes.');
  return out.join('\n');
}

export async function POST(req: Request) {
  let body: { input?: Input; plan?: Plan };
  try { body = await req.json(); } catch { return Response.json({ error: 'bad request' }, { status: 400 }); }
  const { input, plan } = body;
  if (!input || !plan?.plan || !plan.totals) return Response.json({ error: 'a plan and its profile are needed' }, { status: 400 });
  try {
    const answer = await explainPlan(facts(input, plan));
    if (answer) return Response.json({ text: answer.text, model: answer.model });
  } catch { /* the model failed: say it plainly from the facts below */ }
  return Response.json({ text: fallback(input, plan), model: null });
}
