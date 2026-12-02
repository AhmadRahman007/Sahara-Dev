// FILE: frontend/lib/statementPdf.ts | READ A BANK STATEMENT PDF'S TRANSACTIONS IN THE BROWSER (NO MODEL)
// Digital statements (HBL, Meezan, NayaPay, SadaPay, ...) carry a text layer. pdf.js gives every piece of text with
// its position; the rows are rebuilt from that, the same way for every bank:
//   - a line that starts with a date and has amounts on it starts a transaction; the lines under it, close
//     together, continue its description (until the next date line);
//   - the right-most amount on the date line is the running balance;
//   - the other amount is money in or out: its sign on the statement ("-Rs. 270", "1,200.00 Dr"), else the
//     Debit / Credit column it sits under, else the change in the balance decides.
// Every balance must follow from the one before: a row that doesn't add up is reported, never guessed.
// A scanned PDF (no text layer) is reported as such. The file never leaves the browser.
// parseStatement() is plain code with no browser dependencies: tested in tests/statementPdf.test.mjs.

export interface TextItem { page: number; x: number; y: number; str: string }
export interface Row { id: string; date: string; narration: string; debit: number; credit: number; balance: number }
export interface ParsedStatement {
  transactions: Row[];
  opening_balance: number | null; // null when the first row's direction can't be known: the user enters it
  closing_balance: number | null;
  problems: string[]; // rows that don't add up: the statement is not used until these are resolved
  notes: string[];
}

const MONTHS: Record<string, number> = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12 };
const pad = (n: number) => String(n).padStart(2, '0');

/** "01 Nov 2026", "01-Nov-26", "01/11/2026" (day first), "2026-11-01" -> "2026-11-01"; anything else -> null. */
export function parseDate(s: string): string | null {
  // A time printed in the same piece ("11 Nov 2026 11:11", "01/11/2026 13:05:22 PM") is dropped.
  const t = s.trim().replace(/,/g, ' ').replace(/\s+/g, ' ').replace(/ \d{1,2}:\d{2}(:\d{2})?( ?[ap]m)?$/i, '');
  let m = t.match(/^(\d{1,2})[ \-/.]([A-Za-z]{3,4})[a-z]*[ \-/.](\d{2,4})$/);
  if (m) {
    const mon = MONTHS[m[2].toLowerCase()];
    const y = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
    return mon ? valid(y, mon, Number(m[1])) : null;
  }
  m = t.match(/^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$/);
  if (m) return valid(m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]), Number(m[2]), Number(m[1]));
  m = t.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (m) return valid(Number(m[1]), Number(m[2]), Number(m[3]));
  return null;
}
function valid(y: number, m: number, d: number): string | null {
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d ? `${y}-${pad(m)}-${pad(d)}` : null;
}

/** A cell that is only an amount: "-Rs. 270", "Rs. 19,781.08", "1,200.00 Dr", "(500.00)", "PKR 2,000". */
export function parseAmount(s: string): { value: number; sign: -1 | 1 | 0 } | null {
  let t = s.trim().replace(/\s+/g, ' ');
  let sign: -1 | 1 | 0 = 0;
  if (/^\(.*\)$/.test(t)) { sign = -1; t = t.slice(1, -1).trim(); }
  if (/^-/.test(t)) { sign = -1; t = t.slice(1).trim(); } else if (/^\+/.test(t)) { sign = 1; t = t.slice(1).trim(); }
  const prefixed = /^(rs\.?|pkr)\s*/i.test(t);
  t = t.replace(/^(rs\.?|pkr)\s*/i, '');
  if (/^-/.test(t)) { sign = -1; t = t.slice(1).trim(); }
  const suffix = t.match(/\s?(dr|cr)\.?$/i);
  if (suffix) { sign = suffix[1].toLowerCase() === 'dr' ? -1 : 1; t = t.slice(0, -suffix[0].length).trim(); }
  if (!/^\d{1,3}(,\d{3})*(\.\d{1,2})?$|^\d+(\.\d{1,2})?$/.test(t)) return null;
  // A bare whole number without commas or a currency mark is too easily a reference number: not an amount.
  if (!prefixed && !suffix && !/[.,]/.test(t)) return null;
  return { value: Number(t.replace(/,/g, '')), sign };
}

