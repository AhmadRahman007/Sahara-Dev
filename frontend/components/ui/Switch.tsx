// FILE: frontend/components/ui/Switch.tsx | ON/OFF SWITCH (role=switch; squashes a little while pressed)
import s from './ui.module.css';

export default function Switch({ checked, onChange, label, id }: { checked: boolean; onChange: (v: boolean) => void; label?: string; id?: string }) {
  return (
    <button type="button" id={id} role="switch" aria-checked={checked} aria-label={label} className={s.switch} onClick={() => onChange(!checked)}>
      <i aria-hidden />
    </button>
  );
}
