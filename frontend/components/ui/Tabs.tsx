// FILE: frontend/components/ui/Tabs.tsx | TABS WITH A GLIDING INDICATOR (underline or segmented); arrow keys move between tabs
'use client';

import { useLayoutEffect, useRef, type KeyboardEvent } from 'react';
import s from './ui.module.css';

export interface TabItem<K extends string> { key: K; label: string }

export default function Tabs<K extends string>({ items, value, onChange, variant = 'underline', label }: { items: TabItem<K>[]; value: K; onChange: (k: K) => void; variant?: 'underline' | 'segmented'; label: string }) {
  const host = useRef<HTMLDivElement>(null);
  const ind = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const place = () => {
      const on = host.current?.querySelector<HTMLElement>('[aria-selected="true"]');
      if (!on || !ind.current) return;
      ind.current.style.width = `${on.offsetWidth}px`;
      ind.current.style.transform = `translateX(${on.offsetLeft - (variant === 'segmented' ? 0 : 0)}px)`;
    };
    place();
    const ro = new ResizeObserver(place);
    if (host.current) ro.observe(host.current);
    return () => ro.disconnect();
  }, [value, variant, items.length]);

  function onKey(e: KeyboardEvent) {
    const i = items.findIndex((t) => t.key === value);
    const n = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1 : -2;
    if (n === -2) return;
    e.preventDefault();
    const next = items[(n + items.length) % items.length];
    onChange(next.key);
    requestAnimationFrame(() => host.current?.querySelector<HTMLElement>(`[data-k="${next.key}"]`)?.focus());
  }

  const seg = variant === 'segmented';
  return (
    <div ref={host} className={seg ? s.seg : s.tabs} role="tablist" aria-label={label} onKeyDown={onKey}>
      <span ref={ind} className={seg ? s.glide : s.ink} aria-hidden />
      {items.map((t) => (
        <button key={t.key} data-k={t.key} type="button" role="tab" aria-selected={t.key === value} tabIndex={t.key === value ? 0 : -1}
          className={seg ? s.segTab : s.tab} onClick={() => onChange(t.key)}>{t.label}</button>
      ))}
    </div>
  );
}
