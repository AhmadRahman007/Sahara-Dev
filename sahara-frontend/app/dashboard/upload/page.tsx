"use client";

import { useState, useRef } from "react";
import Tesseract from "tesseract.js";
import * as pdfjsLib from "pdfjs-dist";
import * as XLSX from "xlsx";
import { useRouter } from "next/navigation";
import { saveDocument, type SourceFormat } from "@/lib/localDB";
import styles from "./upload.module.css";

// pdfjs needs its worker script resolved as an asset URL under webpack/Next.js.
// If your bundler doesn't resolve this (Turbopack has had rough edges with
// pdf.js workers historically), copy
// node_modules/pdfjs-dist/build/pdf.worker.min.mjs into /public and point
// workerSrc at "/pdf.worker.min.mjs" instead.
pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url
).toString();

const MAX_FILE_BYTES = 10 * 1024 * 1024; // 10MB — matches SDS Business Rule BR-2

interface FieldValue {
  value: string;
  confidence: "high" | "low";
}

interface ExtractedFields {
  employeeName: FieldValue;
  employeeId: FieldValue;
  salary: FieldValue;
  month: FieldValue;
}

function emptyField(): FieldValue {
  return { value: "", confidence: "low" };
}

function emptyFields(): ExtractedFields {
  return {
    employeeName: emptyField(),
    employeeId: emptyField(),
    salary: emptyField(),
    month: emptyField(),
  };
}

/** Detects which of the three FE-1 formats a file belongs to. */
function detectSourceFormat(file: File): SourceFormat | "unsupported" {
  const name = file.name.toLowerCase();

  if (file.type.startsWith("image/")) return "image";
  if (file.type === "application/pdf" || name.endsWith(".pdf")) return "pdf";

  const spreadsheetExtensions = [".xlsx", ".xls", ".csv"];
  if (spreadsheetExtensions.some((ext) => name.endsWith(ext))) {
    return "spreadsheet";
  }

  return "unsupported";
}

/**
 * Cleans up a scanned document before it reaches Tesseract:
 * grayscale -> contrast stretch -> binarize.
 * This is the single biggest lever for accuracy on phone-camera
 * photos of salary slips (uneven lighting, low contrast paper).
 *
 * Accepts Blob rather than File so the same function serves both directly
 * uploaded images and PDF pages rasterized to canvas.
 */
async function preprocessImage(source: Blob): Promise<Blob> {
  const bitmap = await createImageBitmap(source);
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;

  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas not supported in this browser.");
  ctx.drawImage(bitmap, 0, 0);

  const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const data = imageData.data;
  const pixelCount = data.length / 4;
  const gray = new Uint8ClampedArray(pixelCount);

  let min = 255;
  let max = 0;
  for (let i = 0; i < pixelCount; i++) {
    const offset = i * 4;
    const g = 0.299 * data[offset] + 0.587 * data[offset + 1] + 0.114 * data[offset + 2];
    gray[i] = g;
    if (g < min) min = g;
    if (g > max) max = g;
  }

  const range = Math.max(max - min, 1);
  const threshold = 150;
  for (let i = 0; i < pixelCount; i++) {
    const stretched = ((gray[i] - min) / range) * 255;
    const value = stretched > threshold ? 255 : 0;
    const offset = i * 4;
    data[offset] = value;
    data[offset + 1] = value;
    data[offset + 2] = value;
  }

  ctx.putImageData(imageData, 0, 0);

  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("Could not process this image."));
    }, "image/png");
  });
}

/**
 * Rasterizes every page of a PDF into a PNG blob at 2x scale (sharper input
 * for Tesseract than 1x). Entirely client-side — the PDF bytes never leave
 * the browser, consistent with the rest of the privacy-first architecture.
 */
