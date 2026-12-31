// FILE: frontend/components/ui/Field.tsx | LABELLED FIELD WITH HINT AND ERROR, PLUS THE SHARED INPUT CLASSES
import { CircleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import s from './ui.module.css';

export const inputClass = s.input;
export const selectClass = s.select;
export const textareaClass = s.textarea;
export const choiceClass = s.choice;

/** label + control + hint + error. Give the control the same id as htmlFor; errors are announced. */
export default function Field({ label, htmlFor, hint, error, children, className }: { label?: ReactNode; htmlFor?: string; hint?: ReactNode; error?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={[s.field, className].filter(Boolean).join(' ')}>
      {label && <label className={s.fieldLabel} htmlFor={htmlFor}>{label}</label>}
      {children}
      {error ? <span className={s.error} role="alert"><CircleAlert size={14} aria-hidden />{error}</span> : hint ? <span className={s.hint}>{hint}</span> : null}
    </div>
  );
}
