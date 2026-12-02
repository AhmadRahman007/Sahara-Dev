"use client";

import { useRef, useState } from "react";
import { readDoc, READER_NAMES, type Pending, type Reading } from "./readDoc";
import type { Reader } from "./spec";
import styles from "./board.module.css";

interface Props {
  reader: Reader;
  label?: string;
  onRead: (reading: Reading) => void;
  disabled?: boolean;
}

/** "Upload" button: SAHARA's reader reads the document as this type, the ownership check runs, and the figures
 *  come back for the board (after the user confirms the document is theirs, when that's in doubt). */
export default function DocUpload({ reader, label, onRead, disabled }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [fileName, setFileName] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const reading = status === "reading";

  function apply(r: Reading) {
    onRead(r);
    setPending(null);
    const found = Object.keys(r.values).length;
    setNotes([
      ...(found ? [] : ["No figures found. Type them in from the document."]),
      ...(r.notFound.length ? [`Not found, please type in: ${r.notFound.join(", ")}.`] : []),
      ...r.warnings,
    ]);
    setStatus(found ? `Read ${found} figure${found === 1 ? "" : "s"}. Check them below.` : null);
  }

  async function handle(file: File) {
    setError(null);
    setNotes([]);
    setPending(null);
    setFileName(file.name);
    setStatus("reading");
    try {
      const p = await readDoc(file, reader);
      if (p.confirm) {
        setPending(p);
        setStatus(null);
      } else apply(p.reading);
    } catch (e) {
      setStatus(null);
      setError(e instanceof Error ? e.message : "This file couldn't be read.");
    } finally {
      if (input.current) input.current.value = "";
    }
  }

  return (
    <div className={styles.upload}>
      <button type="button" className={styles.uploadBtn} disabled={disabled || reading} onClick={() => input.current?.click()}>
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden>
          <path d="M8 11V2.5M4.5 6 8 2.5 11.5 6M2.5 10.5v3h11v-3" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        {label ?? `Read ${READER_NAMES[reader].toLowerCase()}`}
      </button>
      <input
        ref={input}
        type="file"
        hidden
        accept="application/pdf,image/*"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handle(f);
        }}
      />
      {(reading || status || fileName) && (
        <span className={styles.uploadStatus} aria-live="polite">
          {fileName && <strong>{fileName}</strong>}{" "}
          {reading ? "Reading… (the first document can take a couple of minutes while the reader wakes up)" : status}
        </span>
      )}
      {pending && (
        <div className={styles.uploadNotes} role="alertdialog" aria-label="Is this your document?">
          <p>{pending.confirm}</p>
          <button type="button" className={styles.ghostBtn} onClick={() => apply(pending.reading)}>Yes, it is mine. Use it</button>{" "}
          <button type="button" className={styles.removeBtn} onClick={() => { setPending(null); setFileName(null); }}>Don&apos;t use it</button>
        </div>
      )}
      {error && (
        <span className={styles.issue} role="alert">
          {error}
        </span>
      )}
      {notes.length > 0 && (
        <ul className={styles.uploadNotes}>
          {notes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
