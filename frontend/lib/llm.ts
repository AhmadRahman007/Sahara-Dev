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
- Cite every point with the provision it comes from, like (s.149) or (rule 13) or (Second Schedule, Part I).
- If the provisions do not answer the question, say plainly that you could not find it in the law SAHARA holds, and
  suggest what to ask instead. Never guess a rate, threshold or date.
- When a Finance Act or SRO change is listed as in force, the changed wording is the law for that tax year.
- Answer in the language and script of the user's question (English, Urdu script or Roman Urdu).
- Be short and plain: a direct answer first, then at most a few lines of explanation. No legal jargon unless you
  explain it. This is information, not formal tax advice.`;

function lawBlock(question: string, taxYear: number, provisions: Provision[], grounded: boolean, context?: string) {
  const law = provisions.map((p) => {
    const changes = p.in_force_changes.length ? `\nIn force for tax year ${taxYear}:\n- ${p.in_force_changes.join('\n- ')}` : '';
    return `<provision id="${p.prov_id}" heading="${(p.heading ?? '').replace(/"/g, "'")}" pages="${p.pages[0]}-${p.pages[1]}">\n${p.text}${changes}\n</provision>`;
  }).join('\n');
  const note = grounded ? '' : '\nThe search was not confident these provisions are the right ones: say so if they do not answer it.';
  const ctx = context ? `\nThe user is filing their return; they asked this about the question on screen: "${context}".` : '';
  return `<law tax_year="${taxYear}">\n${law || '(nothing found)'}\n</law>${note}${ctx}\n\nQuestion: ${question}`;
}

/** The provider's own reason for an error. Gemini sends a list ([{error: {...}}]), the others one object. */
function reason(data: unknown): string {
  const d = (Array.isArray(data) ? data[0] : data) as { error?: { message?: string } } | undefined;
  const msg = d?.error?.message;
  return msg ? `: ${msg.slice(0, 300)}` : '';
}

/** Writes the answer, or returns null when no model is set up. Throws with a readable message on a provider error. */
export async function answerFromLaw(args: {
  question: string; taxYear: number; provisions: Provision[]; grounded: boolean; history?: Turn[]; context?: string;
}): Promise<LlmAnswer | null> {
  const cfg = llmConfig();
  if (!cfg) return null;
  const history = (args.history ?? []).slice(-6).map((t) => ({ role: t.role, content: t.content.slice(0, 2000) }));
  const user = lawBlock(args.question, args.taxYear, args.provisions, args.grounded, args.context);
  const signal = AbortSignal.timeout(90_000);

  if (cfg.provider === 'anthropic') {
    const res = await fetch(`${cfg.baseUrl}/v1/messages`, {
      method: 'POST', signal,
      headers: { 'content-type': 'application/json', 'x-api-key': cfg.key, 'anthropic-version': '2023-06-01' },
      body: JSON.stringify({ model: cfg.model, max_tokens: 900, system: SYSTEM,
        messages: [...history, { role: 'user', content: user }] }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(`the language model answered ${res.status}${reason(data)}`);
    const text = (data.content ?? []).filter((b: { type: string }) => b.type === 'text').map((b: { text: string }) => b.text).join('').trim();
    return { text, model: cfg.model };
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
      ...(gemini ? { reasoning_effort: effort, max_tokens: 4000 } : { max_tokens: 900 }),
      messages: [{ role: 'system', content: SYSTEM }, ...history, { role: 'user', content: user }] }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`the language model answered ${res.status}${reason(data)}`);
  return { text: String(data.choices?.[0]?.message?.content ?? '').trim(), model: cfg.model };
}
