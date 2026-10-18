// FILE: frontend/app/auth/login/page.tsx | LOGIN PAGE
'use client';

import { useCallback, useState, useEffect } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import Notice, { NoticeData } from '@/components/Notice';
import { authCallbackUrl, friendlyAuthError } from '@/lib/authRules';
import styles from '../auth.module.css';

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<NoticeData | null>(null);
  const closeNotice = useCallback(() => setNotice(null), []);

  // Already signed in: skip the form.
  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      if (data.user) {
        localStorage.setItem('sahara_session_started_at', Date.now().toString());
        router.replace('/dashboard');
      }
    });
  }, [router]);

  async function resendConfirmation(target: string) {
    const { error } = await supabase.auth.resend({ type: 'signup', email: target, options: { emailRedirectTo: authCallbackUrl() } });
    if (error) {
      const { title, body } = friendlyAuthError(error);
      setNotice({ kind: 'error', title, body });
    } else {
      setNotice({ kind: 'success', title: 'Confirmation link sent', body: `Check ${target}, including the spam folder.`, autoCloseMs: 6000 });
    }
  }

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    const target = email.trim();
    if (!target || !password) {
      setNotice({ kind: 'error', title: 'Enter your email and password' });
      return;
    }
    setLoading(true);
    setNotice(null);

    const { data, error } = await supabase.auth.signInWithPassword({ email: target, password });
    setLoading(false);

    if (error) {
      const f = friendlyAuthError(error);
      setNotice({
        kind: f.notConfirmed ? 'info' : 'error',
        title: f.title,
        body: f.body,
        action: f.notConfirmed ? { label: 'Resend confirmation link', onClick: () => resendConfirmation(target) } : undefined,
      });
      return;
    }
    if (data.user) {
      localStorage.setItem('sahara_session_started_at', Date.now().toString());
      router.replace('/dashboard');
    }
  };

  return (
    <div className={styles.page}>
      <Notice notice={notice} onClose={closeNotice} />

      <aside className={styles.side}>
        <Link href="/" className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={36} height={36} />
          SAHARA
        </Link>
        <div className={styles.sideText}>
          <h2>Pick up where your return left off.</h2>
          <p>Your verified documents and wealth statement are waiting in your dashboard.</p>
        </div>
        <span className={styles.sideNote}>Documents are read on your device.</span>
      </aside>

      <main className={styles.main}>
        <div className={styles.form}>
          <h1 className={styles.heading}>Log in</h1>
          <p className={styles.subheading}>Sign in to continue your filing</p>

          <form onSubmit={handleLogin} noValidate>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="email">Email address</label>
              <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                autoComplete="email" placeholder="you@example.com" className={styles.input} />
            </div>
            <div className={styles.fieldGroup}>
              <div className={styles.labelRow}>
                <label className={styles.label} htmlFor="password">Password</label>
                <Link href="/auth/forgot">Forgot password?</Link>
              </div>
              <input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password" className={styles.input} />
            </div>
            <button type="submit" disabled={loading} className={styles.submitBtn}>
              {loading ? 'Logging in…' : 'Log in'}
            </button>
          </form>

          <p className={styles.footer}>
            Don&apos;t have an account? <Link href="/auth/signup">Create one</Link>
          </p>
        </div>
      </main>
    </div>
  );
}
