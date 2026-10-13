"use client";

import { emptyRow, type FieldItem, type InputDef } from "@/lib/intake/config";
import type { Row } from "@/lib/intake/storage";
import type { ItemStatus } from "@/lib/intake/progress";
import StatusStamp from "./StatusStamp";
import styles from "./documents.module.css";

interface Props {
  item: FieldItem;
  rows: Row[];
  status: ItemStatus;
  onChange: (rows: Row[]) => void;
}

function rowNoun(item: FieldItem): string {
  if (item.id === "property-details") return "Property";
  if (item.id === "vehicle-details") return "Vehicle";
  if (item.id === "purchase-funding") return "Purchase";
  return "Entry";
}

export default function FieldCard({ item, rows, status, onChange }: Props) {
  const emptyRequired = rows.reduce(
    (n, row) => n + item.inputs.filter((i) => i.required && (row[i.key] ?? "").trim() === "").length,
    0
  );

  function setValue(rowIndex: number, key: string, value: string) {
    onChange(rows.map((row, i) => (i === rowIndex ? { ...row, [key]: value } : row)));
  }

  function renderInput(input: InputDef, row: Row, rowIndex: number) {
    const id = `${item.id}-${rowIndex}-${input.key}`;
    const value = row[input.key] ?? "";
    const common = {
      id,
      className: styles.fieldInput,
      value,
      required: input.required,
    };

    let control;
    if (input.type === "select") {
      control = (
        <select {...common} onChange={(e) => setValue(rowIndex, input.key, e.target.value)}>
          <option value="">Choose…</option>
          {input.options?.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      );
    } else {
      control = (
        <input
          {...common}
          type={input.type === "amount" || input.type === "number" ? "text" : input.type}
          inputMode={input.type === "amount" ? "decimal" : input.type === "number" ? "numeric" : undefined}
          placeholder={
            input.placeholder ??
            (input.type === "amount" ? (input.required ? "Enter 0 if none" : "Leave empty if none") : "")
          }
          onChange={(e) => setValue(rowIndex, input.key, e.target.value)}
          onBlur={(e) => {
            if (input.type === "amount" || input.type === "number") {
              const cleaned = e.target.value.replace(/[^\d.]/g, "");
              if (cleaned !== e.target.value) setValue(rowIndex, input.key, cleaned);
            }
          }}
        />
      );
    }

    return (
      <div key={input.key} className={styles.field}>
        <label htmlFor={id} className={styles.fieldLabel}>
          {input.label}
          {!input.required && <span className={styles.optional}> optional</span>}
        </label>
        {control}
        {input.hint && <p className={styles.fieldHint}>{input.hint}</p>}
      </div>
    );
  }

  return (
    <div className={styles.card}>
      <div className={styles.cardHead}>
        <div>
          <span className={`${styles.kindTag} ${styles.kindField}`}>FILL IN</span>
          <h3 className={styles.cardTitle}>{item.label}</h3>
          <p className={styles.cardDetail}>{item.detail}</p>
        </div>
        <StatusStamp status={status} />
      </div>

      {status === "in-progress" && emptyRequired > 0 && (
        <p className={styles.emptyNote}>
          {emptyRequired} required box{emptyRequired === 1 ? " is" : "es are"} still empty.
        </p>
      )}

      {rows.map((row, rowIndex) => (
        <div key={rowIndex} className={item.repeatable ? styles.rowBlock : undefined}>
          {item.repeatable && (
            <div className={styles.rowHead}>
              <span className={styles.rowTitle}>
                {rowNoun(item)} {rowIndex + 1}
              </span>
              {rows.length > 1 && (
                <button
                  className={styles.textBtn}
                  onClick={() => onChange(rows.filter((_, i) => i !== rowIndex))}
                >
                  Remove
                </button>
              )}
            </div>
          )}
          <div className={styles.fieldGrid}>{item.inputs.map((input) => renderInput(input, row, rowIndex))}</div>
        </div>
      ))}

      {item.repeatable && (
        <button className={styles.addRowBtn} onClick={() => onChange([...rows, emptyRow(item)])}>
          + {item.addLabel ?? "Add another"}
        </button>
      )}
    </div>
  );
}
