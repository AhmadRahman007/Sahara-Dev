// FILE: frontend/app/auth/forgot/page.tsx | FORGOT PASSWORD: emails a reset link
'use client';

import { useCallback, useState } from 'react';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import Notice, { NoticeData } from '@/components/Notice';
import { friendlyAuthError } from '@/lib/authRules';
import styles from '../auth.module.css';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [notice, setNotice] = useState<NoticeData | null>(null);
  const closeNotice = useCallback(() => setNotice(null), []);

  async function sendLink(target: string) {
    setLoading(true);
    setNotice(null);
    const { error } = await supabase.auth.resetPasswordForEmail(target, {
      redirectTo: `${window.location.origin}/auth/reset`,
    });
    setLoading(false);
    if (error) {
      const { title, body } = friendlyAuthError(error);
      setNotice({ kind: 'error', title, body });
      return false;
    }
    return true;
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const target = email.trim();
    if (!EMAIL_RE.test(target)) {
      setNotice({ kind: 'error', title: 'Check your email address', body: 'Enter the email you signed up with.' });
      return;
    }
    if (await sendLink(target)) setSentTo(target);
  }

  async function handleResend() {
    if (sentTo && (await sendLink(sentTo))) {
      setNotice({ kind: 'success', title: 'Link sent again', body: `Check ${sentTo}, including the spam folder.`, autoCloseMs: 6000 });
    }
  }

  return (
    <div className={styles.page}>
      <Notice notice={notice} onClose={closeNotice} />

      <aside className={styles.side}>
        <Link href="/" className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={36} height={36} />
          SAHARA
        </Link>
        <div className={styles.sideText}>
          <h2>Locked out? It happens.</h2>
          <p>We will email you a link to choose a new password. Your return and documents stay exactly where you left them.</p>
        </div>
        <span className={styles.sideNote}>Reset links expire after one use.</span>
      </aside>

      <main className={styles.main}>
        <div className={styles.form}>
          {sentTo ? (
            <div className={styles.sentPanel}>
              <span className={styles.sentMark} aria-hidden>✉</span>
              <h1 className={styles.heading}>Check your inbox</h1>
              <p className={styles.sentText}>
                If an account exists for <strong>{sentTo}</strong>, we have sent it a link to reset your password.
                Open it on this device to choose a new one. It can take a minute, and sometimes it lands in spam.
              </p>
              <button type="button" className={styles.submitBtn} onClick={handleResend} disabled={loading}>
                {loading ? 'Sending…' : 'Resend the link'}
              </button>
              <p className={styles.footer}>
                Remembered it? <Link href="/auth/login">Back to log in</Link>
              </p>
            </div>
          ) : (
            <>
              <h1 className={styles.heading}>Forgot password</h1>
              <p className={styles.subheading}>Enter your email and we will send you a reset link</p>
              <form onSubmit={handleSubmit} noValidate>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="email">Email address</label>
                  <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                    autoComplete="email" placeholder="you@example.com" className={styles.input} autoFocus />
                </div>
                <button type="submit" disabled={loading} className={styles.submitBtn}>
                  {loading ? 'Sending…' : 'Send reset link'}
                </button>
              </form>
              <p className={styles.footer}>
                Remembered it? <Link href="/auth/login">Back to log in</Link>
              </p>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
