"use client";

import { useState, useRef } from "react";
import Tesseract from "tesseract.js";
import { useRouter } from "next/navigation";

type ExtractedFields = {
  employeeName: string;
  employeeId: string;
  salary: string;
  month: string;
};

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

  const fileInputRef = useRef<HTMLInputElement>(null);

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;

    setSelectedFile(file);
    setRawText("");
    setProgress(0);

    if (file.type.startsWith("image/")) {
      const url = URL.createObjectURL(file);
      setPreviewURL(url);
    } else {
      setPreviewURL(null);
    }
  }

  function extractField(text: string, keywords: string[]) {
    const lines = text.split("\n");

    for (const line of lines) {
      for (const keyword of keywords) {
        if (line.toLowerCase().includes(keyword.toLowerCase())) {
          const parts = line.split(":");
          if (parts.length > 1) {
            return parts.slice(1).join(":").trim();
          }
        }
      }
    }

    return "";
  }

  async function handleRunOCR() {
    if (!selectedFile) return;

    setIsProcessing(true);
    setRawText("");

    try {
      const result = await Tesseract.recognize(selectedFile, "eng", {
        logger: (m) => {
          if (m.status === "recognizing text") {
            setProgress(Math.round(m.progress * 100));
          }
        },
      });

      const text = result.data.text;

      setRawText(text);

      // 🔥 Extract structured fields
      setFields({
        employeeName: extractField(text, ["employee name", "name"]),
        employeeId: extractField(text, ["employee id", "emp id", "id"]),
        salary: extractField(text, ["net salary", "salary"]),
        month: extractField(text, ["month", "pay period"]),
      });

    } catch (err) {
      console.error("OCR failed:", err);
      setRawText("OCR failed. Please try a clearer image.");
    } finally {
      setIsProcessing(false);
    }
  }

  return (
    <div style={{ maxWidth: 700, margin: "40px auto", padding: "0 20px", fontFamily: "sans-serif" }}>

      {/* Back button */}
      <button
        onClick={() => router.push("/dashboard")}
        style={{ marginBottom: 20, background: "none", border: "none", color: "#0070f3", cursor: "pointer", fontSize: 15 }}
      >
        ← Back to Dashboard
      </button>

      <h1>📄 Upload Document</h1>
      <p style={{ color: "#555" }}>
        Upload a salary slip image. Text is extracted locally — nothing is sent to any server.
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
        <button onClick={() => fileInputRef.current?.click()} style={btnStyle}>
          📁 Choose Image File
        </button>

        {selectedFile && (
          <span style={{ marginLeft: 12, color: "#333" }}>
            {selectedFile.name}
          </span>
        )}
      </div>

      {/* Image preview */}
      {previewURL && (
        <div style={{ marginTop: 20 }}>
          <p style={{ fontWeight: "bold" }}>Preview:</p>
          <img
            src={previewURL}
            alt="Document preview"
            style={{ maxWidth: "100%", border: "1px solid #ddd", borderRadius: 8 }}
          />
        </div>
      )}

      {/* Run OCR */}
      {selectedFile && !isProcessing && (
        <div style={{ marginTop: 20 }}>
          <button
            onClick={handleRunOCR}
            style={{ ...btnStyle, backgroundColor: "#0070f3" }}
          >
            🔍 Extract Text (OCR)
          </button>
        </div>
      )}

      {/* Progress */}
      {isProcessing && (
        <div style={{ marginTop: 20 }}>
          <p>Processing... {progress}%</p>
          <div style={{ background: "#eee", borderRadius: 4, height: 10 }}>
            <div
              style={{
                width: `${progress}%`,
                background: "#0070f3",
                height: 10,
                borderRadius: 4,
              }}
            />
          </div>
        </div>
      )}

      {/* Raw text */}
      {rawText && (
        <div style={{ marginTop: 30 }}>
          <h2>📋 Extracted Raw Text</h2>
          <textarea
            value={rawText}
            readOnly
            rows={12}
            style={textareaStyle}
          />
        </div>
      )}

      {/* 🔥 Editable Fields */}
      {rawText && (
        <div style={{ marginTop: 30 }}>
          <h2>✏️ Editable Extracted Fields</h2>

          <input
            placeholder="Employee Name"
            value={fields.employeeName}
            onChange={(e) => setFields({ ...fields, employeeName: e.target.value })}
            style={inputStyle}
          />

          <input
            placeholder="Employee ID"
            value={fields.employeeId}
            onChange={(e) => setFields({ ...fields, employeeId: e.target.value })}
            style={inputStyle}
          />

          <input
            placeholder="Salary"
            value={fields.salary}
            onChange={(e) => setFields({ ...fields, salary: e.target.value })}
            style={inputStyle}
          />

          <input
            placeholder="Month"
            value={fields.month}
            onChange={(e) => setFields({ ...fields, month: e.target.value })}
            style={inputStyle}
          />
        </div>
      )}
    </div>
  );
}

const btnStyle: React.CSSProperties = {
  padding: "10px 20px",
  backgroundColor: "#333",
  color: "#fff",
  border: "none",
  borderRadius: 6,
  cursor: "pointer",
  fontSize: 15,
};

const textareaStyle: React.CSSProperties = {
  width: "100%",
  fontFamily: "monospace",
  padding: 12,
  borderRadius: 8,
  border: "1px solid #ccc",
};

const inputStyle: React.CSSProperties = {
  width: "100%",
  padding: "10px",
  marginTop: 10,
  borderRadius: 8,
  border: "1px solid #ccc",
};