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
];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [name, setName] = useState('');

  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      const u = data.user;
      if (!u) return;
      const m = u.user_metadata ?? {};
      setName([m.first_name, m.last_name].filter(Boolean).join(' ') || u.email || '');
    });
  }, []);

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
      <div>{children}</div>
    </div>
  );
}