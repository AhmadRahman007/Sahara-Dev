// FILE: frontend/app/dashboard/layout.tsx | SHARED DASHBOARD SHELL: sidebar (desktop), top bar + bottom bar + More sheet (phone)
'use client';

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { House, LogOut, MoreHorizontal } from 'lucide-react';
import { supabase } from '@/lib/supabaseClient';
import { Monogram } from '@/components/ui';
import styles from './shell.module.css';

interface Item { href: string; label: string; role?: string; letter?: string; exact?: boolean }
const OVERVIEW: Item[] = [{ href: '/dashboard', label: 'Home', exact: true }];
const ASSISTANTS: Item[] = [
  { href: '/dashboard/chat', label: 'Sahara', role: 'Files your return', letter: 'S' },
  { href: '/dashboard/wealth', label: 'Nisaab', role: 'Balances your wealth', letter: 'N' },
  { href: '/dashboard/vakil', label: 'Vakil', role: 'Explains the law', letter: 'V' },
  { href: '/dashboard/amanat', label: 'Amanat', role: 'Grows your savings', letter: 'A' },
];
const RECORDS: Item[] = [
  { href: '/dashboard/assets', label: 'My assets', exact: true },
  { href: '/dashboard/assets#bills', label: 'My bills' },
  { href: '/dashboard/history', label: 'Filing history' },
];

const isOn = (pathname: string, it: Item) => (it.exact ? pathname === it.href : pathname.startsWith(it.href.split('#')[0]) && !it.href.includes('#'));

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [name, setName] = useState('');
  // Nothing under /dashboard renders until we know who is signed in.
  const [userId, setUserId] = useState<string | null>(null);
  const [sheet, setSheet] = useState(false);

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

  // The sheet closes on navigation and on Escape
  useEffect(() => { setSheet(false); }, [pathname]); // eslint-disable-line react-hooks/set-state-in-effect

  if (!userId) return null;

  // The older intake pages keep their own header.
  if (pathname.startsWith('/dashboard/intake')) return <>{children}</>;

  async function signOut() {
    await supabase.auth.signOut();
    router.push('/');
  }
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('') || 'You';

  return (
    <div className={styles.shell}>
      <aside className={styles.side}>
        <Link href="/dashboard" className={styles.brand} aria-label="SAHARA home"><span className={styles.mark} aria-hidden>S</span>SAHARA</Link>
        <SideNav pathname={pathname} />
        <div className={styles.group}>
          <span className={styles.groupLabel}>Account</span>
          <Link href="/dashboard/profile" className={styles.item} aria-current={pathname === '/dashboard/profile' ? 'page' : undefined}>
            <span className={styles.avatar} aria-hidden>{initials}</span><span className={styles.two}>{name || 'Your profile'}<small>Profile</small></span>
          </Link>
          <button type="button" className={styles.item} onClick={signOut}><span className={styles.icon} aria-hidden><LogOut size={15} /></span>Sign out</button>
        </div>
      </aside>

      <div className={styles.body}>
        <header className={styles.mtop}>
          <Link href="/dashboard" className={styles.brand} aria-label="SAHARA home"><span className={styles.mark} aria-hidden>S</span>SAHARA</Link>
          <Link href="/dashboard/profile" className={styles.avatar} aria-label="Your profile">{initials}</Link>
        </header>
        {/* keyed by account, so nothing from a previous account survives a switch; keyed by path for the page entrance */}
        <main id="main" key={userId} className={styles.main}>
          <div key={pathname} className="page-enter">{children}</div>
        </main>
      </div>

      <BottomBar pathname={pathname} sheetOpen={sheet} onMore={() => setSheet(true)} />
      <MoreSheet open={sheet} onClose={() => setSheet(false)} pathname={pathname} name={name} initials={initials} onSignOut={signOut} />
    </div>
  );
}

/** Desktop navigation. One highlight slides to the current item. */
function SideNav({ pathname }: { pathname: string }) {
  const nav = useRef<HTMLElement>(null);
  const glider = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const place = () => {
      const on = nav.current?.querySelector<HTMLElement>('[aria-current="page"]');
      const g = glider.current;
      if (!g) return;
      if (!on) { g.style.opacity = '0'; return; }
      const top = on.getBoundingClientRect().top - nav.current!.getBoundingClientRect().top;
      g.style.opacity = '1';
      g.style.transform = `translateY(${top}px)`;
      g.style.height = `${on.offsetHeight}px`;
    };
    place();
    const ro = new ResizeObserver(place);
    if (nav.current) ro.observe(nav.current);
    return () => ro.disconnect();
  }, [pathname]);
  const link = (it: Item) => {
    const on = isOn(pathname, it);
    return (
      <Link key={it.href} href={it.href} className={styles.item} aria-current={on ? 'page' : undefined}>
        {it.letter ? <Monogram letter={it.letter} on={on} /> : it.href === '/dashboard' ? <span className={`${styles.icon} ${on ? styles.iconOn : ''}`} aria-hidden><House size={15} /></span> : null}
        {it.role ? <span className={styles.two}>{it.label}<small>{it.role}</small></span> : it.label}
      </Link>
    );
  };
  return (
    <nav ref={nav} className={styles.nav} aria-label="Main">
      <span ref={glider} className={styles.glider} aria-hidden />
      <div className={styles.group}><span className={styles.groupLabel}>Overview</span>{OVERVIEW.map(link)}</div>
      <div className={styles.group}><span className={styles.groupLabel}>Assistants</span>{ASSISTANTS.map(link)}</div>
      <div className={styles.group}><span className={styles.groupLabel}>Your records</span>{RECORDS.map(link)}</div>
    </nav>
  );
}

