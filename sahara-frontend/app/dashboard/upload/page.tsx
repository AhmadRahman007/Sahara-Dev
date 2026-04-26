"use client";

import { useState, useRef } from "react";
import Tesseract from "tesseract.js";
import { useRouter } from "next/navigation";
import { saveDocument } from "@/lib/localDB";
import styles from "./upload.module.css";

interface ExtractedFields {
  employeeName: string;
  employeeId: string;
  salary: string;
  month: string;
}

function parseOCRText(raw: string): ExtractedFields {
  const lines = raw.split("\n").map((l) => l.trim()).filter(Boolean);

  let employeeName = "";
  let employeeId = "";
  let salary = "";
  let month = "";

  for (const line of lines) {
    const lower = line.toLowerCase();

    if (!employeeName && (lower.includes("employee name") || lower.includes("emp name") || lower.includes("name"))) {
      const parts = line.split(/[:–\-]/);
      if (parts[1]) employeeName = parts[1].trim();
    }

    if (!employeeId && (lower.includes("employee id") || lower.includes("emp id") || lower.includes("staff id"))) {
      const parts = line.split(/[:–\-]/);
      if (parts[1]) employeeId = parts[1].trim();
    }

    if (!salary && (lower.includes("net salary") || lower.includes("basic salary") || lower.includes("gross salary") || lower.includes("total salary"))) {
      const match = line.match(/[\d,]+(\.\d{1,2})?/);
      if (match) salary = match[0].replace(/,/g, "");
    }

    if (!month && (lower.includes("month") || lower.includes("pay period") || lower.includes("salary for"))) {
      const parts = line.split(/[:–\-]/);
      if (parts[1]) month = parts[1].trim();
    }
  }

  if (!month) {
    const monthNames = ["january","february","march","april","may","june","july","august","september","october","november","december"];
    for (const line of lines) {
      const lower = line.toLowerCase();
      for (const m of monthNames) {
        if (lower.includes(m)) {
          month = line.trim();
          break;
        }
      }
      if (month) break;
    }
  }

  return { employeeName, employeeId, salary, month };
}

