// FILE: frontend/lib/llm.ts | THE ONE PLACE SAHARA TALKS TO A LANGUAGE MODEL (server only)
//
// Used by Vakil's chat (/api/vakil/chat) and by Sahara when the user asks about a question (same route).
// The model never decides the law: it only writes a plain answer from the provisions Laiba's knowledge base found,
// and every claim must cite one of them. With no model set up, Vakil still works and shows the law itself.
//
// TO SWITCH IT ON, put these in frontend/.env.local (never NEXT_PUBLIC_: the key must stay on the server):
//
//   Claude (Anthropic):                      OpenAI, Gemini, Groq, a local server... (OpenAI-compatible):
//     SAHARA_LLM_PROVIDER=anthropic            SAHARA_LLM_PROVIDER=openai
//     SAHARA_LLM_API_KEY=sk-ant-...            SAHARA_LLM_API_KEY=...
//     SAHARA_LLM_MODEL=claude-sonnet-5-5       SAHARA_LLM_MODEL=<model name>
//                                              SAHARA_LLM_BASE_URL=https://api.openai.com/v1   (or the provider's)
//
//   Gemini (free key from aistudio.google.com): SAHARA_LLM_PROVIDER=openai, SAHARA_LLM_API_KEY=<Gemini key>,
//     SAHARA_LLM_MODEL=<a Flash model, e.g. gemini-3.6-flash>,
//     SAHARA_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
//     SAHARA_LLM_REASONING=minimal      (optional: how long it thinks first; minimal is fastest)
//
// Then restart `npm run dev`. /api/vakil/chat (GET) tells you whether the model is on.

import 'server-only';
import { LANGUAGE_NAME, redact, type QuestionLanguage } from './vakil/language';

export interface Provision {
  prov_id: string;
  heading: string | null;
  text: string;
  pages: [number, number];
  in_force_changes: string[]; // Finance Act / SRO changes in force for the tax year asked, already worded
}

export interface Turn { role: 'user' | 'assistant'; content: string }

export interface LlmAnswer { text: string; model: string }

type Provider = 'anthropic' | 'openai';

export function llmConfig(): { provider: Provider; model: string; key: string; baseUrl: string } | null {
  const provider = (process.env.SAHARA_LLM_PROVIDER || '').trim().toLowerCase();
  const key = (process.env.SAHARA_LLM_API_KEY || '').trim();
  if (!key || (provider !== 'anthropic' && provider !== 'openai')) return null;
  const model = (process.env.SAHARA_LLM_MODEL || (provider === 'anthropic' ? 'claude-sonnet-5-5' : '')).trim();
  if (!model) return null;
  const baseUrl = (process.env.SAHARA_LLM_BASE_URL || (provider === 'anthropic' ? 'https://api.anthropic.com' : 'https://api.openai.com/v1'))
    .replace(/\/$/, '');
  return { provider, model, key, baseUrl };
}

const SYSTEM = `You are Vakil, the tax-law assistant inside SAHARA, a Pakistani income tax filing app for salaried people
and small business owners. You answer from the provisions given to you, nothing else.

Rules:
- Use only the provisions in <law>. Do not use outside knowledge of Pakistani tax law, rates or dates.
- The search can return provisions that only share words with the question. Before using a provision, check that
  its text really answers what was asked. Cite only provisions that do, like (s.149) or (rule 13) or
  (Second Schedule, Part I).
- Some provisions apply only to a particular kind of person or business: builders and developers, companies,
  banks, non-residents, exporters, dealers in property. Use such a provision only if the question says the person
  is one; otherwise say it does not apply to an ordinary individual and look for the provision that does. Never
  answer "yes" to an individual's question on the strength of a provision written for someone else.
- If none of them answers the question, say plainly that you could not find it in the law SAHARA holds, and suggest
  what to ask instead, even when provisions were given. Never guess a rate, threshold or date.
- Never work out an amount of tax for the user's own situation: SAHARA's calculator does that when they file. Quote a
  rate or threshold only as the provision states it, and say which provision.
- Keep each figure attached to what the law attaches it to (a bill amount, income, a tax amount, a turnover, a value);
  never turn one into another. For example "tax collected up to a bill amount of Rs 360,000" is about the bill, not
  about Rs 360,000 of tax.
- Only when the question itself is about one of these, say that it falls under another law SAHARA does not hold:
  Zakat amounts, EOBI, sales tax, customs, excise, stamp duty and provincial taxes (property, vehicle token tax).
  Then explain only the income-tax side if a provision covers it (for example Zakat as a deduction). Never add
  this as a general note to an answer about something else.
- When a Finance Act or SRO change is listed as in force, the changed wording is the law for that tax year.
- Write the answer in the language the request names, even though the law is in English. Keep section numbers,
  rupee amounts and dates exactly as in the law.
- In Urdu, use the terms Pakistani taxpayers and FBR use, not literal translations: Active Taxpayers' List is
  ایکٹو ٹیکس پیئرز لسٹ (ATL), never a list of traders (تاجر); a taxpayer is ٹیکس دہندہ; a return is ریٹرن;
  a wealth statement is ویلتھ اسٹیٹمنٹ; withholding tax is ود ہولڈنگ ٹیکس. When unsure of a term, keep the English
  term in brackets after the Urdu.
- Be short and plain: a direct answer first, then at most a few lines of explanation. No legal jargon unless you
  explain it. This is information, not formal tax advice.`;

