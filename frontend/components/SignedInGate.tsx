// FILE: frontend/components/SignedInGate.tsx | "YOU ARE ALREADY SIGNED IN" panel for the login and signup pages
// Without this, a browser that still holds a session jumped straight into the dashboard
// with no explanation, which looked like logging in without a password.
'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { supabase } from '@/lib/supabaseClient';
import styles from '@/app/auth/auth.module.css';

type State = { status: 'checking' } | { status: 'signedOut' } | { status: 'signedIn'; email: string };

/** Renders children only when nobody is signed in in this browser. */
export default function SignedInGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [state, setState] = useState<State>({ status: 'checking' });
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      setState(data.user ? { status: 'signedIn', email: data.user.email ?? '' } : { status: 'signedOut' });
    });
  }, []);

  async function signOut() {
    setSigningOut(true);
    await supabase.auth.signOut();
    setSigningOut(false);
    setState({ status: 'signedOut' });
  }

  if (state.status === 'checking') return null;
  if (state.status === 'signedOut') return <>{children}</>;

  return (
    <div className={styles.sentPanel}>
      <span className={styles.sentMark} aria-hidden>✓</span>
      <h1 className={styles.heading}>You are already signed in</h1>
      <p className={styles.sentText}>
        This browser is signed in as <strong>{state.email}</strong>. Continue to your dashboard, or sign out to
        use a different account.
      </p>
      <button type="button" className={styles.submitBtn}
        onClick={() => {
          localStorage.setItem('sahara_session_started_at', Date.now().toString());
          router.replace('/dashboard');
        }}>
        Continue to dashboard
      </button>
      <p className={styles.footer}>
        Not you?{' '}
        <button type="button" className={styles.linkBtn} onClick={signOut} disabled={signingOut}>
          {signingOut ? 'Signing out…' : 'Sign out and use another account'}
        </button>
      </p>
    </div>
  );
}
