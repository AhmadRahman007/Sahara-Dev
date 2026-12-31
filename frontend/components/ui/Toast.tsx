// FILE: frontend/components/ui/Toast.tsx | SHORT CONFIRMATION AT THE BOTTOM (announced politely; closes by itself)
'use client';

import { Check } from 'lucide-react';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import s from './ui.module.css';

/** const [toast, toastEl] = useToast(); toast('Saved.'); render {toastEl}. */
export function useToast(ms = 3600): [(text: string) => void, ReactNode] {
  const [msg, setMsg] = useState<{ text: string; n: number } | null>(null);
  const toast = useCallback((text: string) => setMsg((m) => ({ text, n: (m?.n ?? 0) + 1 })), []);
  useEffect(() => { if (!msg) return; const t = setTimeout(() => setMsg(null), ms); return () => clearTimeout(t); }, [msg, ms]);
  return [toast, (
    <div key="toasts" role="status" aria-live="polite" style={{ position: 'fixed', width: 1, height: 1, overflow: 'visible' }}>
      {msg && <div key={msg.n} className={s.toast}><Check size={16} strokeWidth={2.4} aria-hidden /><span>{msg.text}</span><button type="button" onClick={() => setMsg(null)}>Close</button></div>}
    </div>
  )];
}
