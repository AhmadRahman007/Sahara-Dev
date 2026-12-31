// FILE: frontend/app/dashboard/page.tsx | DASHBOARD HOME PAGE
'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import { listFilings, type FilingSummary } from '@/lib/sahara/filings';
import { Button, ButtonLink, CountUp, EmptyState, Guilloche, Handoff, Monogram, Skeleton, page as p } from '@/components/ui';
import styles from './home.module.css';

interface Profile {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  full_name_on_cnic: string;
  cnic_number: string;
  phone_number: string;
  created_at: string;
}

const FILER_LABELS: Record<string, string> = {
  salaried: 'Salaried person',
  business_owner: 'Business owner',
};

// The tax year Sahara files now
const SAHARA_YEAR = 2026;

// Greeting based on time of day
function getGreeting() {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

const ACTIONS = [
  {
    href: '/dashboard/chat',
    agent: 'Sahara',
    letter: 'S',
    role: 'Filing assistant, tax year 2026',
    title: 'File my tax return',
    text: 'A few yes or no questions, then your documents and figures on one board. Sahara works out your tax and gives you a draft to enter in IRIS.',
    go: 'Start filing',
  },
  {
    href: '/dashboard/wealth',
    agent: 'Nisaab',
    letter: 'N',
    role: 'Wealth statement advisor',
    title: 'Balance my wealth statement',
    text: "Upload all your bank statements. Nisaab reads every transaction, shows what doesn't add up and how to fix it within the law, and fills it into your return.",
    go: 'Open Nisaab',
  },
  {
    href: '/dashboard/vakil',
    agent: 'Vakil',
    letter: 'V',
    role: 'Tax law assistant',
    title: 'Ask about the tax law',
    text: 'Any question about Pakistani income tax, or your own situation, in English or Roman Urdu. Vakil answers from the Income Tax Ordinance and shows the sections.',
    go: 'Ask Vakil',
  },
  {
    href: '/dashboard/amanat',
    agent: 'Amanat',
    letter: 'A',
    role: 'Savings and investment guide',
    title: 'Where should I keep my money?',
    text: 'National Savings, bank deposits, mutual funds and pension funds compared from rates checked every morning, with the tax on each and a plan from what you can save.',
    go: 'Open Amanat',
  },
];

const yearLabel = (y: number) => `${y - 1}–${String(y).slice(2)}`;
const fmtDate = (s: string, month: 'short' | 'long' = 'short') =>
  new Date(s).toLocaleDateString('en-PK', { year: 'numeric', month, day: 'numeric' });
const rs = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');

// Skeleton shown while the profile loads (same shape as the page, so nothing jumps)
function DashboardSkeleton() {
  return (
    <div className={p.page} aria-busy="true" aria-label="Loading your dashboard">
      <Skeleton w={140} h={12} />
      <Skeleton w="min(420px, 80%)" h={44} style={{ marginTop: 14 }} />
      <Skeleton h={220} r={10} style={{ marginTop: 32 }} />
      <Skeleton w={200} h={28} style={{ marginTop: 48 }} />
      {[0, 1].map((i) => <Skeleton key={i} h={110} style={{ marginTop: 20 }} />)}
    </div>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [filerTypes, setFilerTypes] = useState<string[]>([]);
  const [authEmail, setAuthEmail] = useState('');
  // Filings the user approved in Sahara, one per tax year (null = still loading or not available)
  const [filings, setFilings] = useState<FilingSummary[] | null>(null);

  useEffect(() => {
    const checkUser = async () => {
      try {
        const { data: { user } } = await supabase.auth.getUser();

        if (!user) {
          router.push('/auth/login');
          return;
        }
        setAuthEmail(user.email ?? '');
        listFilings(supabase).then(setFilings).catch(() => setFilings([]));

        const types = user.user_metadata?.filer_types;
        if (Array.isArray(types)) setFilerTypes(types);

        const { data: profileData, error } = await supabase
          .from('profiles')
          .select('*')
          .eq('id', user.id)
          .single();

        if (error || !profileData) {
          // No profile row (e.g. the sign-up trigger didn't run): still open the dashboard, from the sign-up details.
          if (error) console.error('Error fetching profile:', error);
          const m = user.user_metadata ?? {};
          setProfile({
            id: user.id,
            email: user.email ?? '',
            first_name: m.first_name ?? '',
            last_name: m.last_name ?? '',
            full_name_on_cnic: m.full_name_on_cnic ?? '',
            cnic_number: m.cnic_number ?? '',
            phone_number: m.phone_number ?? '',
            created_at: user.created_at,
          });
        } else {
          setProfile(profileData);
        }
      } catch (error) {
        console.error('Error:', error);
        router.push('/auth/login');
      } finally {
        setLoading(false);
      }
    };

    checkUser();
  }, [router]);

  const handleLogout = async () => {
    await supabase.auth.signOut();
    router.push('/');
  };

  if (loading) return <DashboardSkeleton />;

  // Profile missing
  if (!profile) {
    return (
      <div className={`${p.page} ${p.centered}`}>
        <p>Profile not found.</p>
        <Button variant="secondary" onClick={handleLogout}>Back to login</Button>
      </div>
    );
  }

  const filerText = filerTypes.map((t) => FILER_LABELS[t] ?? t).join(', ');
  const current = filings?.find((f) => f.tax_year === SAHARA_YEAR) ?? null;

  return (
    <Handoff className={p.page}>
      {/* Greeting */}
      <header className={p.head}>
        <div className={p.headText}>
          <p className={styles.date}>{new Date().toLocaleDateString('en-PK', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p>
          <h1 className={p.h1} style={{ marginTop: 8 }}>
            {getGreeting()}{profile.first_name ? <>, <em>{profile.first_name}</em></> : ''}
          </h1>
          <p className={p.lede}>Welcome back to your tax dossier.</p>
        </div>
      </header>

      {/* This year's return */}
      <section className={styles.year} aria-labelledby="year-h">
        <Guilloche className={styles.guil} />
        <div>
          <p className={styles.yearLabel} id="year-h">Tax year {yearLabel(SAHARA_YEAR)}</p>
          {filings === null ? (
            <div aria-busy="true" aria-label="Loading your filings"><Skeleton w={260} h={40} style={{ marginTop: 10, background: 'rgba(255,255,255,.12)' }} /></div>
          ) : current ? (
            <>
              <p className={styles.yearState}>{current.status === 'filed' ? 'Filed' : 'Approved'}</p>
              <p className={styles.yearSub}>You approved this return in Sahara on {fmtDate(current.updated_at, 'long')}.</p>
              {current.has_plan && <p className={styles.ready}>IRIS plan ready for the extension</p>}
            </>
          ) : (
            <>
              <p className={styles.yearState}>Not filed yet</p>
              <p className={styles.yearSub}>Start with a few yes or no questions. Sahara works out your tax and gives you a draft to enter in IRIS.</p>
            </>
          )}
          {filings !== null && (
            <div className={styles.yearActions}>
              {current
                ? <ButtonLink href="/dashboard/history" variant="onDark">Open filing history</ButtonLink>
                : <ButtonLink href="/dashboard/chat" variant="onDark">File your 2026 return</ButtonLink>}
            </div>
          )}
        </div>
        {current && current.balance !== null && (
          <div className={styles.figure}>
            <span className={styles.figureLabel}>{current.balance < 0 ? 'Refund' : current.balance > 0 ? 'Tax due' : 'Result'}</span>
            {current.balance === 0
              ? <span className={styles.figureValue}>Nothing due</span>
              : <CountUp className={styles.figureValue} value={Math.abs(current.balance)} />}
          </div>
        )}
      </section>

      {/* What to do: one entry per assistant */}
      <section className={p.section} aria-labelledby="agents-h">
        <div className={p.sectionHead}><h2 className={p.h2} id="agents-h">Your assistants</h2></div>
        <ul className={`${styles.agents} rise`} role="list">
          {ACTIONS.map((a) => (
            <li key={a.href}>
              <Link href={a.href} className={styles.agent}>
                <Monogram letter={a.letter} large />
                <span className={styles.agentName}><strong>{a.agent}</strong>{a.role}</span>
                <span className={styles.agentTitle}>{a.title}</span>
                <span className={styles.agentText}>{a.text}</span>
                <span className={styles.agentGo}>{a.go}<ArrowRight size={15} aria-hidden /></span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {/* Past and current filings: what Sahara knows about each tax year */}
      <section className={p.section} aria-labelledby="filings-h">
        <div className={p.sectionHead}>
          <h2 className={p.h2} id="filings-h">Your filings</h2>
          <span className={p.sectionNote}>Each tax year you approved in Sahara, ready for the IRIS extension.</span>
        </div>
        {filings === null ? (
          <div aria-busy="true" aria-label="Loading your filings">{[0, 1].map((i) => <Skeleton key={i} h={20} style={{ margin: '16px 0' }} />)}</div>
        ) : filings.length === 0 ? (
          <EmptyState title="No filings yet">File your 2026 return in Sahara and press &ldquo;Approve and save&rdquo; at the end.</EmptyState>
        ) : (
          <div className={p.tableWrap}>
            <table className={`${p.ledger} ${p.stack}`}>
              <thead><tr><th>Tax year</th><th className={p.fig}>Result</th><th>Approved</th><th>IRIS plan</th></tr></thead>
              <tbody>
                {filings.map((f) => (
                  <tr key={f.tax_year}>
                    <td data-label="Tax year" className="num">{yearLabel(f.tax_year)}</td>
                    <td data-label="Result" className={`${p.fig} num`}>{f.balance === null ? '-' : f.balance < 0 ? `Refund ${rs(-f.balance)}`
                      : f.balance > 0 ? `Tax due ${rs(f.balance)}` : 'Nothing due'}</td>
                    <td data-label="Approved">{fmtDate(f.updated_at)}{f.status === 'filed' ? ' · filed' : ''}</td>
                    <td data-label="IRIS plan">{f.has_plan ? 'Ready' : '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className={styles.links}>
          {filings !== null && filings.length === 0 && <ButtonLink size="sm" href="/dashboard/chat">File your 2026 return</ButtonLink>}
          <ButtonLink size="sm" variant="secondary" href="/dashboard/history">Open filing history</ButtonLink>
        </div>
      </section>

      {/* Profile details */}
      <section className={p.section} aria-labelledby="profile-h">
        <div className={p.sectionHead}>
          <h2 className={p.h2} id="profile-h">Profile details</h2>
          <Link href="/dashboard/profile" className={p.sectionNote}>Your registered information</Link>
        </div>
        <dl className={p.dl}>
          <Field label="Email" value={authEmail || profile.email} />
          <Field label="Phone" value={profile.phone_number} mono />
          <Field label="Full name on CNIC" value={profile.full_name_on_cnic} />
          <Field label="CNIC number" value={profile.cnic_number} mono />
          {filerText && <Field label="Filer type" value={filerText} />}
          {profile.created_at && !Number.isNaN(Date.parse(profile.created_at)) && (
            <Field label="Member since" value={fmtDate(profile.created_at, 'long')} />
          )}
        </dl>
      </section>
    </Handoff>
  );
}

function Field({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className={mono ? 'mono' : undefined}>{value || '-'}</dd>
    </div>
  );
}
