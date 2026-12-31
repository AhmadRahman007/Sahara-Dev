'use client';

import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { PRIVACY_SECTIONS, PRIVACY_LAST_UPDATED } from '@/lib/privacyPolicy';
import { ArrowLeft } from 'lucide-react';
import styles from './privacy.module.css';

export default function PrivacyPolicyPage() {
  const router = useRouter();

  return (
    <div className={styles.page}>
      <div className={styles.topbar}>
        <Link href="/" className={styles.topbarBrand} aria-label="SAHARA home"><span className={styles.mark} aria-hidden>S</span>SAHARA</Link>
        <button className={styles.backBtn} onClick={() => router.back()}>
          <ArrowLeft size={16} aria-hidden /> Back
        </button>
      </div>

      <div className={styles.main}>
        <div className={styles.docPanel}>
          <div className={styles.masthead}>
            <h1 className={styles.title}>Privacy Policy</h1>
            <p className={styles.subtitle}>LAST UPDATED: {PRIVACY_LAST_UPDATED}</p>
          </div>

          <div className={styles.draftNotice} role="note">
            <strong>Draft. </strong>
            This is a working draft describing how SAHARA is actually built. It has not
            been reviewed by a lawyer. Given that this product handles CNIC numbers and
            financial data, have this reviewed against Pakistani data protection
            requirements before shipping it to real users.
          </div>

          <ol className={styles.sections}>
            {PRIVACY_SECTIONS.map((section) => (
              <li className={styles.section} key={section.label}>
                <p className={styles.sectionLabel}>{section.label}</p>
                <p className={styles.body}>{section.body}</p>
              </li>
            ))}
          </ol>

          <div className={styles.footNote}>
            <Link href="/auth/signup" className={styles.footLink}>
              <ArrowLeft size={16} aria-hidden /> Back to Sign Up
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}