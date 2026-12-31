// FILE: frontend/components/ui/Dialog.tsx | CONFIRM DIALOG: grows from the button that opened it, traps focus, Esc closes, focus returns
'use client';

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import Button from './Button';
import s from './ui.module.css';

interface Ask { title: string; body?: ReactNode; confirm: string; cancel?: string; danger?: boolean; origin?: HTMLElement | null }

/** const [confirm, dialog] = useConfirm(); …; if (await confirm({ title, confirm: 'Delete', origin: e.currentTarget })) …; render {dialog}. */
export function useConfirm(): [(a: Ask) => Promise<boolean>, ReactNode] {
  const [ask, setAsk] = useState<(Ask & { done: (v: boolean) => void }) | null>(null);
  const confirm = useCallback((a: Ask) => new Promise<boolean>((done) => setAsk({ ...a, done })), []);
  const close = (v: boolean) => { const o = ask?.origin; ask?.done(v); setAsk(null); if (o) requestAnimationFrame(() => o.focus()); };
  return [confirm, ask ? <ConfirmDialog key="dlg" {...ask} onClose={close} /> : null];
}

function ConfirmDialog({ title, body, confirm, cancel = 'Keep it', danger = true, origin, onClose }: Ask & { onClose: (v: boolean) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const keep = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    const d = box.current;
    if (!d || !origin) return;
    const o = origin.getBoundingClientRect(), r = d.getBoundingClientRect();
    d.style.setProperty('--origin', `${o.left + o.width / 2 - r.left}px ${o.top + o.height / 2 - r.top}px`);
  }, [origin]);
  useEffect(() => { keep.current?.focus(); }, []);
  function onKey(e: React.KeyboardEvent) {
    if (e.key === 'Escape') { e.stopPropagation(); onClose(false); }
    if (e.key !== 'Tab' || !box.current) return;
    const f = [...box.current.querySelectorAll<HTMLElement>('button')];
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  }
  return createPortal(
    <div className={s.scrim} onMouseDown={(e) => e.target === e.currentTarget && onClose(false)} onKeyDown={onKey}>
      <div ref={box} className={s.dialog} role="alertdialog" aria-modal="true" aria-labelledby="sahara-dlg-t" aria-describedby="sahara-dlg-b">
        <h2 id="sahara-dlg-t" className={s.dialogTitle}>{title}</h2>
        <div id="sahara-dlg-b" className={s.dialogBody}>{body}</div>
        <div className={s.dialogActions}>
          <Button ref={keep} variant="secondary" onClick={() => onClose(false)}>{cancel}</Button>
          <Button variant={danger ? 'danger' : 'primary'} onClick={() => onClose(true)}>{confirm}</Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
