"use client";

import { useState, useRef } from "react";
import Tesseract from "tesseract.js";
import { useRouter } from "next/navigation";

// Shape of the structured fields we want to extract
interface ExtractedFields {
  employeeName: string;
  employeeId: string;
  salary: string;
  month: string;
}

// -------------------------------------------
// PARSER: reads raw OCR text → structured fields
// -------------------------------------------
function parseOCRText(raw: string): ExtractedFields {
  const lines = raw.split("\n").map((l) => l.trim()).filter(Boolean);

  let employeeName = "";
  let employeeId = "";
  let salary = "";
  let month = "";

  for (const line of lines) {
    const lower = line.toLowerCase();

    // Employee Name
    if (!employeeName && (lower.includes("employee name") || lower.includes("emp name") || lower.includes("name"))) {
      const parts = line.split(/[:–\-]/);
      if (parts[1]) employeeName = parts[1].trim();
    }

    // Employee ID
    if (!employeeId && (lower.includes("employee id") || lower.includes("emp id") || lower.includes("staff id") || lower.includes("employee no"))) {
      const parts = line.split(/[:–\-]/);
      if (parts[1]) employeeId = parts[1].trim();
    }

    // Salary — looks for "basic salary", "net salary", "gross salary", "total salary"
    if (!salary && (lower.includes("net salary") || lower.includes("basic salary") || lower.includes("gross salary") || lower.includes("total salary") || lower.includes("net pay"))) {
      // Extract first number found in this line (handles PKR 85,000 or 85000 etc.)
      const match = line.match(/[\d,]+(\.\d{1,2})?/);
      if (match) salary = match[0].replace(/,/g, "");
    }

    // Month — looks for "month", "pay period", "salary for", "period"
    if (!month && (lower.includes("month") || lower.includes("pay period") || lower.includes("salary for") || lower.includes("period"))) {
      const parts = line.split(/[:–\-]/);
      if (parts[1]) month = parts[1].trim();
    }
  }

  // Fallback: if month still empty, try to find a month name anywhere in the text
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

// -------------------------------------------
// MAIN PAGE COMPONENT
// -------------------------------------------
export default function UploadPage() {
  const router = useRouter();

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewURL, setPreviewURL] = useState<string | null>(null);
  const [rawText, setRawText] = useState<string>("");
  const [isProcessing, setIsProcessing] = useState(false);
  const [progress, setProgress] = useState(0);

  // Structured fields (editable by user)
  const [fields, setFields] = useState<ExtractedFields>({
    employeeName: "",
    employeeId: "",
    salary: "",
    month: "",
  });

  // Whether we have parsed results to show
  const [showFields, setShowFields] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);

  // ── File selection ──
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

  // ── Run OCR then parse ──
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

      // Parse raw text into structured fields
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

  // ── Handle edits to any field ──
  function handleFieldChange(field: keyof ExtractedFields, value: string) {
    setFields((prev) => ({ ...prev, [field]: value }));
  }

  // ── Save (placeholder for IndexedDB in Step 3) ──
  function handleSave() {
    console.log("Saving fields:", fields);
    alert("Fields ready to save! (IndexedDB coming in next step)");
  }

  // ── UI ──
  return (
    <div style={{ maxWidth: 720, margin: "40px auto", padding: "0 20px", fontFamily: "sans-serif" }}>

      {/* Back */}
      <button
        onClick={() => router.push("/dashboard")}
        style={{ background: "none", border: "none", color: "#0070f3", cursor: "pointer", fontSize: 15, marginBottom: 20 }}
      >
        ← Back to Dashboard
      </button>

      <h1>📄 Upload Document</h1>
      <p style={{ color: "#555" }}>
        Upload a salary slip image. Everything is processed locally — nothing leaves your device.
      </p>

      {/* File picker */}
      <div style={{ marginTop: 24 }}>
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          onChange={handleFileChange}
          style={{ display: "none" }}
        />
        <button onClick={() => fileInputRef.current?.click()} style={btnDark}>
          📁 Choose Image
        </button>
        {selectedFile && (
          <span style={{ marginLeft: 12, color: "#333" }}>{selectedFile.name}</span>
        )}
      </div>

      {/* Preview */}
      {previewURL && (
        <div style={{ marginTop: 20 }}>
          <p style={{ fontWeight: "bold", marginBottom: 8 }}>Preview:</p>
          <img
            src={previewURL}
            alt="Document preview"
            style={{ maxWidth: "100%", border: "1px solid #ddd", borderRadius: 8 }}
          />
        </div>
      )}

      {/* Extract button */}
      {selectedFile && !isProcessing && (
        <div style={{ marginTop: 20 }}>
          <button onClick={handleRunOCR} style={btnBlue}>
            🔍 Extract Text
          </button>
        </div>
      )}

      {/* Progress bar */}
      {isProcessing && (
        <div style={{ marginTop: 20 }}>
          <p style={{ marginBottom: 6 }}>Processing... {progress}%</p>
          <div style={{ background: "#eee", borderRadius: 4, height: 10 }}>
            <div style={{ width: `${progress}%`, background: "#0070f3", height: 10, borderRadius: 4, transition: "width 0.3s" }} />
          </div>
        </div>
      )}

      {/* ── STRUCTURED EDITABLE FIELDS ── */}
      {showFields && (
        <div style={{ marginTop: 36 }}>
          <h2 style={{ borderBottom: "2px solid #0070f3", paddingBottom: 8 }}>
            ✏️ Extracted Fields — Review & Edit
          </h2>
          <p style={{ color: "#555", marginTop: 4 }}>
            OCR may make mistakes. Check each field and correct if needed before saving.
          </p>

          <div style={{ display: "grid", gap: 18, marginTop: 20 }}>

            <Field
              label="Employee Name"
              value={fields.employeeName}
              onChange={(v) => handleFieldChange("employeeName", v)}
              placeholder="Not detected — type manually"
            />

            <Field
              label="Employee ID"
              value={fields.employeeId}
              onChange={(v) => handleFieldChange("employeeId", v)}
              placeholder="Not detected — type manually"
            />

            <Field
              label="Salary (PKR)"
              value={fields.salary}
              onChange={(v) => handleFieldChange("salary", v)}
              placeholder="Not detected — type manually"
            />

            <Field
              label="Month / Pay Period"
              value={fields.month}
              onChange={(v) => handleFieldChange("month", v)}
              placeholder="Not detected — type manually"
            />

          </div>

          {/* Save button */}
          <button
            onClick={handleSave}
            style={{ ...btnBlue, marginTop: 28 }}
          >
            💾 Save Document Data
          </button>
        </div>
      )}

      {/* Raw text (collapsed at bottom for reference) */}
      {rawText && (
        <details style={{ marginTop: 40 }}>
          <summary style={{ cursor: "pointer", color: "#888", fontSize: 14 }}>
            🔎 View raw OCR text (for debugging)
          </summary>
          <textarea
            value={rawText}
            readOnly
            rows={12}
            style={{ width: "100%", fontFamily: "monospace", fontSize: 12, padding: 10, marginTop: 10, border: "1px solid #ddd", borderRadius: 6, resize: "vertical", boxSizing: "border-box" }}
          />
        </details>
      )}

    </div>
  );
}

// ── Reusable labelled input ──
function Field({
  label,
  value,
  onChange,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  return (
    <div>
      <label style={{ fontWeight: "bold", display: "block", marginBottom: 6 }}>
        {label}
      </label>
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        style={{
          width: "100%",
          padding: "10px 12px",
          fontSize: 15,
          border: "1px solid #ccc",
          borderRadius: 6,
          boxSizing: "border-box",
          outline: "none",
        }}
      />
    </div>
  );
}

// ── Styles ──
const btnDark: React.CSSProperties = {
  padding: "10px 20px",
  backgroundColor: "#333",
  color: "#fff",
  border: "none",
  borderRadius: 6,
  cursor: "pointer",
  fontSize: 15,
};

const btnBlue: React.CSSProperties = {
  padding: "10px 24px",
  backgroundColor: "#0070f3",
  color: "#fff",
  border: "none",
  borderRadius: 6,
  cursor: "pointer",
  fontSize: 15,
};
