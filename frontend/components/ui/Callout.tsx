// FILE: frontend/components/ui/Callout.tsx | INLINE NOTICE: info, success, warning, danger (always with words, never colour alone)
import { CircleAlert, CircleCheck, Info, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import s from './ui.module.css';

type Kind = 'info' | 'success' | 'warning' | 'danger';
const ICON = { info: Info, success: CircleCheck, warning: TriangleAlert, danger: CircleAlert };

export default function Callout({ kind = 'info', title, children, role, className }: { kind?: Kind; title?: ReactNode; children?: ReactNode; role?: 'alert' | 'status'; className?: string }) {
  const Icon = ICON[kind];
  return (
    <div className={[s.callout, s[`c-${kind}`], className].filter(Boolean).join(' ')} role={role ?? (kind === 'danger' ? 'alert' : undefined)}>
      <Icon size={18} aria-hidden />
      <div>{title && <b className={s.calloutTitle}>{title}</b>}{children}</div>
    </div>
  );
}

export function Tag({ tone = 'neutral', children }: { tone?: 'success' | 'warning' | 'danger' | 'neutral'; children: ReactNode }) {
  return <span className={`${s.tag} ${s[`t-${tone}`]}`}>{children}</span>;
}
