// FILE: frontend/app/dashboard/vakil/page.tsx | VAKIL: ASK ABOUT THE LAW, AND PLAN MY TAXES
// Two parts:
//  1. Ask about the law (a chat): each question goes to /api/vakil/chat, which searches Laiba's knowledge base
//     (sahara.db) and, when a language model is set up (lib/llm.ts), writes a short answer from those provisions only.
//     The provisions themselves are always shown, with section, PDF pages and Finance Act 2026 / SRO amendments.
//  2. Plan my taxes: a profile goes to the tax service's /plan (services/planner), where the trained PPO planner
//     decides when to pay into a pension, donate, pay Zakat and sell shares or a plot, up to June 2031. Every tax
//     figure comes from the tested calculator; a search over whole plans then refines it. Compared with "do nothing".
// Questions can also be spoken (components/VoiceButton, Whisper in the browser: the audio never leaves the device).
// Chats are saved in this browser, per account (lib/vakil/chats.ts): a side panel lists them, with New chat.
// Nothing is sent to a server for this.
'use client';

import { useEffect, useRef, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { chatsKey, newChatId, parseChats, removeChat, saveChats, upsertChat, type Chat } from '@/lib/vakil/chats';
import VoiceButton from '@/components/VoiceButton';
import SpeakButton from '@/components/SpeakButton';
import { MoreHorizontal, Plus } from 'lucide-react';
import { Button, Callout, CountUp, Menu, Switch, Tabs, TextButton, inputClass, selectClass, page as pg, useConfirm } from '@/components/ui';
import v from './vakil.module.css';

const TAX_URL = process.env.NEXT_PUBLIC_TAX_URL || 'http://localhost:8002';
const rs = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');
const num = (x: string) => Number(x.replace(/[, ]/g, '')) || 0;

// ------------------------------------------------------------------------------------------ ask about the law
interface Amendment { amend_id: string; action: string; old_words: string | null; new_text: string | null;
  status_for_tax_year: string; needs_verification: boolean }
interface Answer { prov_id: string; heading: string | null; pages: [number, number]; via: string; text: string;
  needs_verification: boolean; amendments: Amendment[] }
interface AskResult { question: string; tax_year: number; language: 'en' | 'ur' | 'roman'; searched_as: string | null;
  translate_error: string | null; grounded: boolean; answer: string | null; model: string | null;
  llm_error: string | null; answers: Answer[]; more: { prov_id: string; heading: string | null }[] }
interface Msg { role: 'user' | 'assistant'; text: string; res?: AskResult; error?: string }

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

/** The provisions an answer rests on: section, PDF pages, Finance Act / SRO changes and the law's own text. */
function Sources({ res, open }: { res: AskResult; open: boolean }) {
  return (
    <details open={open} className={v.sources}>
      <summary>
        {open ? 'The law Vakil found' : `The law this answer comes from (${res.answers.length})`}
      </summary>
      {res.answers.map((a, i) => (
        <article key={a.prov_id} className={v.prov}>
          <h3 className={v.provTitle}>{i === 0 ? 'Best match: ' : ''}{a.heading || a.prov_id}</h3>
          <div className={v.cite}><span className="mono">{cite(a.prov_id)}</span> · PDF page <span className="num">{a.pages[0]}{a.pages[1] !== a.pages[0] ? `–${a.pages[1]}` : ''}</span>
            {a.needs_verification && <span className={v.tag}>to verify</span>}</div>
          {a.amendments.filter((m) => m.status_for_tax_year !== 'future').map((m) => (
            <div key={m.amend_id} className={`${v.amend} ${v.inForce}`}>
              <b>In force for tax year {res.tax_year}:</b> {m.action}
              {m.old_words ? <> “{m.old_words}”</> : null}{m.new_text ? <> → “{m.new_text}”</> : null}
              <span className={v.muted}> ({m.amend_id}{m.needs_verification ? ', to verify' : ''})</span>
            </div>
          ))}
          <div className={v.law}>{a.text || '(no text)'}</div>
          {a.amendments.filter((m) => m.status_for_tax_year === 'future').map((m) => (
            <div key={m.amend_id} className={v.amend}>
              <b>Changes in a later tax year:</b> {m.action}
              {m.old_words ? <> “{m.old_words}”</> : null}{m.new_text ? <> → “{m.new_text}”</> : null}
              <span className={v.muted}> ({m.amend_id})</span>
            </div>
          ))}
        </article>
      ))}
    </details>
  );
}

function AskLaw() {
  const [q, setQ] = useState('');
  const [ty, setTy] = useState(2027);
  const [busy, setBusy] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [status, setStatus] = useState<{ kb: boolean; kb_error?: string; llm: { provider: string; model: string } | null } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLInputElement>(null);
  // Chat history: this account's chats in this browser; `current` is the open one (null: a new, unsaved chat).
  const [userId, setUserId] = useState<string | null>(null);
  const [chats, setChats] = useState<Chat<Msg>[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [confirm, confirmDialog] = useConfirm();

  useEffect(() => {
    fetch('/api/vakil/chat').then((r) => r.json()).then(setStatus).catch(() => setStatus(null));
    supabase.auth.getUser().then(({ data }) => {
      const id = data.user?.id ?? null;
      setUserId(id);
      if (id) {
        try { setChats(parseChats<Msg>(localStorage.getItem(chatsKey(id)))); } catch { /* storage blocked */ }
      }
    });
  }, []);

  /** Saves this chat (newest first) and shows what was actually kept. */
  function keep(id: string, list: Msg[], taxYear: number, from: Chat<Msg>[]) {
    const next = upsertChat(from, { id, taxYear, msgs: list.filter((m) => !m.error) });
    let store: Storage | null = null;
    try { store = userId ? localStorage : null; } catch { /* storage blocked */ }
    const saved = saveChats(store, userId ? chatsKey(userId) : '', next);
    setChats(saved);
    return saved;
  }

  function newChat() {
    if (busy) return;
    setCurrent(null); setMsgs([]); setQ('');
    box.current?.focus();
  }

  function openChat(c: Chat<Msg>) {
    if (busy) return;
    setCurrent(c.id); setMsgs(c.msgs); setTy(c.taxYear);
  }

  async function askToDelete(c: Chat<Msg>, origin: HTMLElement) {
    if (await confirm({ title: 'Delete this chat?', body: `“${c.title}” and Vakil's answers in it are removed from this browser.`, confirm: 'Delete', cancel: 'Keep', origin })) deleteChat(c.id);
  }

  function deleteChat(id: string) {
    let store: Storage | null = null;
    try { store = userId ? localStorage : null; } catch { /* storage blocked */ }
    setChats(saveChats(store, userId ? chatsKey(userId) : '', removeChat(chats, id)));
    if (current === id) { setCurrent(null); setMsgs([]); }
  }
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [msgs, busy]);

  async function ask(question: string) {
    const text = question.trim();
    if (text.length < 2 || busy) return;
    const history = msgs.filter((m) => !m.error).map((m) => ({ role: m.role, content: m.text }));
    const id = current ?? newChatId();
    if (!current) setCurrent(id);
    const asked: Msg[] = [...msgs, { role: 'user', text }];
    setMsgs(asked);
    const saved = keep(id, asked, ty, chats);
    setQ(''); setBusy(true);
    try {
      const r = await fetch('/api/vakil/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, tax_year: ty, history }) });
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
      const res = data as AskResult;
      const reply = res.answer
        ?? (res.answers.length ? 'Here is what the law says.' : 'Nothing in the law matched. Try other words or a section number.');
      const answered: Msg[] = [...asked, { role: 'assistant', text: reply, res }];
      setMsgs(answered);
      keep(id, answered, ty, saved);
    } catch (e) {
      setMsgs([...asked, { role: 'assistant', text: '', error: e instanceof Error ? e.message : String(e) }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={v.layout}>
      {confirmDialog}
      <aside className={v.side} aria-label="Your chats">
        <Button variant="secondary" block onClick={newChat} disabled={busy}><Plus size={16} aria-hidden />New chat</Button>
        <h2 className={v.sideHead}>Your chats</h2>
        {chats.length === 0 && <p className={v.muted}>Your questions and Vakil&apos;s answers are kept here.</p>}
        <ul className={v.chatList}>
          {chats.map((c) => (
            <li key={c.id} className={`${v.chatItem} ${c.id === current ? v.chatOn : ''}`}>
              <button className={v.chatOpen} onClick={() => openChat(c)} disabled={busy} aria-current={c.id === current ? 'true' : undefined}>
                <span className={v.chatTitle} dir="auto">{c.title}</span>
                <span className={v.chatDate} dir="ltr">{new Date(c.updated).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}
                  {' · '}{Math.ceil(c.msgs.length / 2)} {c.msgs.length > 2 ? 'questions' : 'question'}</span>
              </button>
              {!busy && (
                <Menu label={`Options for the chat "${c.title}"`} triggerClass={v.chatMore} trigger={<MoreHorizontal size={16} aria-hidden />}
                  items={[{ label: 'Delete chat', danger: true, onSelect: (t) => askToDelete(c, t) }]} />
              )}
            </li>
          ))}
        </ul>
        <p className={v.muted}>{userId ? 'Saved in this browser only, for your account.' : 'Log in to keep your chats.'}</p>
      </aside>
      <div className={v.chatMain}>
      <p className={v.intro}>Vakil answers from the Income Tax Ordinance 2001, the Income Tax Rules 2002 and the SROs
        of 2026, with the Finance Act 2026 changes marked, and shows you the law each answer comes from.
        This is information, not formal tax advice.</p>
      {status && (!status.kb || !status.llm) && (
        <Callout kind={status.kb ? 'info' : 'warning'} className={v.gap}>
          {!status.kb && <>The law knowledge base is not running ({status.kb_error}). Start it with <code>python kb_api.py --port 8010</code> in DRAG/sqlite_build. </>}
          {status.kb && !status.llm && <>No language model is set up, so Vakil shows the law itself without a written answer (see frontend/lib/llm.ts).</>}
        </Callout>
      )}

      {msgs.length === 0 && (
        <div className={v.empty}>
          <p className={v.emptyTitle}>Ask about the income tax law</p>
          <div className={`${v.examples} rise`}>
            {EXAMPLES.map((x) => <button key={x} className={v.chip} onClick={() => ask(x)}>{x}</button>)}
          </div>
        </div>
      )}

      <div className={v.thread}>
        {msgs.map((m, i) => m.role === 'user' ? (
          <div key={i} className={v.you} dir="auto">{m.text}</div>
        ) : (
          <div key={i} className={v.vakil}>
            <span className={v.by} aria-hidden>V</span>
            <div className={v.vakilBody}>
            {m.error ? <Callout kind="danger" role="alert" title="Vakil couldn't answer">{m.error}</Callout> : (
              <>
                <div className={v.answer} dir="auto">{m.text.replace(/\*\*/g, '')}</div>
                {m.res?.answer && <div className={v.speak}><SpeakButton text={m.res.answer} /></div>}
                {m.res?.searched_as && <p className={v.muted}>Searched the law in English as: {m.res.searched_as}</p>}
                {m.res?.translate_error && <p className={v.muted}>The question could not be translated for the search ({m.res.translate_error}), so it was searched as asked.</p>}
                {m.res?.llm_error && <p className={v.muted}>{m.res.llm_error}</p>}
                {m.res && m.res.answer && !m.res.grounded && <p className={v.warnLine}>Vakil is not sure these are the right provisions; check them below.</p>}
                {m.res && m.res.answers.length > 0 && <Sources res={m.res} open={!m.res.answer} />}
                {m.res && m.res.more.length > 0 && (
                  <p className={v.related}>Also related: {m.res.more.map((x) => (
                    <button key={x.prov_id} className={v.chip} onClick={() => ask(x.heading || x.prov_id)}>
                      {x.heading || x.prov_id}</button>))}
                  </p>
                )}
              </>
            )}
            </div>
          </div>
        ))}
        {busy && <div className={v.vakil}><span className={v.by} aria-hidden>V</span><div className={v.thinking} role="status"><i /><i /><i /><span>Vakil is looking in the law…</span></div></div>}
        <div ref={end} />
      </div>

      <form className={v.ask} onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input ref={box} className={`${inputClass} ${v.askInput}`} dir="auto" value={q} onChange={(e) => setQ(e.target.value)} disabled={busy}
          aria-label="Your question" placeholder="Ask in English, Urdu or Roman Urdu, or type a section number" />
        <select className={`${selectClass} ${v.year}`} aria-label="Tax year" value={ty} onChange={(e) => setTy(Number(e.target.value))}>
          <option value={2027}>Tax year 2027</option>
          <option value={2026}>Tax year 2026</option>
        </select>
        {/* Speak a question: the words are shown to check and correct, and nothing is sent until "Ask Vakil this".
            The audio stays in the browser; an Urdu question is translated to English for the search on the server. */}
        <VoiceButton assistant="vakil" onAsk={(text) => ask(text)} onTypeInstead={() => box.current?.focus()} disabled={busy} />
        <Button type="submit" disabled={q.trim().length < 2} busy={busy} busyLabel="Asking…">Ask</Button>
      </form>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ plan my taxes
interface Line { label: string; amount: number; ref: string }
interface Year { tax_year: number; projected: boolean; taxable_income: number; total_tax: number; vps_credit: number;
  donation_credit: number; share_tax: number; plot_tax: number; lines: Line[] }
interface Act { what: string; amount: number | null; why: string }
interface Summary { tax: number; shortfall_months: number; end_wealth: number; score: number }
interface Plan { model: string; starts: string; ends: string; plan: { month: string; tax_year: number; actions: Act[]; cash_after: number }[];
  years: Year[]; totals: Summary; compare: { do_nothing: Summary };
  saving_vs_doing_nothing: number; left_out: string[]; notes: string[] }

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
  const [planInput, setPlanInput] = useState<Record<string, unknown> | null>(null); // the profile the plan was made for
  const [open, setOpen] = useState<number | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  async function makeFiveYearPlan(e: React.FormEvent) {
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
      setPlanInput(body);
      setPlan(data);
    } catch (err) {
      setError(err instanceof TypeError ? `The tax service is not running at ${TAX_URL} (start services/planner).`
        : err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const money = (k: string, label: string, req = false) => (
    <label className={v.label}>{label}<span className={v.money}><span aria-hidden>Rs</span><input className="num" inputMode="numeric" value={f[k]} onChange={set(k)} required={req} placeholder="0" /></span></label>);
  const day = (k: string, label: string, req = false) => (
    <label className={v.label}>{label}<input className={inputClass} type="date" value={f[k]} onChange={set(k)} required={req} /></label>);
  const toggle = (k: keyof typeof has, label: string) => (
    <div className={v.check}><Switch id={`has-${k}`} checked={has[k]} onChange={(on) => setHas({ ...has, [k]: on })} /><label htmlFor={`has-${k}`}>{label}</label></div>);

  return (
    <>
      <p className={v.intro}>Tell Vakil about your money. It plans, month by month up to June 2031, when to pay into a
        pension fund, donate, pay Zakat and sell shares or a plot, so you pay less tax without running short of cash.
        The plan comes from a planner trained for this, refined by a search over whole plans; every tax figure in it comes from the tax calculator.</p>
      <form onSubmit={makeFiveYearPlan} className={v.form}>
        <h2 className={v.formH}>You</h2>
        <div className={v.grid}>
          <label className={v.label}>I am
            <select className={selectClass} value={f.kind} onChange={set('kind')}>
              <option value="salaried">Salaried</option>
              <option value="business">A business owner (sole proprietor)</option>
            </select>
          </label>
          {money('income', f.kind === 'salaried' ? 'Yearly salary (this tax year)' : 'Expected yearly profit (this tax year)', true)}
          {money('cash', 'Cash and bank balance today', true)}
          {money('monthly_expense', 'Ordinary spending per month', true)}
          <label className={v.label}>Expected yearly raise / growth (%)<input className={`${inputClass} num`} inputMode="decimal" value={f.raise_percent} onChange={set('raise_percent')} /></label>
          {money('vps_so_far', 'Already paid into a pension fund this tax year')}
        </div>

        <h2 className={v.formH}>What you plan to do</h2>
        <div className={v.section}>
          {toggle('donation', 'I plan to give a donation to an approved charity')}
          {has.donation && <div className={`${v.grid} ${v.reveal}`}>{money('donation_total', 'Total donation', true)}{day('donation_deadline', 'Must be paid by', true)}</div>}
        </div>
        <div className={v.section}>
          {toggle('zakat', 'I pay Zakat')}
          {has.zakat && <div className={`${v.grid} ${v.reveal}`}>{money('zakat_amount', 'Zakat each year', true)}{day('zakat_due', 'Next due date', true)}
            <label className={v.label}>Willing to pay up to this many months early<input className={`${inputClass} num`} inputMode="numeric" value={f.zakat_early_months} onChange={set('zakat_early_months')} /></label></div>}
        </div>
        <div className={v.section}>
          {toggle('shares', 'I hold listed shares (bought on or after 1 July 2022)')}
          {has.shares && <div className={`${v.grid} ${v.reveal}`}>{day('shares_acquired', 'Bought on', true)}{money('shares_cost', 'Cost', true)}
            {money('shares_value', 'Worth today', true)}</div>}
        </div>
        <div className={v.section}>
          {toggle('plot', 'I own an open plot (bought by 30 June 2024)')}
          {has.plot && <div className={`${v.grid} ${v.reveal}`}>{day('plot_acquired', 'Bought on', true)}{money('plot_cost', 'Cost', true)}
            {money('plot_value', 'Worth today', true)}{day('plot_sell_by', 'Must be sold by (optional)')}</div>}
        </div>
        <div className={v.section}>
          <p className={v.billsH}>Big bills you know are coming (school fees, a wedding, a car)</p>
          {bills.map((b, i) => (
            <div key={i} className={`${v.row} ${v.reveal}`}>
              <label className={v.label}>Date<input className={inputClass} type="date" value={b.date} onChange={(e) => setBills(bills.map((x, j) => j === i ? { ...x, date: e.target.value } : x))} /></label>
              <label className={v.label}>Amount<span className={v.money}><span aria-hidden>Rs</span><input className="num" inputMode="numeric" value={b.amount} placeholder="0" onChange={(e) => setBills(bills.map((x, j) => j === i ? { ...x, amount: e.target.value } : x))} /></span></label>
              <TextButton tone="danger" onClick={() => setBills(bills.filter((_, j) => j !== i))}>Remove</TextButton>
            </div>
          ))}
          <Button variant="quiet" size="sm" onClick={() => setBills([...bills, { date: '', amount: '' }])}><Plus size={15} aria-hidden />Add a bill</Button>
        </div>
        <div className={v.formFoot}>
          <Button type="submit" size="lg" busy={busy} busyLabel="Planning… (about 20 seconds)">Make my plan</Button>
        </div>
      </form>
      {error && <Callout kind="danger" role="alert" title="No plan this time" className={v.gap}>{error}</Callout>}
      {plan && <div style={{ scrollMarginTop: 'calc(var(--shell-h, 0px) + 16px)' }} ref={(el) => { if (el && !el.dataset.seen) { el.dataset.seen = '1'; el.scrollIntoView({ behavior: 'smooth', block: 'start' }); } }}>
        <PlanView plan={plan} input={planInput} open={open} setOpen={setOpen} /></div>}
    </>
  );
}

/** "What this plan does for you": the plan's decisions in plain words (app/api/vakil/plan-explain, Gemini or the
 *  configured model, from the plan's own facts only). */
function PlanExplain({ plan, input }: { plan: Plan; input: Record<string, unknown> | null }) {
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!input) return;
    let live = true;
    fetch('/api/vakil/plan-explain', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ input, plan }) })
      .then((r) => r.json()).then((d) => { if (live) { if (d.text) setText(d.text); else setFailed(true); } })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [plan, input]);
  if (failed || !input) return null;
  const lines = (text ?? '').split('\n').map((l) => l.trim()).filter(Boolean);
  const points = lines.filter((l) => /^[-•*]\s/.test(l)).map((l) => l.replace(/^[-•*]\s+/, '').replace(/\*\*/g, ''));
  const prose = lines.filter((l) => !/^[-•*]\s/.test(l)).map((l) => l.replace(/\*\*/g, ''));
  return (
    <section className={v.explain} aria-live="polite">
      <h2 className={v.explainH}>What this plan does for you</h2>
      {text === null ? <div className={v.thinking} role="status"><i /><i /><i /><span>Explaining your plan…</span></div> : (
        <>
          {prose.slice(0, 1).map((t, i) => <p key={i} className={v.explainLead}>{t}</p>)}
          {points.length > 0 && <ul>{points.map((t, i) => <li key={i}>{t}</li>)}</ul>}
          {prose.slice(1).map((t, i) => <p key={i} className={v.muted}>{t}</p>)}
        </>
      )}
    </section>
  );
}

function PlanView({ plan, input, open, setOpen }: { plan: Plan; input: Record<string, unknown> | null; open: number | null; setOpen: (n: number | null) => void }) {
  return (
    <>
      <section className={v.planHero}>
        <div>
          <p className={v.planLabel}>Tax from {monthName(plan.starts)} to {monthName(plan.ends)} with this plan</p>
          <p className={v.big}><CountUp value={plan.totals.tax} /></p>
        </div>
        <dl className={v.stats}>
          <div><dt>If you do nothing</dt><dd className="num">{rs(plan.compare.do_nothing.tax)}</dd></div>
          <div><dt>You save</dt><dd className="num">{rs(plan.saving_vs_doing_nothing)}</dd></div>
          <div><dt>Months short of cash</dt><dd className="num">{plan.totals.shortfall_months}</dd></div>
        </dl>
        {plan.left_out.length > 0 && <p className={v.leftOut}>Left out of the plan: {plan.left_out.join('; ')}.</p>}
      </section>

      <PlanExplain plan={plan} input={input} />

      <section className={pg.section}>
        <div className={pg.sectionHead}><h2 className={pg.h2}>What to do, and when</h2></div>
        {plan.plan.length === 0 && <p className={v.muted}>Nothing to do: no step lowers your tax without risking your cash.</p>}
        <ol className={v.timeline}>
          {plan.plan.map((p) => (
            <li key={p.month}>
              <span className={v.month}>{monthName(p.month)}</span>
              <div className={v.acts}>{p.actions.map((a, i) => (
                <div key={i} className={v.act}><span className={v.actWhat}>{ACT[a.what] ?? a.what}{a.amount ? <>: <span className="num">{rs(a.amount)}</span></> : ''}</span><span className={v.actWhy}>{a.why}</span></div>))}</div>
              <span className={v.cashAfter}>cash after<br /><span className="num">{rs(p.cash_after)}</span></span>
            </li>
          ))}
        </ol>
      </section>

      <section className={pg.section}>
        <div className={pg.sectionHead}><h2 className={pg.h2}>Tax each year</h2></div>
        <div className={pg.tableWrap}>
          <table className={pg.ledger}><tbody>
            {plan.years.map((y) => (
              <tr key={y.tax_year}>
                <td>Tax year <span className="num">{y.tax_year}</span>{y.projected && <span className={v.tag}>projected: law assumed unchanged</span>}
                  <div><TextButton tone="muted" aria-expanded={open === y.tax_year} onClick={() => setOpen(open === y.tax_year ? null : y.tax_year)}>
                    {open === y.tax_year ? 'Hide working' : 'Show working'}</TextButton></div>
                  {open === y.tax_year && (
                    <table className={`${pg.ledger} ${v.working}`}><tbody>
                      {y.lines.map((l, i) => <tr key={i}><td>{l.label} <span className={`${v.muted} mono`}>{l.ref}</span></td><td className={`${pg.fig} num`}>{rs(l.amount)}</td></tr>)}
                    </tbody></table>)}
                </td>
                <td className={`${pg.fig} num`}>{rs(y.total_tax)}</td>
              </tr>
            ))}
          </tbody></table>
        </div>
      </section>
      <ul className={v.notes}>{plan.notes.map((n) => <li key={n}>{n}</li>)}<li>Planner: {plan.model}.</li></ul>
    </>
  );
}

// ------------------------------------------------------------------------------------------ page
export default function VakilPage() {
  const [tab, setTab] = useState<'law' | 'plan'>('law');
  return (
    <main className={`${pg.page} ${pg.wide}`}>
      <header className={pg.head}>
        <div className={pg.headText}>
          <span className={pg.eyebrow}>Vakil <span className="ur" lang="ur">وکیل</span></span>
          <h1 className={pg.h1}>Your tax lawyer</h1>
          <p className={pg.lede}>Ask what the law says, or get a plan to pay less tax legally over the next few years.</p>
        </div>
      </header>
      <Tabs label="Vakil" variant="segmented" value={tab} onChange={setTab}
        items={[{ key: 'law', label: 'Ask about the law' }, { key: 'plan', label: 'Plan my taxes' }]} />
      <div key={tab} className={v.tabBody}>{tab === 'law' ? <AskLaw /> : <PlanTaxes />}</div>
    </main>
  );
}
