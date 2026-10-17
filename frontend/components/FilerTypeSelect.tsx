// FILE: frontend/components/FilerTypeSelect.tsx | FILER TYPE MULTI-SELECT (used by the signup page)
"use client";

export type FilerType = "salaried" | "business_owner" | "freelancer";

const OPTIONS: { value: FilerType; label: string; hint: string }[] = [
  { value: "salaried", label: "Salaried person", hint: "You earn a salary from an employer" },
  { value: "business_owner", label: "Business owner", hint: "You run a business or are in an AOP" },
  { value: "freelancer", label: "Freelancer", hint: "You earn from clients independently" },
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
    <fieldset style={{ border: "none", padding: 0, margin: 0 }}>
      <legend style={{ fontSize: 14, marginBottom: 8 }}>What kind of filer are you? Select all that apply.</legend>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {OPTIONS.map((o) => {
          const on = value.includes(o.value);
          return (
            <button
              key={o.value}
              type="button"
              aria-pressed={on}
              onClick={() => toggle(o.value)}
              style={{
                textAlign: "left", padding: "12px 14px", borderRadius: 0, cursor: "pointer",
                border: `1px solid ${on ? "#b8924a" : "#cfc6b4"}`,
                background: on ? "#1b2a41" : "#efeae0",
                color: on ? "#efeae0" : "#16202e",
              }}
            >
              <strong style={{ display: "block", fontSize: 15 }}>{o.label}</strong>
              <span style={{ fontSize: 13, opacity: 0.8 }}>{o.hint}</span>
            </button>
          );
        })}
      </div>
      {value.length === 0 && <p role="alert" style={{ fontSize: 13, color: "#8a3b2c" }}>Select at least one option.</p>}
    </fieldset>
  );
}