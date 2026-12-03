// FILE: frontend/app/api/vakil/chat/route.ts | VAKIL'S CHAT: THE LAW FROM LAIBA'S KNOWLEDGE BASE, ANSWERED IN PLAIN WORDS
// 1. kb_api.py (DRAG/sqlite_build, sahara.db) finds the provisions: exact section -> concept table -> BM25 +
//    meaning-based search, with Finance Act 2026 / SRO changes marked in force or future for the tax year.
// 2. lib/llm.ts writes a short answer from those provisions only, citing each one. No model set up: the
//    provisions are returned on their own and the page shows the law itself.
// Urdu and Roman Urdu: the search was measured on English and does worse on Urdu, so such a question is first
// translated into English (with the signed glossary terms from kb_api /glossary pinned), searched in English, and
// the answer is written straight in the user's language from the English law (one translation step, not two).
// Without a model the question is searched as asked (the retriever's own glossary still reads Urdu terms).
// GET tells the page whether the knowledge base and the language model are on.

import { answerFromLaw, llmConfig, translateToEnglish, type Provision, type Turn } from '@/lib/llm';
import { questionLanguage } from '@/lib/vakil/language';

const KB = () => (process.env.SAHARA_KB_URL || 'http://127.0.0.1:8010').replace(/\/$/, '');
const TEXT_LIMIT = 2500; // per provision, shown on the page
const MODEL_TEXT_LIMIT = 1800; // per provision, sent to the model (shorter is faster)
const SEND_TO_MODEL = 5; // 3 left the s.182 penalty out of a late-filing answer (it ranked 4th); 5 with a paid model

interface Amendment { amend_id: string; action: string; old_words: string | null; new_text: string | null;
  status_for_tax_year: string; needs_verification: boolean }
interface Hit { prov_id: string; heading: string | null; kind: string; pages: [number, number]; via: string;
  snippet: string; needs_verification: boolean; amendments: Amendment[] }

async function kb(path: string) {
  const res = await fetch(KB() + path, { signal: AbortSignal.timeout(120_000) });
  if (!res.ok) throw new Error(`knowledge base answered ${res.status}`);
  return res.json();
}

function worded(m: Amendment) {
  return [m.action, m.old_words ? `"${m.old_words}"` : '', m.new_text ? `-> "${m.new_text}"` : '', `(${m.amend_id})`]
    .filter(Boolean).join(' ');
}

export async function GET() {
  const cfg = llmConfig();
  let kbOn = false;
  let kbError: string | undefined;
  try {
    await kb('/version');
    kbOn = true;
  } catch (e) {
    kbError = e instanceof TypeError ? `not running at ${KB()}` : String(e instanceof Error ? e.message : e);
  }
  return Response.json({ kb: kbOn, kb_error: kbError, llm: cfg ? { provider: cfg.provider, model: cfg.model } : null });
}

export async function POST(request: Request) {
  let body: { question?: unknown; tax_year?: unknown; history?: unknown; context?: unknown };
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: 'Bad request.' }, { status: 400 });
  }
  const q = typeof body.question === 'string' ? body.question.trim().slice(0, 800) : '';
  if (q.length < 2) return Response.json({ error: 'Type a question.' }, { status: 400 });
  const ty = body.tax_year === 2026 ? 2026 : 2027;
  const history: Turn[] = Array.isArray(body.history)
    ? body.history.filter((t): t is Turn => !!t && (t.role === 'user' || t.role === 'assistant') && typeof t.content === 'string')
    : [];
  const context = typeof body.context === 'string' ? body.context.slice(0, 400) : undefined;

  // A short follow-up ("and for business?") is searched together with the user's previous question.
  const lastUser = [...history].reverse().find((t) => t.role === 'user')?.content;
  const search = q.split(/\s+/).length < 5 && lastUser ? `${lastUser} ${q}` : q;
  const language = questionLanguage(search);

  // Urdu or Roman Urdu: search in English. If the glossary or the model fails, search with the question as asked.
  let searchedAs: string | undefined;
  let translateError: string | null = null;
  if (language !== 'en') {
    const terms: { term: string; english: string }[] =
      (await kb(`/glossary?q=${encodeURIComponent(search)}`).catch(() => null))?.terms ?? [];
    try {
      searchedAs = (await translateToEnglish(search, terms)) ?? undefined;
    } catch (e) {
      translateError = e instanceof Error ? e.message : String(e);
    }
  }
  const query = searchedAs ?? search;
  const searchWithContext = context ? `${query} (${context})` : query;

  let found: { hits?: Hit[]; grounded?: boolean };
  let top: (Hit & { text: string })[];
  try {
    found = await kb(`/retrieve?q=${encodeURIComponent(searchWithContext)}&k=6&tax_year=${ty}`);
    const hits = found.hits ?? [];
    top = await Promise.all(hits.slice(0, SEND_TO_MODEL).map(async (h) => {
      const p = await kb(`/provision/${h.prov_id}?tax_year=${ty}`).catch(() => null);
      const text: string = p?.text ?? h.snippet ?? '';
      return { ...h, text: text.length > TEXT_LIMIT ? text.slice(0, TEXT_LIMIT) + ' …' : text };
    }));
  } catch (e) {
    const msg = e instanceof Error && e.name === 'TimeoutError' ? 'it did not answer in time'
      : e instanceof TypeError ? `it is not running at ${KB()}` : String(e instanceof Error ? e.message : e);
    return Response.json({ error: `Could not reach the law knowledge base: ${msg}.` }, { status: 503 });
  }

  const grounded = found.grounded !== false && top.length > 0;
  const provisions: Provision[] = top.map((h) => ({
    prov_id: h.prov_id, heading: h.heading, text: h.text.slice(0, MODEL_TEXT_LIMIT), pages: h.pages,
    in_force_changes: (h.amendments ?? []).filter((m) => m.status_for_tax_year !== 'future').map(worded),
  }));

  let answer: string | null = null;
  let model: string | null = null;
  let llmError: string | null = null;
  try {
    // Roman Urdu is answered in Urdu script, so the Urdu voice can read it aloud (Laiba's decision of 2026-11-30:
    // there is no Roman Urdu voice).
    const a = await answerFromLaw({ question: q, taxYear: ty, provisions, grounded, history, context,
      language: language === 'roman' ? 'ur' : language, searchedAs });
    if (a) { answer = a.text; model = a.model; }
  } catch (e) {
    llmError = `The written answer is not available (${e instanceof Error ? e.message : String(e)}). The law itself is below.`;
  }

  return Response.json({ question: q, tax_year: ty, language, searched_as: searchedAs ?? null,
    translate_error: translateError, grounded, answer, model, llm_error: llmError,
    answers: top, more: (found.hits ?? []).slice(SEND_TO_MODEL) });
}
