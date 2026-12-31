// FILE: frontend/components/ui/Bits.tsx | SMALL PIECES: skeleton, monogram, progress steps, empty state, amount, count-up
'use client';

import { useEffect, useRef, type CSSProperties, type ReactNode } from 'react';
import s from './ui.module.css';

/** A grey block in the exact shape of what is loading. */
export function Skeleton({ w = '100%', h = 16, r, style }: { w?: number | string; h?: number | string; r?: number; style?: CSSProperties }) {
  return <span className={s.skeleton} aria-hidden style={{ display: 'block', width: w, height: h, borderRadius: r, ...style }} />;
}
/** Wrap loaded content so it fades in where the skeleton was, with no jump. */
export function Handoff({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={[s.handoff, className].filter(Boolean).join(' ')}>{children}</div>;
}

/** The assistants' serif initials (S, N, V, A). */
export function Monogram({ letter, on = false, large = false }: { letter: string; on?: boolean; large?: boolean }) {
  return <span className={[s.mono, on && s.monoOn, large && s.monoLg].filter(Boolean).join(' ')} aria-hidden>{letter}</span>;
}

export function ProgressSteps({ steps, current, label }: { steps: string[]; current: number; label: string }) {
  return (
    <ol className={s.steps} aria-label={label}>
      {steps.map((t, i) => (
        <li key={t} className={`${s.step} ${i < current ? s.done : i === current ? s.current : ''}`} aria-current={i === current ? 'step' : undefined}>{t}</li>
      ))}
    </ol>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className={s.empty}><span className={s.emptyTitle}>{title}</span>{children && <p style={{ color: 'var(--text-muted)' }}>{children}</p>}{action}</div>;
}

export const rupees = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');

/** Rs amount in tabular figures. */
export function Amount({ value, className, style }: { value: number; className?: string; style?: CSSProperties }) {
  return <span className={['num', className].filter(Boolean).join(' ')} style={style}>{rupees(value)}</span>;
}

/** A figure that counts up to its value once (when calculated figures arrive). Skips the count under reduced motion. */
export function CountUp({ value, prefix = 'Rs ', ms = 1100, className, style }: { value: number; prefix?: string; ms?: number; className?: string; style?: CSSProperties }) {
  const el = useRef<HTMLSpanElement>(null);
  const from = useRef(0);
  useEffect(() => {
    const node = el.current;
    if (!node) return;
    const to = Math.round(value), start = from.current;
    const done = () => { node.textContent = prefix + to.toLocaleString('en-PK'); from.current = to; };
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return done();
    let raf = 0; const t0 = performance.now();
    const tick = (t: number) => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 4);
      node.textContent = prefix + Math.round(start + (to - start) * e).toLocaleString('en-PK');
      if (k < 1) raf = requestAnimationFrame(tick); else from.current = to;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, prefix, ms]);
  return <span ref={el} className={className} style={style} aria-label={prefix + Math.round(value).toLocaleString('en-PK')}>{prefix}{Math.round(value).toLocaleString('en-PK')}</span>;
}
