"use client";

import { useRef, useState } from "react";
import type { UploadItem } from "@/lib/intake/config";
import type { UploadEntry } from "@/lib/intake/storage";
import { parseDocument, type ParseContext } from "@/lib/intake/extract/parsers";
import { readDocumentText } from "@/lib/intake/extract/readText";
import { assertOwnDocument, NotYourDocumentError } from "@/lib/docOwner";
import { canConfirm, cleanAmount, formatAmount, newId, type ItemStatus } from "@/lib/intake/progress";
import StatusStamp from "./StatusStamp";
import styles from "./documents.module.css";

const MAX_FILE_BYTES = 10 * 1024 * 1024;

const METHOD_NOTE: Record<UploadEntry["method"], string> = {
  "pdf-text": "Read directly from the PDF's text.",
  ocr: "Read by scanning the image. Scans can be misread, so check every figure.",
  spreadsheet: "Read from the spreadsheet cells.",
  none: "Attached as a record.",
};

interface Props {
  item: UploadItem;
  entries: UploadEntry[];
  status: ItemStatus;
  context: ParseContext;
  onAdd: (entry: UploadEntry) => void;
  onUpdate: (id: string, patch: Partial<UploadEntry>) => void;
  onRemove: (id: string) => void;
}

export default function UploadCard({ item, entries, status, context, onAdd, onUpdate, onRemove }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<{ fileName: string; message: string } | null>(null);
  const [error, setError] = useState("");

  const canAddMore = item.multiple || entries.length === 0;

  async function handleFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow choosing the same file again
    if (!file) return;
    setError("");

    if (file.size > MAX_FILE_BYTES) {
      setError("This file is larger than 10 MB. Please upload a smaller file.");
      return;
    }

    if (item.extractor === "attach-only") {
      onAdd({
        id: newId(),
        fileName: file.name,
        method: "none",
        fields: [],
        warnings: [],
        rawText: "",
        status: "confirmed",
        addedAt: new Date().toISOString(),
      });
      return;
    }

    setBusy({ fileName: file.name, message: "Opening file…" });
    try {
      const { text, method } = await readDocumentText(file, (message) =>
        setBusy({ fileName: file.name, message })
      );
      if (text.replace(/\s/g, "").length < 20) {
        throw new Error("No readable text was found in this file.");
      }
      const ownerWarning = await assertOwnDocument(text, method);
      const parsed = parseDocument(item.extractor, text, context);
      const fields = parsed.fields;
      const warnings = ownerWarning ? [ownerWarning, ...parsed.warnings] : parsed.warnings;
      const forReview = fields.map((f) => ({
        ...f,
        // Show amounts with commas so they're easy to check against the paper.
        value: f.type === "amount" && /^-?\d+(\.\d+)?$/.test(f.value) ? Number(f.value).toLocaleString("en-PK") : f.value,
        // Anything read by OCR needs a human check, however clearly it was labelled.
        confidence: method === "ocr" ? ("low" as const) : f.confidence,
      }));
      onAdd({
        id: newId(),
        fileName: file.name,
        method,
        fields: forReview,
        warnings,
        rawText: text,
        status: "review",
        addedAt: new Date().toISOString(),
      });
    } catch (err) {
      console.error("Could not read document:", err);
      setError(
        err instanceof NotYourDocumentError
          ? err.message
          : err instanceof Error && err.message.startsWith("No readable text")
          ? "We couldn't read any text in this file. Try a clearer photo, or download the PDF version from your bank or employer."
          : "We couldn't read this file. Check it isn't password-protected, or try a different copy."
      );
    } finally {
      setBusy(null);
    }
  }

  function setFieldValue(entry: UploadEntry, key: string, value: string) {
    onUpdate(entry.id, {
      fields: entry.fields.map((f) => (f.key === key ? { ...f, value, confidence: "high" } : f)),
    });
  }

  function confirm(entry: UploadEntry) {
    onUpdate(entry.id, {
      status: "confirmed",
      fields: entry.fields.map((f) => (f.type === "amount" ? { ...f, value: cleanAmount(f.value) } : f)),
    });
  }

  return (
    <div className={styles.card}>
      <div className={styles.cardHead}>
        <div>
          <span className={`${styles.kindTag} ${styles.kindUpload}`}>UPLOAD</span>
          <h3 className={styles.cardTitle}>{item.label}</h3>
          <p className={styles.cardDetail}>{item.detail}</p>
        </div>
        <StatusStamp status={status} />
      </div>

      {entries.map((entry) =>
        entry.status === "review" && item.extractor !== "attach-only" ? (
          <div key={entry.id} className={styles.review}>
            <div className={styles.reviewHead}>
              <p className={styles.fileName}>{entry.fileName}</p>
              <p className={styles.methodNote}>{METHOD_NOTE[entry.method]}</p>
            </div>

            {entry.warnings.length > 0 && (
              <ul className={styles.warnings}>
                {entry.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            )}

            <p className={styles.reviewPrompt}>
              Check each figure against your document and correct anything that&apos;s wrong.
            </p>

            {entry.fields.map((field) => {
              const flagged = field.confidence === "low" || field.value.trim() === "";
              return (
                <div key={field.key} className={`${styles.reviewRow} ${flagged ? styles.reviewRowFlagged : ""}`}>
                  <label className={styles.reviewLabel} htmlFor={`${entry.id}-${field.key}`}>
                    {field.label}
                  </label>
                  <input
                    id={`${entry.id}-${field.key}`}
                    className={styles.reviewInput}
                    value={field.value}
                    inputMode={field.type === "amount" ? "decimal" : undefined}
                    placeholder="Not found — type it in"
                    onChange={(e) => setFieldValue(entry, field.key, e.target.value)}
                  />
                  <span className={`${styles.readStamp} ${flagged ? styles.readStampFlag : ""}`}>
                    {field.value.trim() === "" ? "MISSING" : flagged ? "VERIFY" : "READ OK"}
                  </span>
                </div>
              );
            })}

            <details className={styles.rawText}>
              <summary>See the text we read</summary>
              <textarea readOnly value={entry.rawText} rows={8} />
            </details>

            <div className={styles.reviewActions}>
              <button className={styles.secondaryBtn} onClick={() => onRemove(entry.id)}>
                Remove
              </button>
              <button
                className={styles.confirmBtn}
                disabled={!canConfirm(entry, item.extractor)}
                onClick={() => confirm(entry)}
              >
                {canConfirm(entry, item.extractor) ? "These Figures Are Correct" : "Fill In the Missing Figures"}
              </button>
            </div>
          </div>
        ) : (
          <div key={entry.id} className={styles.confirmed}>
            <div className={styles.confirmedHead}>
              <p className={styles.fileName}>{entry.fileName}</p>
              <div className={styles.inlineActions}>
                {item.extractor !== "attach-only" && (
                  <button className={styles.textBtn} onClick={() => onUpdate(entry.id, { status: "review" })}>
                    Edit
                  </button>
                )}
                <button className={styles.textBtn} onClick={() => onRemove(entry.id)}>
                  Remove
                </button>
              </div>
            </div>
            {entry.fields.length > 0 && (
              <dl className={styles.summary}>
                {entry.fields
                  .filter((f) => f.value.trim() !== "")
                  .map((f) => (
                    <div key={f.key} className={styles.summaryRow}>
                      <dt>{f.label}</dt>
                      <dd>{f.type === "amount" ? formatAmount(f.value) : f.value}</dd>
                    </div>
                  ))}
              </dl>
            )}
          </div>
        )
      )}

      {busy && (
        <div className={styles.busy}>
          <p className={styles.fileName}>{busy.fileName}</p>
          <p className={styles.busyText}>{busy.message}</p>
          <div className={styles.busyTrack}>
            <div className={styles.busyBar} />
          </div>
        </div>
      )}

      {error && <div className={styles.error}>{error}</div>}

      {canAddMore && !busy && (
        <>
          <input
            ref={inputRef}
            type="file"
            accept={item.accept}
            onChange={handleFile}
            className={styles.hiddenInput}
          />
          <button className={styles.uploadBtn} onClick={() => inputRef.current?.click()}>
            {entries.length > 0 && item.addLabel ? `+ ${item.addLabel}` : `Upload ${item.label}`}
          </button>
        </>
      )}
    </div>
  );
}
