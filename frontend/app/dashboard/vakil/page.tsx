// FILE: frontend/app/dashboard/vakil/page.tsx | VAKIL: ASK ABOUT THE LAW, AND PLAN MY TAXES
// Two parts:
//  1. Ask about the law: the question goes to /api/vakil/ask, which searches Laiba's knowledge base (sahara.db) and
//     returns the provisions themselves, with section, PDF pages and Finance Act 2026 / SRO amendments.
//  2. Plan my taxes: a profile goes to the tax service's /plan (services/planner), where the trained PPO planner
//     decides when to pay into a pension, donate, pay Zakat and sell shares or a plot, up to June 2031. Every tax
//     figure comes from the tested calculator; the same profile is also run with "do nothing" and a simple rule.
// Nothing is saved.
'use client';

import { useState } from 'react';
import s from '../chat/sahara.module.css';
import v from './vakil.module.css';

const TAX_URL = process.env.NEXT_PUBLIC_TAX_URL || 'http://localhost:8002';
const rs = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');
const num = (x: string) => Number(x.replace(/[, ]/g, '')) || 0;

// ------------------------------------------------------------------------------------------ ask about the law
interface Amendment { amend_id: string; action: string; old_words: string | null; new_text: string | null;
  status_for_tax_year: string; needs_verification: boolean }
interface Answer { prov_id: string; heading: string | null; pages: [number, number]; via: string; text: string;
  needs_verification: boolean; amendments: Amendment[] }
interface AskResult { question: string; tax_year: number; answers: Answer[]; more: { prov_id: string; heading: string | null }[] }

const EXAMPLES = [
  'How is salary taxed?',
  'Tax credit for pension fund contribution',
  'Is Zakat deductible?',
  'Withholding tax on electricity bill',
  'section 149',
];

function cite(id: string) {
  // ITO/s149 -> Income Tax Ordinance, s.149;  ITR/r13 -> Income Tax Rules, rule 13
  const [doc, ...rest] = id.split('/');
  const name = doc === 'ITO' ? 'Income Tax Ordinance 2001' : doc === 'ITR' ? 'Income Tax Rules 2002' : doc;
  const part = rest.join(' / ').replace(/^s(\d)/, 's.$1').replace(/^r(\d)/, 'rule $1');
  return `${name}, ${part}`;
}