const TIME = /^(\d{1,2}:\d{2}(:\d{2})?\s?(am|pm)?|am|pm)$/i;
const NOISE = /^(service charges? (rs\.? ?)?0(\.0+)?|carried forward|brought forward|page \d+( of \d+)?)$/i;
const OPENING_ROW = /opening balance|brought forward|balance b\/?f|balance forward|previous balance/i;

interface Line { page: number; y: number; cells: { x: number; str: string }[] }

/** Text pieces at (almost) the same height on a page form one line, left to right. */
export function toLines(items: TextItem[], tolerance = 3): Line[] {
  const sorted = items.filter((i) => i.str.trim()).sort((a, b) => a.page - b.page || b.y - a.y || a.x - b.x);
  const lines: Line[] = [];
  for (const it of sorted) {
    const last = lines[lines.length - 1];
    if (last && last.page === it.page && Math.abs(last.y - it.y) <= tolerance) last.cells.push({ x: it.x, str: it.str.trim() });
    else lines.push({ page: it.page, y: it.y, cells: [{ x: it.x, str: it.str.trim() }] });
  }
  for (const l of lines) {
    l.cells.sort((a, b) => a.x - b.x);
    // "Rs." and "19,781.08" printed as two pieces next to each other: join them.
    const joined: { x: number; str: string }[] = [];
    for (const c of l.cells) {
      const prev = joined[joined.length - 1];
      if (prev && /^-?(rs\.?|pkr)$/i.test(prev.str) && parseAmount(`${prev.str} ${c.str}`)) prev.str = `${prev.str} ${c.str}`;
      else joined.push({ ...c });
    }
    l.cells = joined;
  }
  return lines;
}

/** Debit / credit column positions from the table header, if the statement has separate columns. */
function headerColumns(lines: Line[]): { debit?: number; credit?: number } {
  for (const l of lines) {
    const words = l.cells.map((c) => c.str.toLowerCase());
    if (!words.some((w) => /balance/.test(w)) || !words.some((w) => /date|time|description|particulars|narration/.test(w))) continue;
    const debit = l.cells.find((c) => /^(debit|withdrawals?|dr\.?|paid out|money out)$/i.test(c.str));
    const credit = l.cells.find((c) => /^(credit|deposits?|cr\.?|paid in|money in)$/i.test(c.str));
    if (debit && credit) return { debit: debit.x, credit: credit.x };
  }
  return {};
}

