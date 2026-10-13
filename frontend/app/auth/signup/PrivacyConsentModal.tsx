'use client';

import { useRef, useState } from 'react';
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

  function handleScroll() {
    const el = scrollRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < SCROLL_THRESHOLD_PX;
    if (atBottom) setCanAgree(true);
  }

  return (
    <div className={styles.overlay}>
      <div className={styles.panel}>
        <div className={styles.header}>
          <div>
            <h2 className={styles.title}>Privacy Policy</h2>
            <p className={styles.subtitle}>
              LAST UPDATED: {PRIVACY_LAST_UPDATED} · READ TO THE END TO CONTINUE
            </p>
          </div>
          <button className={styles.closeBtn} onClick={onClose} type="button">
            ×
          </button>
        </div>

        <div className={styles.scrollArea} ref={scrollRef} onScroll={handleScroll}>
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