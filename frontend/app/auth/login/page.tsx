// FILE: frontend/app/auth/login/page.tsx | LOGIN PAGE
'use client';

import { useState, useEffect } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import styles from '../auth.module.css';

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // Check for an existing session when the component mounts
  useEffect(() => {
    const checkSession = async () => {
      const { data } = await supabase.auth.getUser();
      if (data.user) {
        localStorage.setItem('sahara_session_started_at', Date.now().toString());
        router.replace('/dashboard');
      }
    };
    checkSession();
  }, [router]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');

    try {
      const { data, error } = await supabase.auth.signInWithPassword({ email, password });
      if (error) throw error;

      if (data.user) {
        localStorage.setItem('sahara_session_started_at', Date.now().toString());
        router.replace('/dashboard');
      }
    } catch (error: unknown) {
      setError(error instanceof Error ? error.message : 'Something went wrong. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.page}>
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

          {error && <div className={styles.error} role="alert">{error}</div>}

          <form onSubmit={handleLogin}>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="email">Email address</label>
              <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                required autoComplete="email" placeholder="you@example.com" className={styles.input} />
            </div>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="password">Password</label>
              <input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                required autoComplete="current-password" className={styles.input} />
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