export function parseStatement(items: TextItem[], accountId: string): ParsedStatement {
  const lines = toLines(items);
  const cols = headerColumns(lines);
  const notes: string[] = [];
  const problems: string[] = [];
  type Raw = { date: string; text: string[]; amounts: { x: number; value: number; sign: -1 | 1 | 0 }[]; ref?: string; page: number; lastY: number };
  const raws: Raw[] = [];
  let openingFromRow: number | null = null;
  let current: Raw | null = null;

  for (const l of lines) {
    const date = parseDate(l.cells[0].str);
    const amounts = l.cells.map((c) => ({ x: c.x, a: parseAmount(c.str) })).filter((c) => c.a)
      .map((c) => ({ x: c.x, value: c.a!.value, sign: c.a!.sign }));
    if (date && amounts.length) {
      const text = l.cells.slice(1).filter((c) => !parseAmount(c.str) && !TIME.test(c.str)).map((c) => c.str);
      if (amounts.length === 1 && OPENING_ROW.test(text.join(' '))) {
        if (!raws.length) openingFromRow = amounts[0].value * (amounts[0].sign === -1 ? -1 : 1);
        current = null;
        continue;
      }
      current = { date, text, amounts, page: l.page, lastY: l.y };
      raws.push(current);
      continue;
    }
    // A line under a transaction, close to it: more of its description (or its reference).
    if (current && l.page === current.page && current.lastY - l.y <= 18 && !amounts.length) {
      current.lastY = l.y;
      for (const c of l.cells) {
        const s = c.str;
        if (TIME.test(s) || NOISE.test(s)) continue;
        const ref = s.match(/^(transaction id|trx id|txn id|reference|ref\.? no\.?|tid)[:\s]+(\S+)$/i);
        if (ref) { current.ref = ref[2]; continue; }
        current.text.push(s);
      }
    } else if (!(current && l.page === current.page && current.lastY - l.y <= 18)) {
      current = null; // a header, footer or summary line ends the transaction above it
    }
  }

  if (!raws.length) {
    return { transactions: [], opening_balance: null, closing_balance: null, notes,
      problems: ['No transactions were found. If this is a scanned statement or a photo, it has no text to read: add the CSV export instead.'] };
  }
  // Newest first on the statement: turn it round.
  if (raws.length > 1 && raws[0].date > raws[raws.length - 1].date) { raws.reverse(); notes.push('The statement lists the newest first; rows were put in date order.'); }

  const rows: Row[] = [];
  let prev: number | null = openingFromRow;
  let opening: number | null = openingFromRow;
  raws.forEach((r, i) => {
    const balanceCell = r.amounts[r.amounts.length - 1];
    const balance = balanceCell.value * (balanceCell.sign === -1 ? -1 : 1);
    const others = r.amounts.slice(0, -1).filter((a) => a.value !== 0);
    const where = `${r.date} "${r.text.join(' ').slice(0, 60)}"`;
    if (others.length !== 1) {
      problems.push(`${where}: expected one amount and a balance, found ${others.length} amount(s).`);
      prev = balance;
      return;
    }
    const a = others[0];
    let dir: -1 | 1 | 0 = a.sign;
    if (!dir && cols.debit !== undefined && cols.credit !== undefined) dir = Math.abs(a.x - cols.debit) < Math.abs(a.x - cols.credit) ? -1 : 1;
    if (!dir && prev !== null) {
      const delta = Math.round((balance - prev) * 100) / 100;
      if (Math.abs(Math.abs(delta) - a.value) < 0.01) dir = delta < 0 ? -1 : 1;
    }
    if (!dir) {
      problems.push(`${where}: can't tell whether ${a.value.toLocaleString('en-PK')} went in or out.`);
      prev = balance;
      return;
    }
    const signed = dir * a.value;
    if (i === 0 && opening === null) opening = Math.round((balance - signed) * 100) / 100;
    if (prev !== null && Math.abs(prev + signed - balance) >= 0.01) {
      problems.push(`${where}: the balance ${balance.toLocaleString('en-PK')} doesn't follow from the one before (${prev.toLocaleString('en-PK')} ${signed < 0 ? '−' : '+'} ${a.value.toLocaleString('en-PK')}).`);
    }
    prev = balance;
    const narration = r.text.join(' ').replace(/\s+/g, ' ').trim() || 'Transaction';
    rows.push({ id: `${accountId}:${r.ref ?? `pdf-${i + 1}`}`, date: r.date, narration,
      debit: dir < 0 ? a.value : 0, credit: dir > 0 ? a.value : 0, balance });
  });
  const ids = new Set<string>();
  for (const r of rows) { if (ids.has(r.id)) r.id = `${r.id}:${rows.indexOf(r) + 1}`; ids.add(r.id); }
  return { transactions: rows, opening_balance: opening, closing_balance: rows.length ? rows[rows.length - 1].balance : null, problems, notes };
}

/** Browser: every text piece of the PDF with its page and position. Empty for a scanned PDF. */
export async function pdfTextItems(file: File): Promise<TextItem[]> {
  const pdfjs = await import('pdfjs-dist');
  pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString();
  const pdf = await pdfjs.getDocument({ data: await file.arrayBuffer() }).promise;
  const items: TextItem[] = [];
  for (let n = 1; n <= pdf.numPages; n++) {
    const content = await (await pdf.getPage(n)).getTextContent();
    for (const it of content.items) {
      if ('str' in it && it.str.trim()) items.push({ page: n, x: it.transform[4], y: it.transform[5], str: it.str });
    }
  }
  return items;
}