export default function UploadPage() {
  const router = useRouter();

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewURL, setPreviewURL] = useState<string | null>(null);
  const [rawText, setRawText] = useState<string>("");
  const [isProcessing, setIsProcessing] = useState(false);
  const [progress, setProgress] = useState(0);

  const [fields, setFields] = useState<ExtractedFields>({
    employeeName: "",
    employeeId: "",
    salary: "",
    month: "",
  });

  const [showFields, setShowFields] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;

    setSelectedFile(file);
    setRawText("");
    setFields({ employeeName: "", employeeId: "", salary: "", month: "" });
    setShowFields(false);
    setProgress(0);

    if (file.type.startsWith("image/")) {
      setPreviewURL(URL.createObjectURL(file));
    } else {
      setPreviewURL(null);
    }
  }

  async function handleRunOCR() {
    if (!selectedFile) return;

    setIsProcessing(true);
    setRawText("");
    setShowFields(false);

    try {
      const result = await Tesseract.recognize(selectedFile, "eng", {
        logger: (m) => {
          if (m.status === "recognizing text") {
            setProgress(Math.round(m.progress * 100));
          }
        },
      });

      const raw = result.data.text;
      setRawText(raw);

      const parsed = parseOCRText(raw);
      setFields(parsed);
      setShowFields(true);

    } catch (err) {
      console.error("OCR failed:", err);
      setRawText("OCR failed. Please try a clearer image.");
    } finally {
      setIsProcessing(false);
    }
  }

  function handleFieldChange(field: keyof ExtractedFields, value: string) {
    setFields((prev) => ({ ...prev, [field]: value }));
  }

  async function handleSave() {
    if (!fields.employeeName && !fields.salary && !fields.month) {
      alert("Nothing to save — please extract a document first.");
      return;
    }

    try {
      await saveDocument({
        fileName: selectedFile?.name || "Unknown file",
        savedAt: new Date().toISOString(),
        employeeName: fields.employeeName,
        employeeId: fields.employeeId,
        salary: fields.salary,
        month: fields.month,
      });

      alert("✅ Document saved locally to your device!");
      router.push("/dashboard");
    } catch (err) {
      console.error("Save failed:", err);
      alert("Save failed. Please try again.");
    }
  }

  return (
    <div className={styles.page}>

      {/* Top bar */}
      <div className={styles.topbar}>
        <span className={styles.topbarBrand}>SAHARA Tax AI</span>
        <button className={styles.backBtn} onClick={() => router.push("/dashboard")}>
          ← Back to Dashboard
        </button>
      </div>

      <div className={styles.main}>

        {/* Header */}
        <div className={styles.header}>
          <h1 className={styles.title}>Upload Document</h1>
          <p className={styles.subtitle}>
            Upload a salary slip or financial document. Everything is processed locally on your device.
          </p>
        </div>

        {/* Split layout */}
        <div className={styles.splitLayout}>

          {/* ── LEFT: Upload + Preview ── */}
          <div className={styles.uploadCard}>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              onChange={handleFileChange}
              style={{ display: "none" }}
            />

            <div className={styles.uploadArea} onClick={() => fileInputRef.current?.click()}>
              <div className={styles.uploadIcon}>📄</div>
              <p className={styles.uploadText}>
                {selectedFile ? "Change file" : "Click to upload"}
              </p>
              <p className={styles.uploadHint}>
                Supported: JPG, PNG (max 5MB)
              </p>
            </div>

            {selectedFile && (
              <div className={styles.fileInfo}>
                <span>📎</span>
                <span>{selectedFile.name}</span>
              </div>
            )}

            {previewURL && (
              <div className={styles.preview}>
                <img src={previewURL} alt="Document preview" className={styles.previewImg} />
              </div>
            )}

            {selectedFile && !isProcessing && !showFields && (
              <button onClick={handleRunOCR} className={styles.extractBtn}>
                🔍 Extract Text
              </button>
            )}

            {isProcessing && (
              <div className={styles.progressBox}>
                <p className={styles.progressText}>Processing... {progress}%</p>
                <div className={styles.progressTrack}>
                  <div className={styles.progressFill} style={{ width: `${progress}%` }} />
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
                  Review and correct any mistakes before saving
                </p>
              </div>

              <div className={styles.fieldGroup}>
                <label className={styles.label}>Employee Name</label>
                <input
                  type="text"
                  value={fields.employeeName}
                  onChange={(e) => handleFieldChange("employeeName", e.target.value)}
                  placeholder="Not detected — type manually"
                  className={styles.input}
                />
              </div>

              <div className={styles.fieldGroup}>
                <label className={styles.label}>Employee ID</label>
                <input
                  type="text"
                  value={fields.employeeId}
                  onChange={(e) => handleFieldChange("employeeId", e.target.value)}
                  placeholder="Not detected — type manually"
                  className={styles.input}
                />
              </div>

              <div className={styles.fieldGroup}>
                <label className={styles.label}>Salary (PKR)</label>
                <input
                  type="text"
                  value={fields.salary}
                  onChange={(e) => handleFieldChange("salary", e.target.value)}
                  placeholder="Not detected — type manually"
                  className={styles.input}
                />
              </div>

              <div className={styles.fieldGroup}>
                <label className={styles.label}>Month / Pay Period</label>
                <input
                  type="text"
                  value={fields.month}
                  onChange={(e) => handleFieldChange("month", e.target.value)}
                  placeholder="Not detected — type manually"
                  className={styles.input}
                />
              </div>

              <button onClick={handleSave} className={styles.saveBtn}>
                💾 Save Document
              </button>

              {/* Raw text collapsible */}
              <div className={styles.rawTextSection}>
                <details>
                  <summary className={styles.rawTextToggle}>
                    🔍 View raw OCR text (for debugging)
                  </summary>
                  <textarea
                    value={rawText}
                    readOnly
                    rows={10}
                    className={styles.rawTextArea}
                  />
                </details>
              </div>
            </div>
          )}

        </div>

      </div>
    </div>
  );
}