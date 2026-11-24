// FILE: frontend/app/dashboard/reader/page.tsx | TRY THE DOCUMENT READER (M1: document type + fields)
// Upload one of your documents. The file stays on this device; only its text goes to SAHARA's reader, which keeps
// nothing. The page shows what SAHARA understood: the kind of document, every figure it found, what it couldn't find, and anything that doesn't add up.
'use client';

import { useRef, useState } from 'react';
import { DOC_NAMES, DOC_TYPES, fieldsFor, readDocument, type DocType } from '@/lib/extract';
import type { ReadDocument } from '@/lib/extract';
import { NotYourDocumentError } from '@/lib/docOwner';
import styles from './reader.module.css';

export default function ReaderPage() {
  const input = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [doc, setDoc] = useState<ReadDocument | null>(null);
  const [showText, setShowText] = useState(false);

  async function handle(file: File) {
    setError(null);
    setDoc(null);
    setStatus('Opening file…');
    try {
      setDoc(await readDocument(file, { onProgress: setStatus, confirmOwner: async (q) => window.confirm(q) }));
    } catch (e) {
      setError(e instanceof NotYourDocumentError || e instanceof Error ? e.message : "This file couldn't be read.");
    } finally {
      setStatus(null);
      if (input.current) input.current.value = '';
    }
  }

  async function changeType(type: DocType) {
    if (!doc) return;
    setStatus('Reading again as ' + DOC_NAMES[type].toLowerCase() + '…');
    try {
      const again = await fieldsFor(doc.text, type, doc.method, setStatus);
      setDoc({ ...doc, ...again, warnings: again.warnings, type, typeName: DOC_NAMES[type], typeUnsure: false });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read the fields.');
    } finally {
      setStatus(null);
    }
  }

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Document reader</h1>
      <p className={styles.sub}>
        Upload a salary certificate, bank certificate or statement, a bill, a receipt or an invoice. The file stays on
        this device: only its text is sent to SAHARA&apos;s reader, which keeps nothing. Only your own documents are accepted.
      </p>
      <div className={styles.drop} role="button" tabIndex={0} onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}>
        Choose a PDF, photo or scan
      </div>
      <input ref={input} type="file" hidden accept=".pdf,image/*,.xlsx,.xls,.csv"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) handle(f); }} />
      {status && <p className={styles.status} aria-live="polite">{status}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}

      {doc && (
        <section className={styles.card}>
          <div>
            <span className={styles.type}>{doc.typeName}</span>
            <span className={styles.conf}>{Math.round(doc.typeConfidence * 100)}% sure · read from {doc.method === 'ocr' ? 'a photo / scan (OCR)' : doc.method === 'pdf-text' ? "the PDF's text" : 'a spreadsheet'}</span>
            <label className={styles.conf}>Not right?
              <select value={doc.type} onChange={(e) => changeType(e.target.value as DocType)}>
                {DOC_TYPES.map((t) => <option key={t} value={t}>{DOC_NAMES[t]}</option>)}
              </select>
            </label>
          </div>

          {doc.fields.length > 0 && (
            <table className={styles.table}>
              <tbody>
                {doc.fields.map((f) => (
                  <tr key={f.key}>
                    <td>{f.label}</td>
                    <td>
                      {f.value}{f.check && <span className={styles.flag}>check this ({Math.round(f.confidence * 100)}%)</span>}
                      <div className={styles.evidence} title="Where this was read from">“{f.evidence}”</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {doc.missing.length > 0 && <p className={styles.status}>Not found, type in: {doc.missing.join(', ')}.</p>}
          {(doc.checks.length > 0 || doc.warnings.length > 0) && (
            <ul className={styles.list}>
              {[...doc.warnings, ...doc.checks.map((c) => c.message)].map((w) => <li key={w} className={styles.warn}>{w}</li>)}
            </ul>
          )}
          <p className={styles.status}>
            <button type="button" onClick={() => setShowText(!showText)}>{showText ? 'Hide' : 'Show'} the text that was read</button>
          </p>
          {showText && <pre className={styles.text}>{doc.text}</pre>}
        </section>
      )}
    </main>
  );
}