const TRANSLATE = `You translate a Pakistani taxpayer's question from Urdu or Roman Urdu into plain English, so a search
engine over the Income Tax Ordinance can find the right sections. Output only the English question: no answer, no
notes, no quotation marks. Keep section numbers, rupee amounts, years and placeholders like [CNIC] exactly as written.
Use the given English for any glossary term listed.
Use the Income Tax Ordinance's own terms, so the search finds the right sections:
- profit or gain on selling a plot, house, land, property, shares or gold (by a person, not a dealer) = capital gain
- getting back extra tax, money returned by FBR = refund
- FBR reopening, re-checking or changing an old return or assessment = amendment of assessment
- tax taken by the employer from salary = tax deducted by the employer from salary
- shop, dukaan, karobar income = income from business
- rent from a house, flat or shop that the person owns = income from property (rent)
Do not add facts the person did not give.`;

function lawBlock(question: string, taxYear: number, provisions: Provision[], grounded: boolean, context?: string,
  language: QuestionLanguage = 'en', searchedAs?: string) {
  const law = provisions.map((p) => {
    const changes = p.in_force_changes.length ? `\nIn force for tax year ${taxYear}:\n- ${p.in_force_changes.join('\n- ')}` : '';
    return `<provision id="${p.prov_id}" heading="${(p.heading ?? '').replace(/"/g, "'")}" pages="${p.pages[0]}-${p.pages[1]}">\n${p.text}${changes}\n</provision>`;
  }).join('\n');
  const note = grounded ? '' : '\nThe search was not confident these provisions are the right ones: say so if they do not answer it.';
  const ctx = context ? `\nThe user is filing their return; they asked this about the question on screen: "${context}".` : '';
  const english = language !== 'en' && searchedAs ? `\nThe question in English (used for the search): ${searchedAs}` : '';
  return `<law tax_year="${taxYear}">\n${law || '(nothing found)'}\n</law>${note}${ctx}\n\nQuestion: ${question}${english}`
    + `\n\nWrite the answer in ${LANGUAGE_NAME[language]}.`;
}

/** The provider's own reason for an error. Gemini sends a list ([{error: {...}}]), the others one object. */
function reason(data: unknown): string {
  const d = (Array.isArray(data) ? data[0] : data) as { error?: { message?: string } } | undefined;
  const msg = d?.error?.message;
  return msg ? `: ${msg.slice(0, 300)}` : '';
}

interface Message { role: 'user' | 'assistant'; content: string }

