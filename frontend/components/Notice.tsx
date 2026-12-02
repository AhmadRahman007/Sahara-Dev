// FILE: frontend/components/Notice.tsx | FLOATING NOTIFICATION (errors, warnings, success) for the auth pages
'use client';

import { useEffect } from 'react';
import styles from './Notice.module.css';

export type NoticeKind = 'error' | 'info' | 'success';

export type NoticeData = {
  kind: NoticeKind;
  title: string;
  body?: React.ReactNode;
  action?: { label: string; onClick: () => void };
  /** Auto-close after this many ms. Omit to keep it until the user closes it. */
  autoCloseMs?: number;
};

const ICON: Record<NoticeKind, string> = { error: '!', info: 'i', success: '✓' };

export default function Notice({ notice, onClose }: { notice: NoticeData | null; onClose: () => void }) {
  useEffect(() => {
    if (!notice?.autoCloseMs) return;
    const t = setTimeout(onClose, notice.autoCloseMs);
    return () => clearTimeout(t);
  }, [notice, onClose]);

  useEffect(() => {
    if (!notice) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [notice, onClose]);

  if (!notice) return null;

  return (
    <div className={styles.wrap} aria-live={notice.kind === 'error' ? 'assertive' : 'polite'}>
      <div className={`${styles.card} ${styles[notice.kind]}`} role={notice.kind === 'error' ? 'alert' : 'status'}>
        <span className={styles.icon} aria-hidden>{ICON[notice.kind]}</span>
        <div className={styles.text}>
          <p className={styles.title}>{notice.title}</p>
          {notice.body && <div className={styles.body}>{notice.body}</div>}
          {notice.action && (
            <button type="button" className={styles.action} onClick={notice.action.onClick}>
              {notice.action.label}
            </button>
          )}
        </div>
        <button type="button" className={styles.close} onClick={onClose} aria-label="Close notification">×</button>
      </div>
    </div>
  );
}