async function renderPdfToPageBlobs(
  file: File,
  onPageProgress?: (current: number, total: number) => void
): Promise<Blob[]> {
  const arrayBuffer = await file.arrayBuffer();
  const pdf = await pdfjsLib.getDocument({ data: arrayBuffer }).promise;
  const blobs: Blob[] = [];

  for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber++) {
    onPageProgress?.(pageNumber, pdf.numPages);

    const page = await pdf.getPage(pageNumber);
    const viewport = page.getViewport({ scale: 2 });
    const canvas = document.createElement("canvas");
    canvas.width = viewport.width;
    canvas.height = viewport.height;

    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas not supported in this browser.");

    await page.render({ canvas, canvasContext: ctx, viewport }).promise;

    const blob: Blob = await new Promise((resolve, reject) => {
      canvas.toBlob((b) => {
        if (b) resolve(b);
        else reject(new Error("Could not rasterize PDF page " + pageNumber));
      }, "image/png");
    });
    blobs.push(blob);
  }

  return blobs;
}

type SheetRow = (string | number)[];

/** Reads the first sheet of an xlsx/xls/csv file into a 2D array of cells. */
async function readSpreadsheetRows(file: File): Promise<SheetRow[]> {
  const name = file.name.toLowerCase();

  if (name.endsWith(".csv")) {
    // Simple comma-split: adequate for clean bank/payroll exports, which is
    // the expected input here. Quoted-comma CSVs are a known limitation —
    // not worth a second parsing library for this scope.
    const text = await file.text();
    return text
      .split(/\r?\n/)
      .filter((line) => line.trim().length > 0)
      .map((line) => line.split(","));
  }

  const buffer = await file.arrayBuffer();
  const workbook = XLSX.read(buffer, { type: "array" });
  const firstSheet = workbook.Sheets[workbook.SheetNames[0]];
  return XLSX.utils.sheet_to_json<SheetRow>(firstSheet, {
    header: 1,
    defval: "",
  });
}

/**
 * Flattens spreadsheet rows into a single text blob so the existing
 * line-based regex parser (parseOCRText) can run unchanged — a payroll
 * export with "Employee Name" in one cell and the value in the next reads
 * the same way a label/value pair does on a scanned slip. This avoids
 * maintaining a second, parallel field-extraction path just for tabular
 * input.
 */
async function spreadsheetToPseudoText(file: File): Promise<string> {
  const rows = await readSpreadsheetRows(file);
  return rows.map((row) => row.map(String).join("  ")).join("\n");
}

function parseOCRText(raw: string): ExtractedFields {
  const text = raw.replace(/\s+/g, " ").trim();
  const lines = raw
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l.length > 0);

  // ── Employee Name ──
  let employeeName: FieldValue = emptyField();
  const nameMatch = text.match(
    /Employee\s+Name\s*[:：-]?\s*([A-Za-z\s]+?)(?=\s+Employee|\s+Designation|\s+Date|$)/i
  );
  if (nameMatch) {
    employeeName = { value: nameMatch[1].trim(), confidence: "high" };
  } else {
    for (let i = 0; i < lines.length; i++) {
      if (/employee\s*name/i.test(lines[i])) {
        const sameLine = lines[i].match(/employee\s*name\s*[:：-]\s*(.+)/i);
        if (sameLine && sameLine[1].trim().length > 2) {
          employeeName = {
            value: sameLine[1].trim().split(/\s{2,}|Designation|Employee/)[0].trim(),
            confidence: "low",
          };
          break;
        }
        if (i + 1 < lines.length && lines[i + 1].length > 2) {
          employeeName = {
            value: lines[i + 1].split(/\s{2,}|Designation|Employee/)[0].trim(),
            confidence: "low",
          };
          break;
        }
      }
    }
  }

  // ── Employee ID ──
  let employeeId: FieldValue = emptyField();
  const idMatch = text.match(/Employee.*?[:：-]?\s*([A-Z0-9]{4,})/i);
  if (idMatch) {
    employeeId = { value: idMatch[1], confidence: "high" };
  } else {
    for (const line of lines) {
      if (/employee|staff|emp/i.test(line)) {
        const numMatch = line.match(/([A-Z]*\d{4,})/);
        if (numMatch) {
          employeeId = { value: numMatch[1], confidence: "low" };
          break;
        }
      }
    }
  }

  // ── Salary ── (priority: Total Net Payable > Net Pay > Employee Net Pay > Net Salary)
  let salary: FieldValue = emptyField();
  const salaryPatterns = [
    /Total\s+Net\s+Payable\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
    /Net\s+Pay\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
    /Employee\s+Net\s+Pay\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
    /Net\s+Salary\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
  ];
  for (const pattern of salaryPatterns) {
    const match = text.match(pattern);
    if (match) {
      salary = { value: match[1].replace(/,/g, ""), confidence: "high" };
      break;
    }
  }
  if (!salary.value) {
    const amounts = text.match(/[₹₨Rp.]*\s*([\d,]{5,})/g);
    if (amounts && amounts.length > 0) {
      salary = {
        value: amounts[amounts.length - 1].replace(/[₹₨Rp.,\s]/g, ""),
        confidence: "low",
      };
    }
  }

  // ── Month / Pay Period ──
  let month: FieldValue = emptyField();
  const monthPatterns = [
    /(?:Payslip|Pay\s*Period|Month|Salary)\s+(?:for\s+)?(?:the\s+)?(?:month\s+of\s+)?([A-Za-z]+\s+\d{4})/i,
    /(?:December|January|February|March|April|May|June|July|August|September|October|November)\s+\d{4}/i,
  ];
  for (const pattern of monthPatterns) {
    const match = text.match(pattern);
    if (match) {
      month = { value: match[1] || match[0], confidence: "high" };
      break;
    }
  }

  return { employeeName, employeeId, salary, month };
}

