// FILE: frontend/components/FilerTypeSelect.tsx | FILER TYPE MULTI-SELECT (used by the signup page)
"use client";

import styles from "./FilerTypeSelect.module.css";

export type FilerType = "salaried" | "business_owner";

const OPTIONS: { value: FilerType; label: string; hint: string }[] = [
  { value: "salaried", label: "Salaried person", hint: "You earn a salary from an employer" },
  { value: "business_owner", label: "Business owner", hint: "You run a business or are in an AOP" },
];

export default function FilerTypeSelect({
  value,
  onChange,
}: {
  value: FilerType[];
  onChange: (next: FilerType[]) => void;
}) {
  function toggle(v: FilerType) {
    onChange(value.includes(v) ? value.filter((x) => x !== v) : [...value, v]);
  }
  return (
    <fieldset className={styles.set}>
      <legend className={styles.legend}>What kind of filer are you? Select all that apply.</legend>
      <div className={styles.options}>
        {OPTIONS.map((o) => {
          const on = value.includes(o.value);
          return (
            <button key={o.value} type="button" aria-pressed={on} onClick={() => toggle(o.value)} className={styles.option}>
              <strong>{o.label}</strong>
              <span>{o.hint}</span>
            </button>
          );
        })}
      </div>
      {value.length === 0 && <p role="alert" className={styles.error}>Select at least one option.</p>}
    </fieldset>
  );
}
