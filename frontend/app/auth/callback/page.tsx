// FILE: frontend/app/auth/callback/page.tsx | EMAIL CONFIRMATION LANDING: signs the user in, then opens the dashboard
'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { sessionFromEmailLink, clearAuthParamsFromUrl } from '@/lib/authFromUrl';
import styles from '../auth.module.css';

export default function AuthCallbackPage() {
  const router = useRouter();
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const result = await sessionFromEmailLink();
      if (cancelled) return;
      clearAuthParamsFromUrl();
      if ('error' in result) {
        setError(result.error);
        return;
      }
      localStorage.setItem('sahara_session_started_at', Date.now().toString());
      router.replace('/dashboard');
    })();
    return () => { cancelled = true; };
  }, [router]);

  return (
    <div className={styles.main} style={{ minHeight: '100vh', alignItems: 'center' }}>
      <div className={styles.form}>
        {error ? (
          <div className={styles.sentPanel}>
            <span className={styles.sentMark} aria-hidden>!</span>
            <h1 className={styles.heading}>Link did not work</h1>
            <p className={styles.sentText}>{error}</p>
            <Link href="/auth/login" className={styles.submitBtn} style={{ display: 'block', textAlign: 'center', textDecoration: 'none' }}>
              Go to log in
            </Link>
          </div>
        ) : (
          <div className={styles.sentPanel} role="status">
            <span className={styles.sentMark} aria-hidden>✓</span>
            <h1 className={styles.heading}>Email confirmed</h1>
            <p className={styles.sentText}>Signing you in and opening your dashboard…</p>
          </div>
        )}
      </div>
    </div>
  );
}