/**
 * STUB — Module 2 (AI Tax Advisor) will replace this with a real call to the
 * same Ollama server used for chat, running nomic-embed-text on `rawText` to
 * produce a vector for semantic retrieval. rawText is persisted in
 * IndexedDB now specifically so Module 2 can backfill embeddings for every
 * document already uploaded, without re-running OCR/parsing.
 */
async function generateEmbeddingStub(rawText: string): Promise<number[] | null> {
  void rawText;
  return null;
}

type Stage = "idle" | "preprocessing" | "recognizing" | "done";

export default function UploadPage() {
  const router = useRouter();

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [sourceFormat, setSourceFormat] = useState<SourceFormat | null>(null);
  const [previewURL, setPreviewURL] = useState<string | null>(null);
  const [spreadsheetPreview, setSpreadsheetPreview] = useState<SheetRow[] | null>(null);
  const [rawText, setRawText] = useState<string>("");
  const [stage, setStage] = useState<Stage>("idle");
  const [progress, setProgress] = useState(0);
  const [pageInfo, setPageInfo] = useState<{ current: number; total: number } | null>(null);
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [savedMsg, setSavedMsg] = useState<string>("");

  const [fields, setFields] = useState<ExtractedFields>(emptyFields());
  const [showFields, setShowFields] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const isProcessing = stage === "preprocessing" || stage === "recognizing";

  function resetForNewFile() {
    setRawText("");
    setSpreadsheetPreview(null);
    setFields(emptyFields());
    setShowFields(false);
    setProgress(0);
    setPageInfo(null);
    setErrorMsg("");
    setSavedMsg("");
    setStage("idle");
  }

  async function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;

    if (file.size > MAX_FILE_BYTES) {
      setErrorMsg("File is larger than 10MB. Please upload a smaller file.");
      return;
    }

    const format = detectSourceFormat(file);
    if (format === "unsupported") {
      setErrorMsg(
        "Unsupported file type. Please upload a JPG/PNG image, a PDF, or a spreadsheet (XLSX/XLS/CSV)."
      );
      return;
    }

    setSelectedFile(file);
    setSourceFormat(format);
    resetForNewFile();

    if (format === "image") {
      setPreviewURL(URL.createObjectURL(file));
    } else {
      setPreviewURL(null);
    }

    if (format === "spreadsheet") {
      try {
        const rows = await readSpreadsheetRows(file);
        setSpreadsheetPreview(rows.slice(0, 6));
      } catch (err) {
        console.error("Spreadsheet preview failed:", err);
        setErrorMsg("Could not preview this spreadsheet. It may be corrupted or password-protected.");
      }
    }
  }

  async function handleRunOCR() {
    if (!selectedFile || !sourceFormat) return;

    setErrorMsg("");
    setRawText("");
    setShowFields(false);
    setProgress(0);
    setPageInfo(null);

    try {
      let combinedText = "";

      if (sourceFormat === "spreadsheet") {
        setStage("recognizing");
        combinedText = await spreadsheetToPseudoText(selectedFile);
        setProgress(100);
      } else if (sourceFormat === "image") {
        setStage("preprocessing");
        const cleaned = await preprocessImage(selectedFile);

        setStage("recognizing");
        const result = await Tesseract.recognize(cleaned, "eng", {
          logger: (m) => {
            if (m.status === "recognizing text") {
              setProgress(Math.round(m.progress * 100));
            }
          },
        });
        combinedText = result.data.text;
      } else {
        // PDF — rasterize each page, then OCR pages in sequence (AF 2.1: Multi-page Upload).
        setStage("preprocessing");
        const pageBlobs = await renderPdfToPageBlobs(selectedFile, (current, total) =>
          setPageInfo({ current, total })
        );

        setStage("recognizing");
        const pageTexts: string[] = [];
        for (let i = 0; i < pageBlobs.length; i++) {
          setPageInfo({ current: i + 1, total: pageBlobs.length });
          const cleaned = await preprocessImage(pageBlobs[i]);
          const result = await Tesseract.recognize(cleaned, "eng", {
            logger: (m) => {
              if (m.status === "recognizing text") {
                const pageShare = 100 / pageBlobs.length;
                setProgress(Math.round(i * pageShare + m.progress * pageShare));
              }
            },
          });
          pageTexts.push(result.data.text);
        }
        combinedText = pageTexts.join("\n\n--- page break ---\n\n");
      }

      setRawText(combinedText);
      const parsed = parseOCRText(combinedText);
      setFields(parsed);
      setShowFields(true);
      setStage("done");
    } catch (err) {
      console.error("Extraction failed:", err);
      setErrorMsg(
        sourceFormat === "spreadsheet"
          ? "Could not read this spreadsheet. Check that the file isn't corrupted or password-protected."
          : "Could not read this document. Try a clearer scan or a different file."
      );
      setStage("idle");
    }
  }

  function handleFieldChange(field: keyof ExtractedFields, value: string) {
    setFields((prev) => ({
      ...prev,
      [field]: { value, confidence: "high" },
    }));
  }

  async function handleSave() {
    if (!fields.employeeName.value && !fields.salary.value && !fields.month.value) {
      setErrorMsg("Nothing to save — extract a document first.");
      return;
    }

    try {
      const embedding = await generateEmbeddingStub(rawText);

      await saveDocument({
        fileName: selectedFile?.name || "Unknown file",
        savedAt: new Date().toISOString(),
        sourceFormat: sourceFormat ?? "image",
        employeeName: fields.employeeName.value,
        employeeId: fields.employeeId.value,
        salary: fields.salary.value,
        month: fields.month.value,
        rawText,
        embedding,
      });

      setSavedMsg("Committed to ledger.");
      setTimeout(() => router.push("/dashboard"), 900);
    } catch (err) {
      console.error("Save failed:", err);
      setErrorMsg("Save failed. Please try again.");
    }
  }

  const stageLabel =
    stage === "preprocessing"
      ? sourceFormat === "pdf" && pageInfo
        ? `Preparing page ${pageInfo.current} of ${pageInfo.total}…`
        : "Cleaning up scan…"
      : stage === "recognizing"
      ? sourceFormat === "spreadsheet"
        ? "Reading spreadsheet…"
        : sourceFormat === "pdf" && pageInfo
        ? `Reading page ${pageInfo.current} of ${pageInfo.total}… ${progress}%`
        : `Reading document… ${progress}%`
      : "";

  return (
    <div className={styles.page}>
      <div className={styles.topbar}>
        <span className={styles.topbarBrand}>SAHARA</span>
        <button className={styles.backBtn} onClick={() => router.push("/dashboard")}>
          ← Back to Dashboard
        </button>
      </div>

      <div className={styles.main}>
        <div className={styles.header}>
          <h1 className={styles.title}>Document Intake</h1>
          <p className={styles.subtitle}>
            UPLOAD A SALARY SLIP, PDF, OR SPREADSHEET — PROCESSED LOCALLY, NOTHING LEAVES THIS DEVICE
          </p>
        </div>
        <div className={styles.fileRef}>
          FILE STATUS:{" "}
          {selectedFile
            ? `${selectedFile.name.toUpperCase()} (${sourceFormat?.toUpperCase()})`
            : "NO DOCUMENT SELECTED"}
        </div>

        <div className={styles.splitLayout}>
          {/* ── LEFT: Upload + Preview ── */}
          <div className={styles.uploadCard}>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*,application/pdf,.pdf,.xlsx,.xls,.csv"
              onChange={handleFileChange}
              style={{ display: "none" }}
            />

            <div className={styles.uploadArea} onClick={() => fileInputRef.current?.click()}>
              <p className={styles.uploadText}>
                {selectedFile ? "Change File" : "Select Document"}
              </p>
              <p className={styles.uploadHint}>Supported: JPG, PNG, PDF, XLSX, XLS, CSV (max 10MB)</p>
            </div>

            {selectedFile && (
              <div className={styles.fileInfo}>
                <span>{selectedFile.name}</span>
                <span>{(selectedFile.size / 1024).toFixed(0)} KB</span>
              </div>
            )}

            {previewURL && (
              <div className={styles.preview}>
                <img src={previewURL} alt="Document preview" className={styles.previewImg} />
              </div>
            )}

            {spreadsheetPreview && (
              <div className={styles.spreadsheetPreview}>
                <table className={styles.spreadsheetTable}>
                  <tbody>
                    {spreadsheetPreview.map((row, i) => (
                      <tr key={i}>
                        {row.slice(0, 5).map((cell, j) => (
                          <td key={j}>{String(cell)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className={styles.spreadsheetNote}>
                  Showing first {spreadsheetPreview.length} rows
                </p>
              </div>
            )}

            {errorMsg && <div className={styles.errorBanner}>{errorMsg}</div>}

            {selectedFile && !isProcessing && !showFields && (
              <button onClick={handleRunOCR} className={styles.extractBtn}>
                {sourceFormat === "spreadsheet" ? "Extract Data" : "Extract Text"}
              </button>
            )}

            {isProcessing && (
              <div className={styles.progressBox}>
                <p className={styles.progressText}>{stageLabel}</p>
                <div className={styles.progressTrack}>
                  <div
                    className={styles.progressFill}
                    style={{ width: stage === "recognizing" ? `${progress}%` : "15%" }}
                  />
                </div>
              </div>
            )}
          </div>

          {/* ── RIGHT: Extracted fields ── */}
          {showFields && (
            <div className={styles.fieldsCard}>
              <div className={styles.fieldsHeader}>
                <p className={styles.fieldsTitle}>Extracted Data</p>
                <p className={styles.fieldsSubtitle}>
                  FIELDS MARKED VERIFY WERE READ WITH LOW CONFIDENCE — CHECK BEFORE SAVING
                </p>
              </div>

              <FieldRow
                label="Employee Name"
                field={fields.employeeName}
                onChange={(v) => handleFieldChange("employeeName", v)}
              />
              <FieldRow
                label="Employee ID"
                field={fields.employeeId}
                onChange={(v) => handleFieldChange("employeeId", v)}
              />
              <FieldRow
                label="Salary (PKR)"
                field={fields.salary}
                onChange={(v) => handleFieldChange("salary", v)}
              />
              <FieldRow
                label="Month / Pay Period"
                field={fields.month}
                onChange={(v) => handleFieldChange("month", v)}
              />

              <button onClick={handleSave} className={styles.saveBtn}>
                Commit to Ledger
              </button>
              {savedMsg && <p className={styles.savedNote}>{savedMsg}</p>}

              <div className={styles.rawTextSection}>
                <details>
                  <summary className={styles.rawTextToggle}>View raw extracted text</summary>
                  <textarea value={rawText} readOnly rows={10} className={styles.rawTextArea} />
                </details>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function FieldRow({
  label,
  field,
  onChange,
}: {
  label: string;
  field: FieldValue;
  onChange: (value: string) => void;
}) {
  const flagged = field.confidence === "low";
  return (
    <div className={`${styles.fieldRow} ${flagged ? styles.flagged : ""}`}>
      <div className={styles.fieldMain}>
        <label className={styles.label}>{label}</label>
        <input
          type="text"
          value={field.value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="Not detected — type manually"
          className={styles.input}
        />
      </div>
      <span className={`${styles.stampMark} ${flagged ? styles.flag : ""}`}>
        {flagged ? "VERIFY" : "READ OK"}
      </span>
    </div>
  );
}