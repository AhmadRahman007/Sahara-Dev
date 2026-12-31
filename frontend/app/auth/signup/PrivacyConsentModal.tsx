'use client';

import { useEffect, useRef, useState } from 'react';
import { PRIVACY_SECTIONS, PRIVACY_LAST_UPDATED } from '@/lib/privacyPolicy';
import styles from './PrivacyConsentModal.module.css';

interface Props {
  onAgree: () => void;
  onClose: () => void;
}

const SCROLL_THRESHOLD_PX = 24;

export default function PrivacyConsentModal({ onAgree, onClose }: Props) {
  const [canAgree, setCanAgree] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const barRef = useRef<HTMLSpanElement>(null);

  function handleScroll() {
    const el = scrollRef.current;
    if (!el) return;
    // how far through the policy the reader is (drawn as a line at the top; no state, so no re-render per scroll)
    const max = el.scrollHeight - el.clientHeight;
    if (barRef.current) barRef.current.style.transform = `scaleX(${max > 0 ? Math.min(1, el.scrollTop / max) : 1})`;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < SCROLL_THRESHOLD_PX;
    if (atBottom) setCanAgree(true);
  }

  // A dialog: focus starts inside, Tab stays inside, Escape closes, focus goes back where it was.
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    scrollRef.current?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); return; }
      if (e.key !== 'Tab' || !panelRef.current) return;
      const f = [...panelRef.current.querySelectorAll<HTMLElement>('button:not(:disabled), [tabindex="0"]')];
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    };
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('keydown', key); before?.focus?.(); };
  }, [onClose]);

  return (
    <div className={styles.overlay} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={panelRef} className={styles.panel} role="dialog" aria-modal="true" aria-labelledby="privacy-title" aria-describedby="privacy-sub">
        <div className={styles.header}>
          <div>
            <h2 className={styles.title} id="privacy-title">Privacy Policy</h2>
            <p className={styles.subtitle} id="privacy-sub">
              LAST UPDATED: {PRIVACY_LAST_UPDATED} · READ TO THE END TO CONTINUE
            </p>
          </div>
          <button className={styles.closeBtn} onClick={onClose} type="button" aria-label="Close the privacy policy">
            ×
          </button>
        </div>

        <span className={styles.progress} aria-hidden><span ref={barRef} /></span>
        <div className={styles.scrollArea} ref={scrollRef} onScroll={handleScroll} tabIndex={0} aria-label="Privacy policy text">
          {PRIVACY_SECTIONS.map((section) => (
            <div className={styles.section} key={section.label}>
              <p className={styles.sectionLabel}>{section.label}</p>
              <p className={styles.body}>{section.body}</p>
            </div>
          ))}
          <p className={styles.endMarker}>— End of Policy —</p>
        </div>

        <div className={styles.footer}>
          {!canAgree && (
            <p className={styles.scrollHint}>Scroll to the end to enable Agree and Continue</p>
          )}
          <div className={styles.footerButtons}>
            <button className={styles.declineBtn} onClick={onClose} type="button">
              Cancel
            </button>
            <button
              className={styles.agreeBtn}
              onClick={onAgree}
              disabled={!canAgree}
              type="button"
            >
              Agree and Continue
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}