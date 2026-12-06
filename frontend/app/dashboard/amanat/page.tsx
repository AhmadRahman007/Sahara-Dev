// FILE: frontend/app/dashboard/amanat/page.tsx | AMANAT: WHERE TO KEEP AND GROW YOUR MONEY
// SAHARA's fourth assistant (savings and investment guide). Everything comes from the Amanat service (services/amanat,
// lib/amanat.ts), which re-checks National Savings, SBP, bank rate sheets, PSX and the CDA list every morning.
//  - Ask Amanat: a chat. The language model only explains what the service's tools return (rates with dates and
//    sources, tax rules with sections, plans worked out in code). Chats are kept in this browser, per account.
//  - My plan: the user's numbers go to the planner (code, not AI): emergency fund first, the s.63 VPS credit, then
//    products matched to when the money is needed, with profit after tax. "Explain in chat" sends that exact plan.
//  - Today's rates, Safety checks (housing scheme lists, investment offers) and Data sources (freshness, rate
//    changes, the weekly MUFAP import, since MUFAP blocks scripts).
'use client';

import { useEffect, useImperativeHandle, useRef, useState, type Ref } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { newChatId, parseChats, removeChat, saveChats, upsertChat, type Chat } from '@/lib/vakil/chats';
import {
  AMANAT_URL, CATEGORIES, GOALS, RATE_KIND, ago, amanat, amanatChatsKey, pct, fig, rs, tenure,
  type Benchmark, type Bucket, type OfferResult, type Option, type Plan, type Profile, type SchemeResult, type Status,
} from '@/lib/amanat';
import Markdown from '@/components/Markdown';
import s from '../chat/sahara.module.css';
import v from '../vakil/vakil.module.css';
import a from './amanat.module.css';

type Tab = 'ask' | 'plan' | 'rates' | 'checks' | 'data';
interface Msg { role: 'user' | 'assistant'; text: string; error?: string; plan?: boolean }

const EXAMPLES = [
  'Behbood certificate kya hai aur us par tax kitna hai?',
  'Money market fund vs bank savings account',
  'How can a pension fund (VPS) save me tax?',
  'Which Shariah-compliant options can I withdraw anytime?',
  'Mere paas 5 lakh hain, 2 saal baad zaroorat hogi. Kahan rakhun?',
  'What changed in National Savings rates recently?',
];

// ------------------------------------------------------------------------------------------ ask Amanat
export interface AskHandle { ask: (text: string, profile?: Profile) => void }