function AskLaw() {
  const [q, setQ] = useState('');
  const [ty, setTy] = useState(2027);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<AskResult | null>(null);

  async function ask(question: string) {
    if (question.trim().length < 2) return;
    setQ(question); setBusy(true); setError(null);
    try {
      const r = await fetch('/api/vakil/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, tax_year: ty }) });
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
      setRes(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e)); setRes(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p className={s.note}>Answers come straight from the Income Tax Ordinance 2001, the Income Tax Rules 2002 and the
        SROs of 2026, with the Finance Act 2026 changes marked. Vakil shows you the law itself and where it is; it does
        not guess.</p>
      <form className={v.ask} onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input className={v.input} value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="Ask in English or Roman Urdu, or type a section number" />
        <select className={v.input} style={{ flex: '0 0 auto' }} value={ty} onChange={(e) => setTy(Number(e.target.value))}>
          <option value={2027}>Tax year 2027</option>
          <option value={2026}>Tax year 2026</option>
        </select>
        <button className={s.primary} disabled={busy}>{busy ? 'Searching…' : 'Ask'}</button>
      </form>
      <div className={v.examples}>
        {EXAMPLES.map((x) => <button key={x} className={v.chip} onClick={() => ask(x)}>{x}</button>)}
      </div>
      {error && <p className={s.error}>{error}</p>}
      {res && !res.answers.length && <p className={s.status}>Nothing in the law matched. Try other words or a section number.</p>}
      {res?.answers.map((a, i) => (
        <div key={a.prov_id} className={s.card}>
          <div className={s.h2}>{i === 0 ? 'Best match: ' : ''}{a.heading || a.prov_id}</div>
          <div className={v.cite}>{cite(a.prov_id)} · PDF page {a.pages[0]}{a.pages[1] !== a.pages[0] ? `–${a.pages[1]}` : ''}
            {a.needs_verification && <span className={v.tag}>to verify</span>}</div>
          {a.amendments.filter((m) => m.status_for_tax_year !== 'future').map((m) => (
            <div key={m.amend_id} className={`${v.amend} ${v.inForce}`}>
              <b>In force for tax year {res.tax_year}:</b> {m.action}
              {m.old_words ? <> “{m.old_words}”</> : null}{m.new_text ? <> → “{m.new_text}”</> : null}
              <span className={s.muted}> ({m.amend_id}{m.needs_verification ? ', to verify' : ''})</span>
            </div>
          ))}
          <div className={v.law}>{a.text || '(no text)'}</div>
          {a.amendments.filter((m) => m.status_for_tax_year === 'future').map((m) => (
            <div key={m.amend_id} className={v.amend}>
              <b>Changes in a later tax year:</b> {m.action}
              {m.old_words ? <> “{m.old_words}”</> : null}{m.new_text ? <> → “{m.new_text}”</> : null}
              <span className={s.muted}> ({m.amend_id})</span>
            </div>
          ))}
        </div>
      ))}
      {res && res.more.length > 0 && (
        <p className={s.note}>Also related: {res.more.map((m) => (
          <button key={m.prov_id} className={s.link} style={{ marginRight: 10 }} onClick={() => ask(m.heading || m.prov_id)}>
            {m.heading || m.prov_id}</button>))}
        </p>
      )}
    </>
  );
}

// ------------------------------------------------------------------------------------------ plan my taxes
interface Line { label: string; amount: number; ref: string }
interface Year { tax_year: number; projected: boolean; taxable_income: number; total_tax: number; vps_credit: number;
  donation_credit: number; share_tax: number; plot_tax: number; lines: Line[] }
interface Act { what: string; amount: number | null; why: string }
interface Summary { tax: number; shortfall_months: number; end_wealth: number; score: number }
interface Plan { model: string; starts: string; ends: string; plan: { month: string; tax_year: number; actions: Act[]; cash_after: number }[];
  years: Year[]; totals: Summary; compare: { do_nothing: Summary; rule_of_thumb: Summary };
  saving_vs_doing_nothing: number; beats_rule_by: number; left_out: string[]; notes: string[] }

const ACT: Record<string, string> = { vps: 'Pay into your pension fund (VPS)', donation: 'Pay the donation',
  zakat: 'Pay Zakat', sell_shares: 'Sell the shares', sell_plot: 'Sell the plot' };

function monthName(ym: string) {
  const [y, m] = ym.split('-').map(Number);
  return new Date(y, m - 1, 1).toLocaleString('en-GB', { month: 'short', year: 'numeric' });
}

type Form = Record<string, string>;
const START: Form = { kind: 'salaried', income: '', cash: '', monthly_expense: '', raise_percent: '10', vps_so_far: '0',
  donation_total: '', donation_deadline: '', zakat_amount: '', zakat_due: '', zakat_early_months: '0',
  shares_acquired: '', shares_cost: '', shares_value: '', plot_acquired: '', plot_cost: '', plot_value: '', plot_sell_by: '' };

function PlanTaxes() {
  const [f, setF] = useState<Form>(START);
  const [has, setHas] = useState({ donation: false, zakat: false, shares: false, plot: false });
  const [bills, setBills] = useState<{ date: string; amount: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  async function run(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null); setPlan(null);
    const body = {
      kind: f.kind, income: num(f.income), cash: num(f.cash), monthly_expense: num(f.monthly_expense),
      raise_percent: num(f.raise_percent), vps_so_far: num(f.vps_so_far),
      ...(has.donation ? { donation_total: num(f.donation_total), donation_deadline: f.donation_deadline } : {}),
      ...(has.zakat ? { zakat_amount: num(f.zakat_amount), zakat_due: f.zakat_due, zakat_early_months: num(f.zakat_early_months) } : {}),
      ...(has.shares ? { shares: { acquired: f.shares_acquired, cost: num(f.shares_cost), value: num(f.shares_value) } } : {}),
      ...(has.plot ? { plot: { acquired: f.plot_acquired, cost: num(f.plot_cost), value: num(f.plot_value),
        sell_by: f.plot_sell_by || null } } : {}),
      expenses: bills.filter((b) => b.date && num(b.amount) > 0).map((b) => ({ date: b.date, amount: num(b.amount) })),
    };
    try {
      const r = await fetch(`${TAX_URL}/plan`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        const d = data.detail;
        throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map((x: { loc: string[]; msg: string }) => `${x.loc.slice(-1)}: ${x.msg}`).join('; ') : `Error ${r.status}`);
      }
      setPlan(data);
    } catch (err) {
      setError(err instanceof TypeError ? `The tax service is not running at ${TAX_URL} (start services/planner).`
        : err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const money = (k: string, label: string, req = false) => (
    <label>{label}<input inputMode="numeric" value={f[k]} onChange={set(k)} required={req} placeholder="Rs" /></label>);
  const day = (k: string, label: string, req = false) => (
    <label>{label}<input type="date" value={f[k]} onChange={set(k)} required={req} /></label>);
  const toggle = (k: keyof typeof has, label: string) => (
    <label className={v.check}><input type="checkbox" checked={has[k]} onChange={(e) => setHas({ ...has, [k]: e.target.checked })} />{label}</label>);

  return (
    <>
      <p className={s.note}>Tell Vakil about your money. It plans, month by month up to June 2031, when to pay into a
        pension fund, donate, pay Zakat and sell shares or a plot, so you pay less tax without running short of cash.
        The plan comes from a model trained for this; every tax figure in it comes from the tax calculator.</p>
      <form onSubmit={run} className={s.card}>
        <div className={s.h2}>You</div>
        <div className={v.grid}>
          <label>I am
            <select value={f.kind} onChange={set('kind')}>
              <option value="salaried">Salaried</option>
              <option value="business">A business owner (sole proprietor)</option>
            </select>
          </label>
          {money('income', f.kind === 'salaried' ? 'Yearly salary (this tax year)' : 'Expected yearly profit (this tax year)', true)}
          {money('cash', 'Cash and bank balance today', true)}
          {money('monthly_expense', 'Ordinary spending per month', true)}
          <label>Expected yearly raise / growth (%)<input inputMode="decimal" value={f.raise_percent} onChange={set('raise_percent')} /></label>
          {money('vps_so_far', 'Already paid into a pension fund this tax year')}
        </div>

        <div className={v.section}>
          {toggle('donation', 'I plan to give a donation to an approved charity')}
          {has.donation && <div className={v.grid}>{money('donation_total', 'Total donation', true)}{day('donation_deadline', 'Must be paid by', true)}</div>}
        </div>
        <div className={v.section}>
          {toggle('zakat', 'I pay Zakat')}
          {has.zakat && <div className={v.grid}>{money('zakat_amount', 'Zakat each year', true)}{day('zakat_due', 'Next due date', true)}
            <label>Willing to pay up to this many months early<input inputMode="numeric" value={f.zakat_early_months} onChange={set('zakat_early_months')} /></label></div>}
        </div>
        <div className={v.section}>
          {toggle('shares', 'I hold listed shares (bought on or after 1 July 2022)')}
          {has.shares && <div className={v.grid}>{day('shares_acquired', 'Bought on', true)}{money('shares_cost', 'Cost', true)}
            {money('shares_value', 'Worth today', true)}</div>}
        </div>
        <div className={v.section}>
          {toggle('plot', 'I own an open plot (bought by 30 June 2024)')}
          {has.plot && <div className={v.grid}>{day('plot_acquired', 'Bought on', true)}{money('plot_cost', 'Cost', true)}
            {money('plot_value', 'Worth today', true)}{day('plot_sell_by', 'Must be sold by (optional)')}</div>}
        </div>
        <div className={v.section}>
          <div className={s.why}>Big bills you know are coming (school fees, a wedding, a car)</div>
          {bills.map((b, i) => (
            <div key={i} className={v.row}>
              <label>Date<input type="date" value={b.date} onChange={(e) => setBills(bills.map((x, j) => j === i ? { ...x, date: e.target.value } : x))} /></label>
              <label>Amount<input inputMode="numeric" value={b.amount} placeholder="Rs" onChange={(e) => setBills(bills.map((x, j) => j === i ? { ...x, amount: e.target.value } : x))} /></label>
              <button type="button" className={s.link} onClick={() => setBills(bills.filter((_, j) => j !== i))}>Remove</button>
            </div>
          ))}
          <button type="button" className={s.link} style={{ marginTop: 8 }} onClick={() => setBills([...bills, { date: '', amount: '' }])}>+ Add a bill</button>
        </div>
        <div className={s.actions}>
          <button className={s.primary} disabled={busy}>{busy ? 'Planning… (about 20 seconds)' : 'Make my plan'}</button>
        </div>
      </form>
      {error && <p className={s.error}>{error}</p>}
      {plan && <PlanView plan={plan} open={open} setOpen={setOpen} />}
    </>
  );
}

function PlanView({ plan, open, setOpen }: { plan: Plan; open: number | null; setOpen: (n: number | null) => void }) {
  const rule = plan.beats_rule_by;
  return (
    <>
      <div className={s.card}>
        <div className={s.why}>Tax from {monthName(plan.starts)} to {monthName(plan.ends)} with this plan</div>
        <div className={v.big}>{rs(plan.totals.tax)}</div>
        <div className={v.stats}>
          <div className={v.stat}><span>If you do nothing</span>{rs(plan.compare.do_nothing.tax)}</div>
          <div className={v.stat}><span>You save</span>{rs(plan.saving_vs_doing_nothing)}</div>
          <div className={v.stat}><span>Months short of cash</span>{plan.totals.shortfall_months}</div>
        </div>
        <p className={s.note}>
          {Math.abs(rule) < 1000 ? 'For you, the model’s plan comes out the same as a simple rule of thumb (pension each year, donation and Zakat on time, sales when the rate is lowest).'
            : rule > 0 ? `The model’s plan is worth ${rs(rule)} more than a simple rule of thumb for you.`
              : `A simple rule of thumb would do ${rs(-rule)} better for you here; treat this plan with care.`}
        </p>
        {plan.left_out.length > 0 && <div className={s.bottom}>Left out of the plan: {plan.left_out.join('; ')}.</div>}
      </div>

      <div className={s.card}>
        <div className={s.h2}>What to do, and when</div>
        {plan.plan.length === 0 && <p className={s.why}>Nothing to do: no step lowers your tax without risking your cash.</p>}
        <table className={s.table}><tbody>
          {plan.plan.map((p) => (
            <tr key={p.month}>
              <td className={v.month}>{monthName(p.month)}</td>
              <td>{p.actions.map((a, i) => (
                <div key={i}>{ACT[a.what] ?? a.what}{a.amount ? `: ${rs(a.amount)}` : ''}<div className={s.muted}>{a.why}</div></div>))}</td>
              <td className={s.muted}>cash after<br />{rs(p.cash_after)}</td>
            </tr>
          ))}
        </tbody></table>
      </div>

      <div className={s.card}>
        <div className={s.h2}>Tax each year</div>
        <table className={s.table}><tbody>
          {plan.years.map((y) => (
            <tr key={y.tax_year}>
              <td>Tax year {y.tax_year}{y.projected && <span className={v.tag}>projected: law assumed unchanged</span>}
                <div><button className={s.link} onClick={() => setOpen(open === y.tax_year ? null : y.tax_year)}>
                  {open === y.tax_year ? 'Hide working' : 'Show working'}</button></div>
                {open === y.tax_year && (
                  <table className={s.table}><tbody>
                    {y.lines.map((l, i) => <tr key={i}><td>{l.label} <span className={s.muted}>{l.ref}</span></td><td>{rs(l.amount)}</td></tr>)}
                  </tbody></table>)}
              </td>
              <td>{rs(y.total_tax)}</td>
            </tr>
          ))}
        </tbody></table>
      </div>
      <ul className={`${s.list} ${s.note}`}>{plan.notes.map((n) => <li key={n}>{n}</li>)}<li>Planner: {plan.model}.</li></ul>
    </>
  );
}

// ------------------------------------------------------------------------------------------ page
export default function VakilPage() {
  const [tab, setTab] = useState<'law' | 'plan'>('law');
  return (
    <main className={s.main}>
      <div className={s.who}>Vakil</div>
      <h1 className={s.title}>Your tax lawyer</h1>
      <p className={s.sub}>Ask what the law says, or get a plan to pay less tax legally over the next few years.</p>
      <div className={v.tabs}>
        <button className={`${v.tab} ${tab === 'law' ? v.on : ''}`} onClick={() => setTab('law')}>Ask about the law</button>
        <button className={`${v.tab} ${tab === 'plan' ? v.on : ''}`} onClick={() => setTab('plan')}>Plan my taxes</button>
      </div>
      {tab === 'law' ? <AskLaw /> : <PlanTaxes />}
    </main>
  );
}
