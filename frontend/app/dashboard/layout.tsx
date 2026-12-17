// FILE: frontend/app/dashboard/layout.tsx | SHARED DASHBOARD SHELL (header and navigation on every dashboard page)
'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { supabase } from '@/lib/supabaseClient';
import styles from './shell.module.css';

const TABS = [
  { href: '/dashboard', label: 'Home', exact: true },
  { href: '/dashboard/chat', label: 'Sahara' },
  { href: '/dashboard/wealth', label: 'Nisaab' },
  { href: '/dashboard/vakil', label: 'Vakil' },
  { href: '/dashboard/amanat', label: 'Amanat' },
  { href: '/dashboard/assets', label: 'My assets' },
  { href: '/dashboard/history', label: 'History' },
];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [name, setName] = useState('');
  // Nothing under /dashboard renders until we know who is signed in.
  const [userId, setUserId] = useState<string | null>(null);

  useEffect(() => {
    let current: string | null = null;
    supabase.auth.getUser().then(({ data }) => {
      const u = data.user;
      if (!u) {
        router.replace(`/auth/login?next=${encodeURIComponent(window.location.pathname)}`);
        return;
      }
      current = u.id;
      setUserId(u.id);
      const m = u.user_metadata ?? {};
      setName([m.first_name, m.last_name].filter(Boolean).join(' ') || u.email || '');
    });
    // Signed out (here or in another tab), or a different account signed in in another tab: never keep showing
    // the previous account's filings.
    const { data: sub } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === 'SIGNED_OUT' || !session) {
        router.replace('/auth/login');
      } else if (current && session.user.id !== current) {
        window.location.assign('/dashboard');
      }
    });
    return () => sub.subscription.unsubscribe();
  }, [router]);

  if (!userId) return null;

  // The older intake pages keep their own header.
  if (pathname.startsWith('/dashboard/intake')) return <>{children}</>;

  async function signOut() {
    await supabase.auth.signOut();
    router.push('/');
  }

  return (
    <div className={styles.shell}>
      <header className={styles.bar}>
        <Link href="/dashboard" className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={30} height={30} />
          SAHARA
        </Link>
        <nav className={styles.nav} aria-label="Dashboard">
          {TABS.map((t) => {
            const on = t.exact ? pathname === t.href : pathname.startsWith(t.href);
            return (
              <Link key={t.href} href={t.href} className={`${styles.tab} ${on ? styles.tabOn : ''}`} aria-current={on ? 'page' : undefined}>
                {t.label}
              </Link>
            );
          })}
        </nav>
        <div className={styles.right}>
          {name && <Link href="/dashboard/profile" className={styles.user}>{name}</Link>}
          <button className={styles.out} onClick={signOut}>Sign out</button>
        </div>
      </header>
      {/* keyed by account, so nothing from a previous account survives a switch */}
      <div key={userId}>{children}</div>
    </div>
  );
}