// FILE: frontend/components/ui/Button.tsx | BUTTON AND LINK BUTTON (the button turns into its own progress state)
'use client';

import Link from 'next/link';
import type { ButtonHTMLAttributes, ReactNode, Ref } from 'react';
import s from './ui.module.css';

type Variant = 'primary' | 'secondary' | 'quiet' | 'danger' | 'onDark';
interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: 'sm' | 'md' | 'lg';
  block?: boolean;
  /** While true the label is replaced in place by busyLabel and a progress line; the button keeps its size and can't be pressed again. */
  busy?: boolean;
  busyLabel?: ReactNode;
  ref?: Ref<HTMLButtonElement>;
}

export function cls(variant: Variant = 'primary', size: 'sm' | 'md' | 'lg' = 'md', block = false, busy = false, extra = '') {
  return [s.btn, s[variant], size !== 'md' && s[size], block && s.block, busy && s.busy, extra].filter(Boolean).join(' ');
}

export default function Button({ variant = 'primary', size = 'md', block, busy = false, busyLabel, className, children, disabled, type = 'button', ref, ...rest }: Props) {
  return (
    <button ref={ref} type={type} className={cls(variant, size, block, busy, className)} disabled={disabled} aria-busy={busy || undefined} {...rest}>
      <span className={s.label}>{children}</span>
      {busyLabel !== undefined && <span className={s.busyLabel} aria-hidden={!busy}><span className={s.spinner} />{busyLabel}</span>}
    </button>
  );
}

/** A link that looks like a button. */
export function ButtonLink({ href, variant = 'primary', size = 'md', block, className, children }: { href: string; variant?: Variant; size?: 'sm' | 'md' | 'lg'; block?: boolean; className?: string; children: ReactNode }) {
  return <Link href={href} className={cls(variant, size, block, false, className)}><span className={s.label}>{children}</span></Link>;
}

/** An inline text action: underline grows on hover. */
export function TextButton({ tone, className, type = 'button', ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'muted' | 'danger' }) {
  return <button type={type} className={[s.link, tone && s[tone], className].filter(Boolean).join(' ')} {...rest} />;
}
export function TextLink({ href, tone, className, children }: { href: string; tone?: 'muted' | 'danger'; className?: string; children: ReactNode }) {
  return <Link href={href} className={[s.link, tone && s[tone], className].filter(Boolean).join(' ')}>{children}</Link>;
}
