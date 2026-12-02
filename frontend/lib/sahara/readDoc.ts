// FILE: frontend/lib/sahara/readDoc.ts | SEND ONE DOCUMENT TO SAHARA'S READER (via /api/reader)
// Photos and screenshots go as one image; PDFs as up to three page images plus their own text layer when they
// have one (a digital PDF), so the reader can copy figures exactly. The file itself never leaves this browser
// beyond this one request, and nothing is stored on the way.

export interface ReaderField { value: string; printed_label?: string }
export interface ReaderResult {
  doc_type: string;
  fields: Record<string, ReaderField>;
  dropped?: Record<string, string>;
  seconds?: number;
  matches_expected?: boolean | null; // false: this doesn't look like the document the slot asked for
  looks_like?: string | null;
}

const MAX_SIDE = 2000; // long side in pixels: enough for small print, small enough to send quickly

function canvasJpeg(canvas: HTMLCanvasElement): string {
  return canvas.toDataURL('image/jpeg', 0.9).split(',')[1];
}

async function imageToBase64(file: Blob): Promise<string> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('This browser cannot prepare images.');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvasJpeg(canvas);
}

async function pdfToPages(file: File): Promise<{ images: string[]; text: string }> {
  const pdfjs = await import('pdfjs-dist');
  pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString();
  const pdf = await pdfjs.getDocument({ data: await file.arrayBuffer() }).promise;
  const images: string[] = [];
  const texts: string[] = [];
  for (let n = 1; n <= Math.min(3, pdf.numPages); n++) {
    const page = await pdf.getPage(n);
    const content = await page.getTextContent();
    texts.push(content.items.map((i) => ('str' in i ? i.str : '')).join(' '));
    const base = page.getViewport({ scale: 1 });
    const viewport = page.getViewport({ scale: Math.min(2.5, MAX_SIDE / Math.max(base.width, base.height)) });
    const canvas = document.createElement('canvas');
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('This browser cannot draw PDF pages.');
    await page.render({ canvas, canvasContext: ctx, viewport }).promise;
    images.push(canvasJpeg(canvas));
  }
  const text = texts.join('\n').trim();
  return { images, text: text.replace(/\s/g, '').length > 50 ? text : '' }; // a scanned PDF has no usable text
}

/** Reads one document as the given type (the upload slot already knows what it should be). */
export async function readWithReader(file: File, docType: string): Promise<ReaderResult> {
  const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
  const body = isPdf ? await pdfToPages(file) : { images: [await imageToBase64(file)], text: '' };
  const res = await fetch('/api/reader', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ images: body.images, text: body.text || undefined, doc_type: docType }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || 'Could not read this document.');
  if (data.error) throw new Error(data.error);
  return data as ReaderResult;
}