function Ask({ handle, status }: { handle: Ref<AskHandle>; status: Status | null }) {
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [userId, setUserId] = useState<string | null>(null);
  const [chats, setChats] = useState<Chat<Msg>[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLInputElement>(null);

  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      const id = data.user?.id ?? null;
      setUserId(id);
      if (id) {
        try { setChats(parseChats<Msg>(localStorage.getItem(amanatChatsKey(id)))); } catch { /* storage blocked */ }
      }
    });
  }, []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [msgs, busy]);

  function keep(id: string, list: Msg[], from: Chat<Msg>[]) {
    const next = upsertChat(from, { id, taxYear: 2027, msgs: list.filter((m) => !m.error) });
    let store: Storage | null = null;
    try { store = userId ? localStorage : null; } catch { /* storage blocked */ }
    const saved = saveChats(store, userId ? amanatChatsKey(userId) : '', next);
    setChats(saved);
    return saved;
  }

  function newChat() {
    if (busy) return;
    setCurrent(null); setMsgs([]); setQ(''); setConfirmDelete(null);
    box.current?.focus();
  }

  function deleteChat(id: string) {
    let store: Storage | null = null;
    try { store = userId ? localStorage : null; } catch { /* storage blocked */ }
    setChats(saveChats(store, userId ? amanatChatsKey(userId) : '', removeChat(chats, id)));
    setConfirmDelete(null);
    if (current === id) { setCurrent(null); setMsgs([]); }
  }

  async function ask(question: string, profile?: Profile) {
    const text = question.trim();
    if (text.length < 2 || busy) return;
    // A plan from the form starts a fresh chat, so its numbers are not mixed with an older conversation.
    const base = profile ? [] : msgs.filter((m) => !m.error);
    const id = profile || !current ? newChatId() : current;
    setCurrent(id);
    const asked: Msg[] = [...base, { role: 'user', text, plan: !!profile }];
    setMsgs(asked);
    const saved = keep(id, asked, chats);
    setQ(''); setBusy(true);
    try {
      const messages = asked.map((m) => ({ role: m.role, content: m.text }));
      const data = await amanat<{ reply: string }>('/api/chat', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(profile ? { messages, profile } : { messages }),
      });
      const answered: Msg[] = [...asked, { role: 'assistant', text: data.reply || 'Sorry, there was no answer.' }];
      setMsgs(answered);
      keep(id, answered, saved);
    } catch (e) {
      setMsgs([...asked, { role: 'assistant', text: '', error: e instanceof Error ? e.message : String(e) }]);
    } finally {
      setBusy(false);
    }
  }

  // "Explain this plan in chat" (from the My plan tab) calls ask() through this handle
  useImperativeHandle(handle, () => ({ ask }));

  return (
    <div className={v.layout}>
      <aside className={v.side} aria-label="Your chats">
        <button className={s.primary} onClick={newChat} disabled={busy}>New chat</button>
        <div className={v.sideHead}>Your chats</div>
        {chats.length === 0 && <p className={s.muted}>Your questions and Amanat&apos;s answers are kept here.</p>}
        <ul className={v.chatList}>
          {chats.map((c) => (
            <li key={c.id} className={`${v.chatItem} ${c.id === current ? v.chatOn : ''} ${confirmDelete === c.id ? v.chatAsking : ''}`}>
              <div className={v.chatRow}>
                <button className={v.chatOpen} onClick={() => { if (!busy) { setCurrent(c.id); setMsgs(c.msgs); setConfirmDelete(null); } }} disabled={busy}>
                  <span className={v.chatTitle} dir="auto">{c.title}</span>
                  <span className={v.chatDate} dir="ltr">{new Date(c.updated).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}
                    {' · '}{Math.ceil(c.msgs.length / 2)} {c.msgs.length > 2 ? 'questions' : 'question'}</span>
                </button>
                {confirmDelete !== c.id && (
                  <button className={v.chatDelete} onClick={() => setConfirmDelete(c.id)} disabled={busy}
                    aria-label={`Delete the chat "${c.title}"`}>Delete</button>
                )}
              </div>
              {confirmDelete === c.id && (
                <div className={v.chatConfirm} role="group" aria-label="Confirm delete">
                  <span>Delete this chat?</span>
                  <div className={v.chatConfirmButtons}>
                    <button className={v.chatConfirmYes} onClick={() => deleteChat(c.id)}>Delete</button>
                    <button className={v.chatConfirmNo} onClick={() => setConfirmDelete(null)} autoFocus>Keep</button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
        <p className={s.muted}>{userId ? 'Saved in this browser only, for your account.' : 'Log in to keep your chats.'}</p>
      </aside>
      <div className={v.chatMain}>
        <p className={s.note}>Amanat explains National Savings, bank deposits, mutual funds and pension funds from rates it
          re-checks every morning, with the date and source of every number, and how each is taxed. It is information,
          not licensed financial advice.</p>
        {status && !status.chat_enabled && (
          <p className={s.muted}>No language model is set up (SAHARA_LLM_* in frontend/.env.local, the same as Vakil), so the
            chat is off. My plan, Today&apos;s rates and the safety checks still work.</p>
        )}
        {msgs.length === 0 && (
          <div className={v.examples}>
            {EXAMPLES.map((x) => <button key={x} className={v.chip} onClick={() => ask(x)} dir="auto">{x}</button>)}
          </div>
        )}
        <div className={v.thread}>
          {msgs.map((m, i) => m.role === 'user' ? (
            <div key={i} className={v.you} dir="auto">{m.text}</div>
          ) : (
            <div key={i} className={v.vakil}>
              {m.error ? <p className={s.error}>{m.error}</p> : <Markdown text={m.text} className={a.md} />}
            </div>
          ))}
          {busy && <div className={v.vakil}><span className={s.muted}>Amanat is reading the latest rates…</span></div>}
          <div ref={end} />
        </div>
        <form className={v.ask} onSubmit={(e) => { e.preventDefault(); ask(q); }}>
          <input ref={box} className={v.input} dir="auto" value={q} onChange={(e) => setQ(e.target.value)} disabled={busy}
            placeholder="Ask in English, Urdu or Roman Urdu, or tell Amanat what you can save" />
          <button className={s.primary} disabled={busy || q.trim().length < 2}>{busy ? 'Asking…' : 'Ask'}</button>
        </form>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ my plan
const START = { monthly_income: '', monthly_spare: '', savings_now: '', age: '', goal: 'long', risk: 'medium',
  horizon_years: '', annual_taxable_salary: '' };
const num = (x: string) => Number(String(x).replace(/[, ]/g, '')) || 0;

function profileText(p: Profile) {
  const goal = GOALS.find((g) => g.value === p.goal)?.label.toLowerCase() ?? p.goal;
  return `Explain my savings plan. I take home ${rs(p.monthly_income)} a month, can save ${rs(p.monthly_spare)} a month, `
    + `have ${rs(p.savings_now)} saved, I'm ${p.age}, goal: ${goal}${p.horizon_years ? ` in ${p.horizon_years} years` : ''}, `
    + `risk: ${p.risk}${p.shariah ? ', Shariah-compliant only' : ''}, ${p.filer ? 'tax filer' : 'not a filer'}`
    + `${p.only_earner ? ', only earner' : ''}${p.special.length ? ', ' + p.special.join(', ') : ''}`
    + `${p.annual_taxable_salary ? `, taxable salary ${rs(p.annual_taxable_salary)} a year` : ''}.`;
}

function PlanTab({ onExplain, chatEnabled }: { onExplain: (text: string, p: Profile) => void; chatEnabled: boolean }) {
  const [f, setF] = useState(START);
  const [flags, setFlags] = useState({ shariah: false, filer: true, only_earner: false, widow: false, disabled: false, pensioner: false });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const set = (k: keyof typeof START) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const flag = (k: keyof typeof flags, label: string) => (
    <label className={v.check}><input type="checkbox" checked={flags[k]} onChange={(e) => setFlags({ ...flags, [k]: e.target.checked })} />{label}</label>);

  async function run(e: React.FormEvent) {
    e.preventDefault();
    const p: Profile = {
      monthly_income: num(f.monthly_income), monthly_spare: num(f.monthly_spare), savings_now: num(f.savings_now),
      age: num(f.age) || 30, goal: f.goal, risk: f.risk, shariah: flags.shariah, filer: flags.filer,
      only_earner: flags.only_earner, special: (['widow', 'disabled', 'pensioner'] as const).filter((k) => flags[k]),
      ...(num(f.horizon_years) ? { horizon_years: num(f.horizon_years) } : {}),
      ...(num(f.annual_taxable_salary) ? { annual_taxable_salary: num(f.annual_taxable_salary) } : {}),
    };
    setBusy(true); setError(null); setPlan(null);
    try {
      setPlan(await amanat<Plan>('/api/plan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(p) }));
      setProfile(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const money = (k: keyof typeof START, label: string, req = false) => (
    <label>{label}<input inputMode="numeric" value={f[k]} onChange={set(k)} required={req} placeholder="Rs" /></label>);

  return (
    <>
      <p className={s.note}>Tell Amanat what you earn and what you can put aside. The split and every number are worked out
        by code from today&apos;s published rates; nothing here is guessed by AI.</p>
      <form onSubmit={run} className={s.card}>
        <div className={s.h2}>Your money</div>
        <div className={v.grid}>
          {money('monthly_income', 'Take-home pay per month', true)}
          {money('monthly_spare', 'What you can save each month', true)}
          {money('savings_now', 'Savings you already have')}
          <label>Age<input inputMode="numeric" value={f.age} onChange={set('age')} required placeholder="e.g. 28" /></label>
          <label>What is the money for?
            <select value={f.goal} onChange={set('goal')}>{GOALS.map((g) => <option key={g.value} value={g.value}>{g.label}</option>)}</select>
          </label>
          <label>In how many years will you need it? (optional)
            <input inputMode="decimal" value={f.horizon_years} onChange={set('horizon_years')} placeholder="e.g. 3" />
          </label>
          <label>Ups and downs in value are…
            <select value={f.risk} onChange={set('risk')}>
              <option value="low">Not OK: keep it safe</option>
              <option value="medium">OK in small amounts</option>
              <option value="high">OK for higher growth</option>
            </select>
          </label>
          {money('annual_taxable_salary', 'Gross taxable salary per year (optional, for the pension tax credit)')}
        </div>
        <div className={v.section}>
          <div className={a.flags}>
            {flag('shariah', 'Shariah-compliant only')}{flag('filer', "I'm a tax filer (on the ATL)")}
            {flag('only_earner', 'Only earner at home')}{flag('widow', 'Widow')}
            {flag('disabled', 'Person with disability')}{flag('pensioner', 'Government pensioner')}
          </div>
        </div>
        <div className={s.actions}>
          <button className={s.primary} disabled={busy}>{busy ? 'Working it out…' : 'Make my plan'}</button>
        </div>
      </form>
      {error && <p className={s.error}>{error}</p>}
      {plan && profile && <PlanView plan={plan} onExplain={chatEnabled ? () => onExplain(profileText(profile), profile) : undefined} />}
    </>
  );
}

function BucketCard({ b, months }: { b: Bucket; months: number }) {
  const p = b.projection;
  return (
    <div className={a.bucket}>
      <div className={a.bucketHead}>
        <span className={a.bucketTitle}>{b.title}</span>
        {b.product?.stale ? <span className={v.tag}>snapshot</span> : null}
      </div>
      <div className={a.amount}>{rs(b.monthly)}<span> / month</span></div>
      {b.monthly_later !== b.monthly && <div className={s.muted}>then {rs(b.monthly_later)} / month once the emergency fund is full</div>}
      {b.lump > 0 && <div className={s.muted}>+ {rs(b.lump)} from your savings now</div>}
      <p className={a.why}>{b.why}</p>
      <table className={a.kv}><tbody>
        <tr><td>Return used</td><td>{pct(b.rate)}</td></tr>
        <tr><td colSpan={2} className={s.muted}>{b.rate_source}</td></tr>
        <tr><td>Tax on profit</td><td>{b.key === 'vps' ? 'tax credit, below' : pct(b.tax_rate)}</td></tr>
        {p ? <>
          <tr><td>You put in ({months} months)</td><td>{rs(b.contributed)}</td></tr>
          <tr><td>Profit after tax</td><td><strong>{rs(p.profit_after_tax)}</strong></td></tr>
        </> : <tr><td colSpan={2} className={s.muted}>{b.projection_note}</td></tr>}
        {b.credit && <tr><td>Pension tax credit a year</td><td><strong>{rs(b.credit.credit)}</strong></td></tr>}
      </tbody></table>
      {b.examples && b.examples.length > 0 && (
        <div className={a.examples}>
          <div className={s.muted}>Examples (last 1-year return):</div>
          {b.examples.map((e) => <div key={e.id} className={a.example}><span>{e.name}</span><span>{pct(e.rate)}</span></div>)}
        </div>
      )}
      <div className={s.muted} style={{ marginTop: 8 }}>Tax rule: {b.tax_rule}</div>
    </div>
  );
}

function PlanView({ plan, onExplain }: { plan: Plan; onExplain?: () => void }) {
  return (
    <>
      <div className={s.card}>
        <div className={s.h2}>Your plan: {plan.goal}</div>
        <p className={s.why}>Over {plan.horizon_months} months. Emergency fund: {rs(plan.emergency.target)} ({plan.emergency.months_of_expenses} months
          of {rs(plan.emergency.monthly_expenses)} spending){plan.phases.months_until_emergency_fund_full
          ? `, full after about ${plan.phases.months_until_emergency_fund_full} months` : ''}. SBP policy rate: {pct(plan.policy_rate)}.</p>
        <div className={v.stats}>
          <div className={v.stat}><span>Saved each month now</span>{rs(plan.totals.monthly)}</div>
          <div className={v.stat}><span>You put in, {plan.horizon_months} months</span>{rs(plan.totals.contributed)}</div>
          <div className={v.stat}><span>Profit after tax*</span>{rs(plan.totals.profit_after_tax_fixed_parts)}</div>
        </div>
        <p className={s.muted} style={{ marginTop: 8 }}>* National Savings, bank and fund parts; no forecast is made for shares.
          {plan.nonfiler_extra_tax ? ` A non-filer pays about ${rs(plan.nonfiler_extra_tax)} more tax on this plan.` : ''}</p>
        {onExplain && <div className={s.actions}><button className={s.primary} onClick={onExplain}>Explain this plan in chat</button></div>}
      </div>
      <div className={a.buckets}>{plan.buckets.map((b) => <BucketCard key={b.key} b={b} months={plan.horizon_months} />)}</div>
      {plan.warnings.length > 0 && (
        <div className={`${s.card} ${s.warnCard}`}>
          <div className={s.h2}>Keep in mind</div>
          <ul className={s.list}>{plan.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      )}
      <p className={s.note}>{plan.disclaimer} {plan.slabs_source}</p>
    </>
  );
}

// ------------------------------------------------------------------------------------------ today's rates
function Rates() {
  const [cat, setCat] = useState('');
  const [text, setText] = useState('');
  const [shariah, setShariah] = useState(false);
  const [rows, setRows] = useState<Option[] | null>(null);
  const [marks, setMarks] = useState<Benchmark[]>([]);
  const [error, setError] = useState<string | null>(null);

  function load(c = cat, sh = shariah) {
    const u = new URLSearchParams({ limit: '1500' });
    if (c) u.set('category', c);
    if (text.trim()) u.set('q', text.trim());
    if (sh) u.set('shariah', 'true');
    return amanat<{ options: Option[] }>(`/api/options?${u}`)
      .then((r) => { setError(null); setRows(r.options); })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }
  useEffect(() => {
    load();
    amanat<{ benchmarks: Benchmark[] }>('/api/benchmarks').then((r) => setMarks(r.benchmarks)).catch(() => setMarks([]));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const MARKS = ['policy_rate', 'kse100', 'kse100_1y', 'gold_tola_24k'];
  const shown = MARKS.map((k) => marks.find((m) => m.key === k)).filter((m): m is Benchmark => !!m);

  return (
    <>
      {shown.length > 0 && (
        <div className={a.marks}>
          {shown.map((m) => (
            <div key={m.key} className={a.mark}>
              <div className={s.muted}>{m.label}</div>
              <strong>{fig(m.value, m.unit)}</strong>{m.stale ? <span className={v.tag}>old</span> : null}
              <div className={s.muted}>{m.as_of ?? ''}{m.source_url && <> · <a href={m.source_url} target="_blank" rel="noopener noreferrer">source</a></>}</div>
            </div>
          ))}
        </div>
      )}
      <form className={a.filters} onSubmit={(e) => { e.preventDefault(); load(); }}>
        <select className={v.input} value={cat} onChange={(e) => { setCat(e.target.value); load(e.target.value); }} aria-label="Type">
          <option value="">All types</option>
          {Object.entries(CATEGORIES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <input className={v.input} value={text} onChange={(e) => setText(e.target.value)} placeholder="Name or provider, e.g. Meezan" />
        <label className={v.check}><input type="checkbox" checked={shariah}
          onChange={(e) => { setShariah(e.target.checked); load(cat, e.target.checked); }} />Shariah only</label>
        <button className={s.primary}>Show</button>
      </form>
      {error && <p className={s.error}>{error}</p>}
      {rows && (
        <div className={a.tableWrap}>
          <table className={a.rates}>
            <thead><tr><th>Product</th><th>Provider</th><th>Type</th><th>Rate a year</th><th>Lock-in</th><th>Rate from</th><th></th></tr></thead>
            <tbody>
              {rows.map((o) => (
                <tr key={o.id}>
                  <td>{o.name}{o.shariah ? <span className={a.sh}>Shariah</span> : null}{o.stale ? <span className={v.tag}>old</span> : null}
                    {o.eligibility && o.eligibility !== 'Any Pakistani' && <div className={s.muted}>{o.eligibility}</div>}</td>
                  <td>{o.provider}</td>
                  <td>{CATEGORIES[o.category] ?? o.category}</td>
                  <td><strong>{pct(o.rate)}</strong><div className={s.muted}>{RATE_KIND[o.rate_kind ?? ''] ?? ''}</div></td>
                  <td>{tenure(o.tenure_months)}</td>
                  <td>{o.as_of ?? '–'}<div className={s.muted}>checked {o.checked ?? '–'}</div></td>
                  <td>{o.source_url && <a href={o.source_url} target="_blank" rel="noopener noreferrer">source</a>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length === 0 && <p className={s.muted}>Nothing matches.</p>}
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------------------------------------------ safety checks
function Checks() {
  const [name, setName] = useState('');
  const [scheme, setScheme] = useState<SchemeResult | null>(null);
  const [offerText, setOfferText] = useState('');
  const [company, setCompany] = useState('');
  const [offer, setOffer] = useState<OfferResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function checkScheme(e: React.FormEvent) {
    e.preventDefault();
    if (name.trim().length < 3) return;
    try { setError(null); setScheme(await amanat<SchemeResult>(`/api/scheme?name=${encodeURIComponent(name.trim())}`)); }
    catch (err) { setError(err instanceof Error ? err.message : String(err)); }
  }
  async function checkOffer(e: React.FormEvent) {
    e.preventDefault();
    if (offerText.trim().length < 5) return;
    try {
      setError(null);
      setOffer(await amanat<OfferResult>('/api/offer', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ description: offerText, company: company.trim() || null }) }));
    } catch (err) { setError(err instanceof Error ? err.message : String(err)); }
  }

  return (
    <>
      {error && <p className={s.error}>{error}</p>}
      <form className={s.card} onSubmit={checkScheme}>
        <div className={s.h2}>Is this housing scheme on an authority&apos;s list?</div>
        <p className={s.why}>Amanat matches the name against the development authorities&apos; own lists (CDA for Islamabad). Not being
          listed is not approval: always ask the authority for the scheme&apos;s NOC and approved layout plan before paying.</p>
        <div className={v.ask}>
          <input className={v.input} value={name} onChange={(e) => setName(e.target.value)} placeholder="Scheme name, e.g. Gulberg Town" />
          <button className={s.primary}>Check</button>
        </div>
        {scheme && scheme.ok && (
          <div style={{ marginTop: 12 }}>
            {scheme.matches.length ? scheme.matches.map((m) => (
              <div key={m.name + m.location} className={a.flag}>
                <strong>{m.name}</strong>{m.location ? `, ${m.location}` : ''}<br />
                Listed as <strong>{m.status}</strong> by {m.authority} ({m.city}) · list read {m.list_date}{m.snapshot ? ' (snapshot)' : ''} ·{' '}
                <a href={m.source_url} target="_blank" rel="noopener noreferrer">source</a>
              </div>
            )) : <div className={a.clear}>No match for &ldquo;{name}&rdquo;.</div>}
            {scheme.notes.map((n) => <p key={n} className={s.muted}>{n}</p>)}
            <p className={s.muted}>Lists checked: {scheme.lists_checked.map((c) => `${c.authority} (${c.schemes})`).join(', ') || 'none'}
              {scheme.authorities_not_loaded.length ? `. Not loaded yet: ${scheme.authorities_not_loaded.join(', ')}` : ''}.</p>
          </div>
        )}
      </form>
      <form className={s.card} onSubmit={checkOffer}>
        <div className={s.h2}>Check an investment offer</div>
        <p className={s.why}>Paste what someone is offering you (a WhatsApp message, an ad). Amanat looks for the signs of
          fraud SECP warns about and checks SECP&apos;s list of companies in unauthorised business.</p>
        <div className={v.grid}>
          <label>Company or person (optional)<input value={company} onChange={(e) => setCompany(e.target.value)} /></label>
        </div>
        <textarea className={a.textarea} dir="auto" value={offerText} onChange={(e) => setOfferText(e.target.value)}
          placeholder="e.g. Invest 1 lakh, get 8% monthly profit, guaranteed. Refer 5 friends for a bonus." />
        <div className={s.actions}><button className={s.primary}>Check offer</button></div>
        {offer && (
          <div style={{ marginTop: 12 }}>
            {offer.red_flags.length ? offer.red_flags.map((f) => <div key={f} className={a.flag}>{f}</div>)
              : <div className={a.clear}>No common warning signs in this text. That does not make it safe.</div>}
            {offer.secp_list_matches.map((m) => (
              <div key={m.name} className={a.flag}>On SECP&apos;s list of entities in unauthorised business: <strong>{m.name}</strong>{' '}
                <a href={m.source_url} target="_blank" rel="noopener noreferrer">source</a></div>
            ))}
            {!offer.secp_list_loaded && <p className={s.muted}>SECP&apos;s list could not be loaded (SECP blocks scripts).</p>}
            <p className={s.muted}>{offer.advice}</p>
          </div>
        )}
      </form>
    </>
  );
}

// ------------------------------------------------------------------------------------------ data sources
function Data({ status, reload }: { status: Status | null; reload: () => Promise<Status | null> }) {
  const [msg, setMsg] = useState<string | null>(null);
  const [bankMsg, setBankMsg] = useState<string | null>(null);
  const [bankKey, setBankKey] = useState('hbl');
  const file = useRef<HTMLInputElement>(null);
  const bankFile = useRef<HTMLInputElement>(null);
  if (!status) return <p className={s.muted}>Loading…</p>;
  const rows: Record<string, { n: number; stale: number }> = {};
  for (const t of status.tables) {
    const r = (rows[t.source] ||= { n: 0, stale: 0 });
    r.n += t.n; r.stale += t.stale || 0;
  }
  const rf = status.refresh;
  const mufap = status.sources.find((x) => x.source === 'mufap');

  async function checkNow() {
    await amanat('/api/refresh', { method: 'POST' });
    setMsg('Checking all sources… this takes about a minute.');
    for (let i = 0; i < 40; i++) {
      await new Promise((r) => setTimeout(r, 4000));
      const st = await reload();
      if (st && !st.refresh.running) { setMsg('Done.'); return; }
    }
  }
  async function importMufap() {
    const f = file.current?.files?.[0];
    if (!f) { setMsg('Choose the saved MUFAP page first.'); return; }
    setMsg('Importing…');
    try {
      const r = await amanat<{ funds: number }>('/api/mufap-import', { method: 'POST', headers: { 'x-filename': f.name }, body: f });
      setMsg(`Imported ${r.funds} funds.`);
      reload();
    } catch (e) { setMsg(e instanceof Error ? e.message : String(e)); }
  }

  async function importBank() {
    const f = bankFile.current?.files?.[0];
    if (!f) { setBankMsg("Choose the bank's saved rate sheet first."); return; }
    setBankMsg('Importing…');
    try {
      const r = await amanat<{ products: number }>(`/api/bank-import?bank=${encodeURIComponent(bankKey)}`, { method: 'POST', body: f });
      setBankMsg(`Imported ${r.products} products.`);
      reload();
    } catch (e) { setBankMsg(e instanceof Error ? e.message : String(e)); }
  }
  const banks = status.banks ?? [];

  return (
    <>
      <p className={s.note}>Amanat re-checks its sources {rf.auto ? <>every morning at 7:00 while it runs{rf.next_run_at ? <> (next: {rf.next_run_at.replace('T', ' ')})</> : null}</>
        : 'only when you press the button (automatic checks are off)'}. A source that fails keeps its last good figures, marked old.
        {rf.last_run_at && <> Last check: {new Date(rf.last_run_at).toLocaleString('en-GB')} ({rf.trigger}).</>}</p>
      <div className={s.card}>
        <table className={a.rates}>
          <thead><tr><th>Source</th><th>Rows</th><th>Last successful check</th><th>Latest change</th></tr></thead>
          <tbody>
            {status.sources.map((x) => {
              const r = rows[x.source] ?? { n: 0, stale: 0 };
              const c = x.last_change;
              return (
                <tr key={x.source}>
                  <td><strong>{x.source}</strong><div className={s.muted}>{x.mode}</div></td>
                  <td>{r.n}{r.stale ? <span className={v.tag}>{r.stale} old</span> : null}</td>
                  <td>{ago(x.age_hours)}{x.overdue && x.mode !== 'not available (refuses scripts)' ? <span className={v.tag}>overdue</span> : null}</td>
                  <td className={s.muted}>{c ? <>{c.name}: {fig(c.old_value, c.unit)} → <strong>{fig(c.new_value, c.unit)}</strong> ({c.noticed_at.slice(0, 10)})</> : '–'}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className={s.actions}>
          <button className={s.primary} onClick={checkNow} disabled={rf.running}>{rf.running ? 'Checking…' : 'Check all sources now'}</button>
          {msg && <span className={s.status}>{msg}</span>}
        </div>
      </div>
      <div className={s.card}>
        <div className={s.h2}>Weekly MUFAP import (mutual fund and pension fund returns)</div>
        <p className={s.why}>MUFAP blocks scripts, so fund returns come from the page you save. Last import: <strong>{ago(mufap?.age_hours ?? null)}</strong>
          {mufap?.overdue ? <span className={v.tag}>due</span> : null}.</p>
        <ol className={s.list}>
          <li>Open <a href="https://www.mufap.com.pk/Industry/IndustryStatDaily?tab=1" target="_blank" rel="noopener noreferrer">MUFAP&apos;s performance summary</a>.</li>
          <li>Press Ctrl+S and save it as &ldquo;Webpage, Complete&rdquo;.</li>
          <li>Choose the saved .html file here.</li>
        </ol>
        <div className={s.actions}>
          <input ref={file} type="file" accept=".html,.htm,.xlsx,.csv" />
          <button className={s.primary} onClick={importMufap}>Import</button>
        </div>
      </div>
      <div className={s.card}>
        <div className={s.h2}>Rate changes Amanat noticed</div>
        {status.changes.length === 0 ? <p className={s.why}>None yet: changes show up once two daily checks have run.</p> : (
          <table className={a.rates}>
            <thead><tr><th>Noticed</th><th>Provider</th><th>Product</th><th>Change</th><th>Effective</th></tr></thead>
            <tbody>{status.changes.map((c, i) => (
              <tr key={i}><td>{c.noticed_at.slice(0, 10)}</td><td>{c.provider ?? c.source}</td><td>{c.name ?? c.item_id}</td>
                <td>{fig(c.old_value, c.unit)} → <strong>{fig(c.new_value, c.unit)}</strong></td><td>{c.as_of ?? ''}</td></tr>))}
            </tbody>
          </table>
        )}
      </div>
      {banks.length > 0 && (
        <div className={s.card}>
          <div className={s.h2}>Banks covered ({banks.filter((b) => b.products > 0).length} of {banks.length} with rates)</div>
          <p className={s.why}>Each bank&apos;s PKR savings and term deposit rates are read from its own published rate sheet every morning.</p>
          <table className={a.rates}>
            <thead><tr><th>Bank</th><th>Products</th><th>Last read</th></tr></thead>
            <tbody>{banks.map((b) => (
              <tr key={b.key}><td>{b.provider}</td>
                <td>{b.products || '–'}{b.stale ? <span className={v.tag}>{b.stale} old</span> : null}</td>
                <td className={s.muted}>{b.checked ? b.checked.slice(0, 10) : 'not read yet'}</td></tr>))}
            </tbody>
          </table>
          <div className={s.h2} style={{ marginTop: 14 }}>Import a bank&apos;s sheet by hand</div>
          <p className={s.why}>For a bank whose site blocks automatic checks (HBL does): download its PKR deposit rate sheet in your browser and choose the PDF here. Only that bank&apos;s rates change.</p>
          <div className={s.actions}>
            <select className={v.input} value={bankKey} onChange={(e) => setBankKey(e.target.value)} aria-label="Bank">
              {banks.map((b) => <option key={b.key} value={b.key}>{b.provider}</option>)}
            </select>
            <input ref={bankFile} type="file" accept=".pdf,.html,.htm" />
            <button className={s.primary} onClick={importBank}>Import</button>
            {bankMsg && <span className={s.status}>{bankMsg}</span>}
          </div>
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------------------------------------------ page
export default function AmanatPage() {
  const [tab, setTab] = useState<Tab>('ask');
  const [status, setStatus] = useState<Status | null>(null);
  const [down, setDown] = useState<string | null>(null);
  const chat = useRef<AskHandle>(null);

  function reload(): Promise<Status | null> {
    return amanat<Status>('/api/status')
      .then((st) => { setStatus(st); setDown(null); return st; })
      .catch((e) => { setDown(e instanceof Error ? e.message : String(e)); return null; });
  }
  useEffect(() => { reload(); }, []);

  const TABS: [Tab, string][] = [['ask', 'Ask Amanat'], ['plan', 'My plan'], ['rates', "Today's rates"], ['checks', 'Safety checks'], ['data', 'Data sources']];
  const overdue = status?.sources.filter((x) => x.overdue && x.mode !== 'not available (refuses scripts)').length ?? 0;

  return (
    <main className={`${s.main} ${v.wide}`}>
      <div className={s.who}>Amanat</div>
      <h1 className={s.title}>Where to keep and grow your money</h1>
      <p className={s.sub}>National Savings, bank deposits, mutual funds and pension funds compared from today&apos;s published
        rates, with the tax on each, and a plan from what you can save.</p>
      {down && <p className={s.error}>{down}</p>}
      {status && overdue > 0 && (
        <p className={s.muted}>{overdue} source{overdue > 1 ? 's are' : ' is'} not up to date; see Data sources.</p>
      )}
      <div className={v.tabs} role="tablist">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={`${v.tab} ${tab === k ? v.on : ''}`} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {/* the chat stays mounted, so switching tabs never loses a conversation */}
      <div hidden={tab !== 'ask'}><Ask status={status} handle={chat} /></div>
      {tab === 'plan' && <PlanTab chatEnabled={!!status?.chat_enabled}
        onExplain={(text, p) => { setTab('ask'); chat.current?.ask(text, p); }} />}
      {tab === 'rates' && <Rates />}
      {tab === 'checks' && <Checks />}
      {tab === 'data' && <Data status={status} reload={reload} />}
      <p className={s.note}>Data comes from the Amanat service at {AMANAT_URL}. It is not licensed financial advice; rates change and
        fund returns are not guaranteed.</p>
    </main>
  );
}
