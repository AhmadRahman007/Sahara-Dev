// FILE: frontend/components/ui/Menu.tsx | MENU THAT GROWS FROM ITS BUTTON (flips above when there is no room; arrows, Esc, focus returns)
'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import s from './ui.module.css';

export interface MenuItem { label: string; onSelect: (trigger: HTMLButtonElement) => void; danger?: boolean }

export default function Menu({ label, trigger, items, align = 'end', triggerClass }: { label: string; trigger: ReactNode; items: MenuItem[]; align?: 'start' | 'end'; triggerClass?: string }) {
  const [open, setOpen] = useState(false);
  const [side, setSide] = useState<'below' | 'above'>('below');
  const wrap = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const r = btn.current!.getBoundingClientRect();
    setSide(r.bottom + 48 * items.length + 24 > window.innerHeight ? 'above' : 'below');
    requestAnimationFrame(() => wrap.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus());
    const away = (e: PointerEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  }, [open, items.length]);
  function onKey(e: React.KeyboardEvent) {
    const f = [...(wrap.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
    const i = f.indexOf(document.activeElement as HTMLElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); f[(i + 1) % f.length]?.focus(); }
    if (e.key === 'ArrowUp') { e.preventDefault(); f[(i - 1 + f.length) % f.length]?.focus(); }
    if (e.key === 'Escape' || e.key === 'Tab') { setOpen(false); btn.current?.focus(); }
  }
  return (
    <div ref={wrap} className={s.menuWrap} onKeyDown={onKey}>
      <button ref={btn} type="button" className={triggerClass} aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{trigger}</button>
      {open && (
        <div className={s.menu} role="menu" data-side={side} data-align={align}>
          {items.map((it) => (
            <button key={it.label} type="button" role="menuitem" className={`${s.menuItem} ${it.danger ? s.danger : ''}`}
              onClick={() => { setOpen(false); it.onSelect(btn.current!); }}>{it.label}</button>
          ))}
        </div>
      )}
    </div>
  );
}
