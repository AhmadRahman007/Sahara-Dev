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
  let employeeName = "";
  let employeeId = "";
  let salary = "";
  let month = "";

  // Clean and normalize the text
  const text = raw.replace(/\s+/g, ' ').trim();
  const lines = raw.split('\n').map(l => l.trim()).filter(l => l.length > 0);

  // Extract Employee Name
  // Pattern 1: "Employee Name : VALUE" or "Employee Name VALUE"
  let nameMatch = text.match(/Employee\s+Name\s*[:：-]?\s*([A-Za-z\s]+?)(?=\s+Employee|\s+Designation|\s+Date|$)/i);
  if (nameMatch) {
    employeeName = nameMatch[1].trim();
  } else {
    // Pattern 2: Look for line containing "Employee Name" then grab next meaningful line
    for (let i = 0; i < lines.length; i++) {
      if (/employee\s*name/i.test(lines[i])) {
        // Check if name is on same line after colon
        const sameLine = lines[i].match(/employee\s*name\s*[:：-]\s*(.+)/i);
        if (sameLine && sameLine[1].trim().length > 2) {
          employeeName = sameLine[1].trim().split(/\s{2,}|Designation|Employee/)[0].trim();
          break;
        }
        // Otherwise check next line
        if (i + 1 < lines.length && lines[i + 1].length > 2) {
          employeeName = lines[i + 1].split(/\s{2,}|Designation|Employee/)[0].trim();
          break;
        }
      }
    }
  }

  // Extract Employee ID
  // Look for patterns like "43521", "EMP123", etc. after "Employee" mentions
  const idMatch = text.match(/Employee.*?[:：-]?\s*([A-Z0-9]{4,})/i);
  if (idMatch) {
    employeeId = idMatch[1];
  } else {
    // Look for standalone employee/staff ID numbers
    for (const line of lines) {
      if (/employee|staff|emp/i.test(line)) {
        const numMatch = line.match(/([A-Z]*\d{4,})/);
        if (numMatch && !employeeId) {
          employeeId = numMatch[1];
          break;
        }
      }
    }
  }

  // Extract Salary - look for the final net pay amount
  // Priority: Total Net Payable > Net Pay > Employee Net Pay
  const salaryPatterns = [
    /Total\s+Net\s+Payable\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
    /Net\s+Pay\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
    /Employee\s+Net\s+Pay\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
    /Net\s+Salary\s*[:：-]?\s*[₹₨Rp.]*\s*([\d,]+)/i,
  ];

  for (const pattern of salaryPatterns) {
    const match = text.match(pattern);
    if (match) {
      salary = match[1].replace(/,/g, '');
      break;
    }
  }

  // If still no salary, look for large numbers (likely salary amounts)
  if (!salary) {
    const amounts = text.match(/[₹₨Rp.]*\s*([\d,]{5,})/g);
    if (amounts && amounts.length > 0) {
      // Take the last large amount (usually net pay)
      salary = amounts[amounts.length - 1].replace(/[₹₨Rp.,\s]/g, '');
    }
  }

  // Extract Month/Pay Period
  const monthPatterns = [
    /(?:Payslip|Pay\s*Period|Month|Salary)\s+(?:for\s+)?(?:the\s+)?(?:month\s+of\s+)?([A-Za-z]+\s+\d{4})/i,
    /(?:December|January|February|March|April|May|June|July|August|September|October|November)\s+\d{4}/i,
  ];

  for (const pattern of monthPatterns) {
    const match = text.match(pattern);
    if (match) {
      month = match[1] || match[0];
      break;
    }
  }

  return {
    employeeName: employeeName || "",
    employeeId: employeeId || "",
    salary: salary || "",
    month: month || ""
  };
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