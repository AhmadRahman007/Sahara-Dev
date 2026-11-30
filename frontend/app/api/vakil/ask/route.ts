// FILE: frontend/app/api/vakil/ask/route.ts | VAKIL: ASK ABOUT THE LAW (Laiba's knowledge base)
// Forwards the question to kb_api.py (sahara.db, built by Laiba's deterministic pipeline on branch laiba-kb):
// /retrieve finds the provisions (exact section number -> concept table -> BM25), then /provision fetches the
// text of the best few. No language model: the answer is the law's own text, with section, PDF pages and any
// Finance Act 2026 / SRO amendment marked in force or future for the tax year asked.

const KB = () => (process.env.SAHARA_KB_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
const TEXT_LIMIT = 2500;

interface Hit { prov_id: string; heading: string | null; kind: string; pages: [number, number]; via: string;
  snippet: string; needs_verification: boolean; amendments: Amendment[] }
interface Amendment { amend_id: string; target: string; action: string; old_words: string | null; new_text: string | null;
  status_for_tax_year: string; needs_verification: boolean }

async function kb(path: string) {
  const res = await fetch(KB() + path, { signal: AbortSignal.timeout(20_000) });
  if (!res.ok) throw new Error(`knowledge base answered ${res.status}`);
  return res.json();
}

export async function POST(request: Request) {
  let body: { question?: unknown; tax_year?: unknown };
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: 'Bad request.' }, { status: 400 });
  }
  const q = typeof body.question === 'string' ? body.question.trim().slice(0, 500) : '';
  if (q.length < 2) return Response.json({ error: 'Type a question.' }, { status: 400 });
  const ty = body.tax_year === 2026 ? 2026 : 2027;

  try {
    const found = await kb(`/retrieve?q=${encodeURIComponent(q)}&k=5&tax_year=${ty}`);
    const hits: Hit[] = found.hits ?? [];
    const top = await Promise.all(hits.slice(0, 3).map(async (h) => {
      const p = await kb(`/provision/${h.prov_id}?tax_year=${ty}`).catch(() => null);
      const text: string = p?.text ?? '';
      return { ...h, text: text.length > TEXT_LIMIT ? text.slice(0, TEXT_LIMIT) + ' …' : text,
        status: p?.status ?? null, footnotes: (p?.footnotes ?? []).length };
    }));
    return Response.json({ question: q, tax_year: ty, answers: top, more: hits.slice(3) });
  } catch (e) {
    const msg = e instanceof Error && e.name === 'TimeoutError' ? 'it did not answer in time'
      : e instanceof TypeError ? `it is not running at ${KB()}` : String(e instanceof Error ? e.message : e);
    return Response.json({ error: `Could not reach the law knowledge base: ${msg}.` }, { status: 503 });
  }
}
