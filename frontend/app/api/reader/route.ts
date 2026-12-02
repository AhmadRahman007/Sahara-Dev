// FILE: frontend/app/api/reader/route.ts | FORWARDS A DOCUMENT TO SAHARA'S READER ON MODAL
// Runs on the server, so the reader's password (SAHARA_READER_TOKEN in .env.local) never reaches the browser.
// The page images and text pass through for this one request; nothing is stored or logged here.

const MAX_BODY = 25 * 1024 * 1024; // three page images at reading resolution fit comfortably

/** Wake the reader before the first document: Modal scales the GPU to zero when idle, and loading the model takes
 *  2-3 minutes. Sahara calls this when the board opens, so the reader is ready by the time a document is added.
 *  { configured: false } when .env.local has no reader; { ready } once the model answers. */
export async function GET() {
  const url = process.env.SAHARA_READER_URL;
  const token = process.env.SAHARA_READER_TOKEN;
  if (!url || !token) return Response.json({ configured: false, ready: false });
  try {
    const res = await fetch(`${url.replace(/\/$/, '')}/health`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(600_000),
    });
    if (res.status === 401) return Response.json({ configured: true, ready: false, error: 'The reader password in .env.local is wrong.' });
    return Response.json({ configured: true, ready: res.ok, ...(res.ok ? {} : { error: `The reader answered ${res.status}.` }) });
  } catch {
    return Response.json({ configured: true, ready: false, error: 'The document reader did not answer. Check the Modal app is deployed.' });
  }
}

export async function POST(request: Request) {
  const url = process.env.SAHARA_READER_URL;
  const token = process.env.SAHARA_READER_TOKEN;
  if (!url || !token) {
    return Response.json({ error: 'The document reader is not set up: add SAHARA_READER_URL and SAHARA_READER_TOKEN to frontend/.env.local.' }, { status: 503 });
  }
  const length = Number(request.headers.get('content-length') ?? 0);
  if (length > MAX_BODY) return Response.json({ error: 'This document is too large to read.' }, { status: 413 });

  let body: { images?: unknown; text?: unknown; doc_type?: unknown };
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: 'Bad request.' }, { status: 400 });
  }
  const images = Array.isArray(body.images) ? body.images.filter((i): i is string => typeof i === 'string').slice(0, 3) : [];
  if (!images.length) return Response.json({ error: 'No page images were sent.' }, { status: 400 });
  const payload = {
    images,
    ...(typeof body.text === 'string' && body.text.trim() ? { text: body.text.slice(0, 20000) } : {}),
    ...(typeof body.doc_type === 'string' ? { doc_type: body.doc_type } : {}),
  };

  try {
    const res = await fetch(`${url.replace(/\/$/, '')}/fields`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(600_000), // the first call can wait for Modal to wake the GPU
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const reason = res.status === 401 ? 'the reader password in .env.local is wrong' : `the reader answered ${res.status}`;
      return Response.json({ error: `Could not read the document: ${reason}.` }, { status: 502 });
    }
    return Response.json(data);
  } catch {
    return Response.json({ error: 'The document reader did not answer. It may be waking up; try again in a minute.' }, { status: 504 });
  }
}
