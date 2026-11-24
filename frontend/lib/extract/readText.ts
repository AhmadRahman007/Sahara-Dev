// Get the text out of an uploaded file, entirely in the browser.
//
// Order of preference:
//   1. Spreadsheets (xlsx/xls/csv): read the cells directly.
//   2. PDFs: read the PDF's own text layer. Statements and certificates
//      downloaded from bank apps and payroll systems have one, so no OCR is
//      needed and the figures are exact.
//   3. Only for scanned PDF pages and photos: OCR with Tesseract.
//
// Heavy libraries are loaded on first use, so they don't slow down page load.

/** How the text was got: the PDF's own text layer, OCR (photo or scan), or spreadsheet cells. */
export type ReadMethod = "pdf-text" | "ocr" | "spreadsheet";

export interface ReadResult {
  text: string;
  method: ReadMethod;
}

export type ProgressFn = (message: string) => void;

const MIN_CHARS_FOR_TEXT_PAGE = 40;

function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

export async function readDocumentText(file: File, onProgress?: ProgressFn): Promise<ReadResult> {
  const ext = extensionOf(file.name);

  if ([".xlsx", ".xls", ".csv"].includes(ext)) {
    onProgress?.("Reading spreadsheet…");
    return { text: await readSpreadsheet(file), method: "spreadsheet" };
  }

  if (file.type === "application/pdf" || ext === ".pdf") {
    return readPdf(file, onProgress);
  }

  if (file.type.startsWith("image/")) {
    const ocr = await createOcr(onProgress);
    try {
      onProgress?.("Reading image…");
      const text = await ocr.recognize(await prepareForOcr(file), "Reading image");
      return { text, method: "ocr" };
    } finally {
      await ocr.close();
    }
  }

  throw new Error("Unsupported file type. Please upload a PDF, an image, or a spreadsheet.");
}

// ───────────────────────── Spreadsheets ─────────────────────────

async function readSpreadsheet(file: File): Promise<string> {
  const XLSX = await import("xlsx");
  const workbook = XLSX.read(await file.arrayBuffer(), { type: "array" });
  // All sheets, each row on one line with cells separated by two spaces.
  return workbook.SheetNames.map((name) => {
    const rows = XLSX.utils.sheet_to_json<(string | number)[]>(workbook.Sheets[name], {
      header: 1,
      defval: "",
      raw: false,
    });
    return rows.map((row) => row.map(String).join("  ").trim()).filter(Boolean).join("\n");
  }).join("\n\n");
}

// ───────────────────────── PDFs ─────────────────────────

interface PositionedText {
  str: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Rebuild lines from the PDF's text pieces, left to right, top to bottom. */
function piecesToLines(pieces: PositionedText[]): string {
  const sorted = pieces
    .filter((p) => p.str.trim().length > 0)
    .sort((a, b) => b.y - a.y || a.x - b.x);

  const lines: PositionedText[][] = [];
  for (const piece of sorted) {
    const current = lines[lines.length - 1];
    const tolerance = Math.max(2, piece.height * 0.5);
    if (current && Math.abs(current[0].y - piece.y) <= tolerance) current.push(piece);
    else lines.push([piece]);
  }

  return lines
    .map((line) => {
      line.sort((a, b) => a.x - b.x);
      let out = "";
      let prevEnd: number | null = null;
      for (const piece of line) {
        if (prevEnd !== null) {
          const gap = piece.x - prevEnd;
          // A wide gap is a column break; keep it visible as two spaces.
          out += gap > piece.height * 1.2 ? "  " : gap > piece.height * 0.15 ? " " : "";
        }
        out += piece.str;
        prevEnd = piece.x + piece.width;
      }
      return out.trim();
    })
    .join("\n");
}

async function readPdf(file: File, onProgress?: ProgressFn): Promise<ReadResult> {
  const pdfjs = await import("pdfjs-dist");
  pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

  const pdf = await pdfjs.getDocument({ data: await file.arrayBuffer() }).promise;
  const pageTexts: string[] = [];
  const scannedPages: number[] = [];

  for (let n = 1; n <= pdf.numPages; n++) {
    onProgress?.(`Reading page ${n} of ${pdf.numPages}…`);
    const page = await pdf.getPage(n);
    const content = await page.getTextContent();
    const pieces: PositionedText[] = [];
    for (const item of content.items) {
      if ("str" in item) {
        pieces.push({
          str: item.str,
          x: item.transform[4],
          y: item.transform[5],
          width: item.width,
          height: item.height || Math.abs(item.transform[3]) || 10,
        });
      }
    }
    const text = piecesToLines(pieces);
    pageTexts.push(text);
    if (text.replace(/\s/g, "").length < MIN_CHARS_FOR_TEXT_PAGE) scannedPages.push(n);
  }

  if (scannedPages.length === 0) {
    return { text: pageTexts.join("\n\n"), method: "pdf-text" };
  }

  // Some or all pages are scans: OCR just those pages.
  const ocr = await createOcr(onProgress);
  try {
    for (const n of scannedPages) {
      const label = `Scanning page ${n} of ${pdf.numPages}`;
      onProgress?.(`${label}…`);
      const page = await pdf.getPage(n);
      const viewport = page.getViewport({ scale: 2.5 });
      const canvas = document.createElement("canvas");
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("Canvas not supported in this browser.");
      await page.render({ canvas, canvasContext: ctx, viewport }).promise;
      const blob = await canvasToBlob(canvas);
      pageTexts[n - 1] = await ocr.recognize(await prepareForOcr(blob), label);
    }
  } finally {
    await ocr.close();
  }
  return { text: pageTexts.join("\n\n"), method: "ocr" };
}

// ───────────────────────── OCR ─────────────────────────

function canvasToBlob(canvas: HTMLCanvasElement): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Could not process this image."))), "image/png");
  });
}

