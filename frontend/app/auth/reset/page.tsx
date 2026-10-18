// FILE: frontend/app/auth/reset/page.tsx | RESET PASSWORD: the email link lands here; user picks a new password
'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import Notice, { NoticeData } from '@/components/Notice';
import { PASSWORD_RULES, passwordProblems, friendlyAuthError } from '@/lib/authRules';
import { sessionFromEmailLink, clearAuthParamsFromUrl } from '@/lib/authFromUrl';
import styles from '../auth.module.css';

type Stage = 'checking' | 'ready' | 'invalid';

export default function ResetPasswordPage() {
  const router = useRouter();
  const [stage, setStage] = useState<Stage>('checking');
  const [linkError, setLinkError] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<NoticeData | null>(null);
  const closeNotice = useCallback(() => setNotice(null), []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const result = await sessionFromEmailLink();
      if (cancelled) return;
      clearAuthParamsFromUrl();
      if ('error' in result) {
        setLinkError(result.error);
        setStage('invalid');
      } else {
        setStage('ready');
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const problems = passwordProblems(password);
  const touched = password.length > 0;
  const confirmTouched = confirm.length > 0;
  const matches = password === confirm;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (problems.length) {
      setNotice({ kind: 'error', title: 'Password is too weak', body: `Your password needs ${problems.join(', ')}.` });
      return;
    }
    if (!matches) {
      setNotice({ kind: 'error', title: 'Passwords do not match', body: 'Both fields must be exactly the same.' });
      return;
    }
    setSaving(true);
    setNotice(null);
    const { error } = await supabase.auth.updateUser({ password });
    setSaving(false);
    if (error) {
      const { title, body } = friendlyAuthError(error);
      setNotice({ kind: 'error', title, body });
      return;
    }
    localStorage.setItem('sahara_session_started_at', Date.now().toString());
    setNotice({ kind: 'success', title: 'Password updated', body: 'Opening your dashboard…' });
    setTimeout(() => router.replace('/dashboard'), 1200);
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
          <h2>Choose a new password.</h2>
          <p>Once it is saved you go straight to your dashboard.</p>
        </div>
        <span className={styles.sideNote}>Use a password you do not use anywhere else.</span>
      </aside>

      <main className={styles.main}>
        <div className={styles.form}>
          {stage === 'checking' && (
            <div className={styles.sentPanel} role="status">
              <span className={styles.sentMark} aria-hidden>…</span>
              <h1 className={styles.heading}>Checking your link</h1>
              <p className={styles.sentText}>One moment.</p>
            </div>
          )}

          {stage === 'invalid' && (
            <div className={styles.sentPanel}>
              <span className={styles.sentMark} aria-hidden>!</span>
              <h1 className={styles.heading}>Link did not work</h1>
              <p className={styles.sentText}>{linkError} Request a new reset link and use the newest email.</p>
              <Link href="/auth/forgot" className={styles.submitBtn} style={{ display: 'block', textAlign: 'center', textDecoration: 'none' }}>
                Send a new link
              </Link>
            </div>
          )}

          {stage === 'ready' && (
            <>
              <h1 className={styles.heading}>New password</h1>
              <p className={styles.subheading}>Pick a strong one you have not used here before</p>
              <form onSubmit={handleSubmit} noValidate>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="password">New password</label>
                  <input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                    autoComplete="new-password" className={styles.input} autoFocus
                    aria-invalid={touched && problems.length > 0} aria-describedby="pwRules" />
                  <ul id="pwRules" className={styles.rules}>
                    {PASSWORD_RULES.map((r) => {
                      const ok = r.test(password);
                      return (
                        <li key={r.id} className={ok ? styles.ruleOk : touched ? styles.ruleBad : undefined}>
                          <span aria-hidden>{ok ? '✓' : '•'}</span> {r.label}
                        </li>
                      );
                    })}
                  </ul>
                </div>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="confirm">Confirm new password</label>
                  <input id="confirm" type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
                    autoComplete="new-password"
                    className={`${styles.input} ${confirmTouched && !matches ? styles.inputBad : ''}`}
                    aria-invalid={confirmTouched && !matches} />
                  {confirmTouched && (
                    <p className={matches ? styles.fieldOk : styles.fieldBad}>
                      {matches ? '✓ Passwords match' : 'Passwords do not match'}
                    </p>
                  )}
                </div>
                <button type="submit" disabled={saving} className={styles.submitBtn}>
                  {saving ? 'Saving…' : 'Save new password'}
                </button>
              </form>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
