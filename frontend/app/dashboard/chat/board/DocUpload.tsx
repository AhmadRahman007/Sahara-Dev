"use client";

import { useRef, useState } from "react";
import { readDoc, READER_NAMES, type Reading } from "./readDoc";
import type { Reader } from "./spec";
import styles from "./board.module.css";

interface Props {
  reader: Reader;
  label?: string;
  onRead: (reading: Reading) => void;
  disabled?: boolean;
}

/** "Upload" button that reads a document in the browser and hands back its figures. */
export default function DocUpload({ reader, label, onRead, disabled }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [fileName, setFileName] = useState<string | null>(null);

  async function handle(file: File) {
    setError(null);
    setNotes([]);
    setFileName(file.name);
    setStatus("Reading…");
    try {
      const reading = await readDoc(file, reader, (m) => setStatus(m));
      onRead(reading);
      const found = Object.keys(reading.values).length;
      setNotes([
        ...(found ? [] : ["No figures found. Type them in from the document."]),
        ...(reading.notFound.length ? [`Not found, please type in: ${reading.notFound.join(", ")}.`] : []),
        ...reading.warnings,
      ]);
      setStatus(found ? `Read ${found} figure${found === 1 ? "" : "s"}. Check them below.` : null);
    } catch (e) {
      setStatus(null);
      setError(e instanceof Error ? e.message : "This file couldn't be read.");
    } finally {
      if (input.current) input.current.value = "";
    }
  }

  return (
    <div className={styles.upload}>
      <button
        type="button"
        className={styles.uploadBtn}
        disabled={disabled || status === "Reading…"}
        onClick={() => input.current?.click()}
      >
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden>
          <path d="M8 11V2.5M4.5 6 8 2.5 11.5 6M2.5 10.5v3h11v-3" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        {label ?? `Read ${READER_NAMES[reader].toLowerCase()}`}
      </button>
      <input
        ref={input}
        type="file"
        hidden
        accept=".pdf,image/*,.xlsx,.xls,.csv"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handle(f);
        }}
      />
      {(status || fileName) && (
        <span className={styles.uploadStatus} aria-live="polite">
          {fileName && <strong>{fileName}</strong>} {status}
        </span>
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