/**
 * Make a photo or scan easier to read: scale small images up, convert to
 * grayscale and stretch the contrast. Unlike a fixed black/white threshold,
 * this keeps faint print readable; Tesseract does its own thresholding.
 */
async function prepareForOcr(source: Blob): Promise<Blob> {
  const bitmap = await createImageBitmap(source);
  const scale = bitmap.width < 1800 ? Math.min(2.5, 1800 / bitmap.width) : 1;
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas not supported in this browser.");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

  const image = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const data = image.data;
  const gray = new Float32Array(data.length / 4);
  // Ignore the darkest and lightest 1% when stretching, so a few specks don't flatten it.
  const histogram = new Uint32Array(256);
  for (let i = 0; i < gray.length; i++) {
    const g = 0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2];
    gray[i] = g;
    histogram[Math.round(g)]++;
  }
  const cut = gray.length * 0.01;
  let lo = 0;
  for (let acc = 0; lo < 255 && acc + histogram[lo] < cut; lo++) acc += histogram[lo];
  let hi = 255;
  for (let acc = 0; hi > 0 && acc + histogram[hi] < cut; hi--) acc += histogram[hi];
  const range = Math.max(hi - lo, 1);
  for (let i = 0; i < gray.length; i++) {
    const v = Math.max(0, Math.min(255, ((gray[i] - lo) / range) * 255));
    data[i * 4] = data[i * 4 + 1] = data[i * 4 + 2] = v;
  }
  ctx.putImageData(image, 0, 0);
  return canvasToBlob(canvas);
}

interface OcrSession {
  recognize: (image: Blob, label: string) => Promise<string>;
  close: () => Promise<void>;
}

/** One Tesseract worker reused for every page of a document. */
async function createOcr(onProgress?: ProgressFn): Promise<OcrSession> {
  onProgress?.("Preparing text recognition…");
  const { createWorker } = await import("tesseract.js");
  let currentLabel = "Reading";
  const worker = await createWorker("eng", 1, {
    // Served by the app itself (copied by scripts/copy-ocr-assets.mjs), not a CDN.
    workerPath: "/tesseract/worker.min.js",
    corePath: "/tesseract",
    langPath: "/tesseract/lang",
    logger: (m) => {
      if (m.status === "recognizing text") {
        onProgress?.(`${currentLabel}… ${Math.round(m.progress * 100)}%`);
      }
    },
  });
  return {
    recognize: async (image, label) => {
      currentLabel = label;
      const result = await worker.recognize(image);
      return result.data.text;
    },
    close: async () => {
      await worker.terminate();
    },
  };
}