/** Phone navigation: the four assistants and More. The indicator slides to the current one. */
function BottomBar({ pathname, sheetOpen, onMore }: { pathname: string; sheetOpen: boolean; onMore: () => void }) {
  const bar = useRef<HTMLElement>(null);
  const ind = useRef<HTMLSpanElement>(null);
  const inMore = !ASSISTANTS.some((a) => isOn(pathname, a));
  useLayoutEffect(() => {
    const place = () => {
      const on = bar.current?.querySelector<HTMLElement>('[data-on="true"]');
      if (!on || !ind.current || !bar.current) return;
      const r = on.getBoundingClientRect(), b = bar.current.getBoundingClientRect();
      ind.current.style.transform = `translateX(${r.left - b.left + r.width / 2 - 14}px)`;
    };
    place();
    const ro = new ResizeObserver(place);
    if (bar.current) ro.observe(bar.current);
    return () => ro.disconnect();
  }, [pathname, sheetOpen]);
  return (
    <nav ref={bar} className={styles.mbar} aria-label="Main">
      <span ref={ind} className={styles.mind} aria-hidden />
      {ASSISTANTS.map((a) => {
        const on = isOn(pathname, a);
        return (
          <Link key={a.href} href={a.href} data-on={on} aria-current={on ? 'page' : undefined} className={styles.mitem}>
            <Monogram letter={a.letter!} on={on} />{a.label}
          </Link>
        );
      })}
      <button type="button" data-on={inMore} className={styles.mitem} onClick={onMore} aria-haspopup="dialog" aria-expanded={sheetOpen}>
        <span className={`${styles.icon} ${inMore ? styles.iconOn : ''}`} aria-hidden><MoreHorizontal size={16} /></span>More
      </button>
    </nav>
  );
}

/** The rest of the navigation on a phone. Drag it down (or tap outside, or Escape) to close; it springs back if let go early. */
function MoreSheet({ open, onClose, pathname, name, initials, onSignOut }: { open: boolean; onClose: () => void; pathname: string; name: string; initials: string; onSignOut: () => void }) {
  const panel = useRef<HTMLDivElement>(null);
  const drag = useRef<{ y: number; id: number } | null>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    panel.current?.querySelector<HTMLElement>('a,button')?.focus();
    const key = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('keydown', key); prev?.focus?.(); };
  }, [open, onClose]);
  const move = (y: number) => { if (!panel.current || !drag.current) return; const dy = y - drag.current.y; panel.current.style.transform = `translateY(${dy > 0 ? dy : -Math.sqrt(-dy) * 3}px)`; };
  const end = (y: number) => {
    const p = panel.current, d = drag.current;
    drag.current = null;
    if (!p || !d) return;
    p.style.transition = '';
    p.style.transform = '';
    if (y - d.y > 90) onClose();
  };
  const items: Item[] = [...OVERVIEW, ...RECORDS];
  return (
    <div className={`${styles.sheetWrap} ${open ? styles.sheetOpen : ''}`} aria-hidden={!open} inert={!open}>
      <div className={styles.scrim} onClick={onClose} />
      <div ref={panel} className={styles.sheet} role="dialog" aria-modal="true" aria-label="More"
        onPointerDown={(e) => { if ((e.target as HTMLElement).closest('a,button')) return; drag.current = { y: e.clientY, id: e.pointerId }; e.currentTarget.setPointerCapture(e.pointerId); e.currentTarget.style.transition = 'none'; }}
        onPointerMove={(e) => move(e.clientY)} onPointerUp={(e) => end(e.clientY)} onPointerCancel={(e) => end(e.clientY)}>
        <span className={styles.grab} aria-hidden />
        {items.map((it) => <Link key={it.href} href={it.href} className={styles.sheetItem} aria-current={isOn(pathname, it) ? 'page' : undefined} onClick={onClose}>{it.label}</Link>)}
        <Link href="/dashboard/profile" className={styles.sheetItem} onClick={onClose}><span className={styles.avatar} aria-hidden>{initials}</span>{name || 'Your profile'} · Profile</Link>
        <button type="button" className={`${styles.sheetItem} ${styles.sheetQuiet}`} onClick={onSignOut}>Sign out</button>
      </div>
    </div>
  );
}