/** One call to the configured model. Throws with a readable message on a provider error. */
async function complete(cfg: NonNullable<ReturnType<typeof llmConfig>>, system: string, messages: Message[],
  maxTokens: number, timeoutMs: number): Promise<string> {
  const signal = AbortSignal.timeout(timeoutMs);
  if (cfg.provider === 'anthropic') {
    const res = await fetch(`${cfg.baseUrl}/v1/messages`, {
      method: 'POST', signal,
      headers: { 'content-type': 'application/json', 'x-api-key': cfg.key, 'anthropic-version': '2023-06-01' },
      body: JSON.stringify({ model: cfg.model, max_tokens: maxTokens, system, messages }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(`the language model answered ${res.status}${reason(data)}`);
    return (data.content ?? []).filter((b: { type: string }) => b.type === 'text').map((b: { text: string }) => b.text).join('').trim();
  }

  const gemini = cfg.baseUrl.includes('generativelanguage.googleapis.com');
  // How much Gemini thinks first: "minimal" is fastest (Gemini 3 models). Gemini 2.5 models take "none".
  // If Gemini answers 400 about reasoning_effort, set SAHARA_LLM_REASONING to the value it names.
  const effort = (process.env.SAHARA_LLM_REASONING || 'minimal').trim();
  const res = await fetch(`${cfg.baseUrl}/chat/completions`, {
    method: 'POST', signal,
    headers: { 'content-type': 'application/json', authorization: `Bearer ${cfg.key}` },
    body: JSON.stringify({ model: cfg.model, temperature: 0,
      // Gemini's models think before answering and the thinking counts against the length limit: keep it low and
      // leave room, so the answer itself is never cut off.
      ...(gemini ? { reasoning_effort: effort, max_tokens: maxTokens + 3000 } : { max_tokens: maxTokens }),
      messages: [{ role: 'system', content: system }, ...messages] }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`the language model answered ${res.status}${reason(data)}`);
  return String(data.choices?.[0]?.message?.content ?? '').trim();
}

/** An Urdu or Roman Urdu question in English, for the search. `terms` are the signed glossary terms found in it
 *  (kb_api /glossary). Returns null when no model is set up, so the caller searches with the question as asked. */
export async function translateToEnglish(question: string, terms: { term: string; english: string }[] = []):
  Promise<string | null> {
  const cfg = llmConfig();
  if (!cfg) return null;
  const glossary = terms.length ? `\n\nGlossary:\n${terms.map((t) => `${t.term} = ${t.english}`).join('\n')}` : '';
  const text = await complete(cfg, TRANSLATE, [{ role: 'user', content: `Question: ${redact(question)}${glossary}` }],
    200, 30_000);
  const line = text.split('\n').map((l) => l.trim()).find(Boolean) ?? '';
  return line.replace(/^["']|["']$/g, '') || null;
}

/** Writes the answer, or returns null when no model is set up. Throws with a readable message on a provider error.
 *  The question, history and context are redacted (CNIC, phone, IBAN, e-mail, NTN) before they leave the server. */
export async function answerFromLaw(args: {
  question: string; taxYear: number; provisions: Provision[]; grounded: boolean; history?: Turn[]; context?: string;
  language?: QuestionLanguage; searchedAs?: string;
}): Promise<LlmAnswer | null> {
  const cfg = llmConfig();
  if (!cfg) return null;
  const history = (args.history ?? []).slice(-6).map((t) => ({ role: t.role, content: redact(t.content.slice(0, 2000)) }));
  const user = lawBlock(redact(args.question), args.taxYear, args.provisions, args.grounded,
    args.context ? redact(args.context) : undefined, args.language ?? 'en', args.searchedAs);
  // Urdu takes more tokens than English for the same answer.
  const text = await complete(cfg, SYSTEM, [...history, { role: 'user', content: user }],
    args.language && args.language !== 'en' ? 1400 : 900, 90_000);
  return { text, model: cfg.model };
}


const EXPLAIN_PLAN = `You explain a five-year tax plan to a Pakistani taxpayer in plain, warm English. The plan, the person's
situation and every figure are given to you in <plan>. Write what the plan does and how it helps them.

Rules:
- Use only the facts and figures in <plan>. Never work out a new figure, add numbers together, or guess a rate.
  Copy amounts exactly as written (Rs 805,941).
- Explain the main decisions and why each helps this person: paying into the pension fund (VPS) for the s.63 tax
  credit, spreading or delaying payments around their big bills so they never run short of cash, paying Zakat or a
  donation on its due date rather than early, selling shares or a plot after a holding-period mark so the gain is
  taxed less or not at all. Tie each decision to their own bills, dates and assets.
- Do not say how the plan was made: no mention of models, AI, algorithms, training, simulations, searches, rules of
  thumb, strategies compared or alternatives. Speak of "the plan".
- Start with one sentence on the overall benefit (the saving and the months short of cash), then 3 to 5 short
  bullet points, each starting with "- " and naming the month. End with one short line that later years assume the
  law stays the same and that they should re-plan if their situation changes.
- No headings, no bold, no tables. Under 170 words. This is guidance, not formal tax advice.`;

/** A short explanation of a five-year plan, from its facts only. Null when no model is set up. */
export async function explainPlan(facts: string): Promise<LlmAnswer | null> {
  const cfg = llmConfig();
  if (!cfg) return null;
  const text = await complete(cfg, EXPLAIN_PLAN, [{ role: 'user', content: `<plan>\n${facts}\n</plan>` }], 600, 45_000);
  return text ? { text, model: cfg.model } : null;
}
