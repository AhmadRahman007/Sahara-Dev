"use client";

import { useId, useState } from "react";
import { Check } from "lucide-react";
import { amountSource, amountValue, formatRs, isEmpty, parseAmount } from "./draft";
import type { FieldSpec, Issue } from "./spec";
import styles from "./board.module.css";

interface Props {
  field: FieldSpec;
  value: unknown;
  onChange: (value: unknown) => void;
  issues?: Issue[];
  /** Mark empty required fields (after the user pressed Check). */
  showEmpty?: boolean;
}

function AmountInput({ id, value, onChange, invalid, signed = false }: { id: string; value: unknown; onChange: (v: unknown) => void; invalid: boolean; signed?: boolean }) {
  const n = amountValue(value);
  const [text, setText] = useState<string | null>(null); // what's typed while the field has focus
  const shown = text ?? (n === undefined ? "" : formatRs(n));
  const bad = text !== null && text.trim() !== "" && parseAmount(text, signed) === undefined;
  return (
    <div className={`${styles.amount} ${invalid || bad ? styles.inputInvalid : ""}`}>
      <span className={styles.amountPrefix} aria-hidden>
        Rs
      </span>
      <input
        id={id}
        inputMode="decimal"
        autoComplete="off"
        value={shown}
        placeholder="0"
        // Keep exactly what's shown when the field gets focus (changing it here would move the cursor
        // and mix old and new digits); commas are ignored when the amount is read.
        onFocus={() => setText(n === undefined ? "" : formatRs(n))}
        onChange={(e) => {
          setText(e.target.value);
          const parsed = parseAmount(e.target.value, signed);
          if (e.target.value.trim() === "") onChange(undefined);
          else if (parsed !== undefined) onChange(parsed); // typing replaces a document reading
        }}
        onBlur={() => setText(null)}
        aria-invalid={invalid || bad}
      />
    </div>
  );
}

export default function Field({ field, value, onChange, issues = [], showEmpty }: Props) {
  const id = useId();
  const empty = isEmpty(field, value);
  const flagged = issues.length > 0 || (showEmpty && !field.optional && empty);
  const source = field.kind === "amount" ? amountSource(value) : undefined;

  let control: React.ReactNode;
  switch (field.kind) {
    case "amount":
      control = <AmountInput id={id} value={value} onChange={onChange} invalid={!!flagged} signed={field.signed} />;
      break;
    case "int":
      control = (
        <input
          id={id}
          className={`${styles.input} ${styles.inputShort} ${flagged ? styles.inputInvalid : ""}`}
          inputMode="numeric"
          value={typeof value === "number" ? String(value) : ""}
          placeholder="0"
          onChange={(e) => {
            const d = e.target.value.replace(/\D/g, "");
            onChange(d === "" ? undefined : Math.min(Number(d), 30));
          }}
        />
      );
      break;
    case "text":
      control = (
        <input
          id={id}
          className={`${styles.input} ${flagged ? styles.inputInvalid : ""}`}
          value={typeof value === "string" ? value : ""}
          maxLength={80}
          onChange={(e) => onChange(e.target.value)}
        />
      );
      break;
    case "yesno":
    case "choice": {
      const options = field.kind === "yesno" ? [{ value: true, label: "Yes" }, { value: false, label: "No" }] : field.options ?? [];
      control =
        options.length > 4 ? (
          <select
            id={id}
            className={`${styles.input} ${styles.select} ${flagged ? styles.inputInvalid : ""}`}
            value={value === undefined || value === null ? "" : String(value)}
            onChange={(e) => {
              const opt = options.find((o) => String(o.value) === e.target.value);
              onChange(opt ? opt.value : undefined);
            }}
          >
            <option value="">Choose…</option>
            {options.map((o) => (
              <option key={String(o.value)} value={String(o.value)}>
                {o.label}
              </option>
            ))}
          </select>
        ) : (
          <div role="radiogroup" aria-labelledby={`${id}-label`} className={`${styles.segments} ${flagged ? styles.segmentsInvalid : ""}`}>
            {options.map((o) => (
              <button
                type="button"
                role="radio"
                aria-checked={value === o.value}
                key={String(o.value)}
                className={`${styles.segment} ${value === o.value ? styles.segmentOn : ""}`}
                onClick={() => onChange(value === o.value ? undefined : o.value)}
              >
                {o.label}
              </button>
            ))}
          </div>
        );
      break;
    }
  }

  return (
    <div className={`${styles.field} ${field.wide ? styles.fieldWide : ""}`} data-field>
      <label id={`${id}-label`} htmlFor={id} className={styles.fieldLabel}>
        {field.label}
        {field.optional && <span className={styles.optional}> (optional)</span>}
      </label>
      {control}
      {source ? (
        <span className={styles.fromDoc} title={source.quote}>
          <Check size={12} strokeWidth={2.6} aria-hidden />From your {source.document.split(" - ")[0].toLowerCase()}
        </span>
      ) : field.hint ? (
        <span className={styles.hint}>{field.hint}</span>
      ) : null}
      {issues.map((i, n) => (
        <span key={n} className={styles.issue} role="alert">
          {i.message}
        </span>
      ))}
    </div>
  );
}
