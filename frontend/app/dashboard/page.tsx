// FILE: frontend/app/dashboard/page.tsx | DASHBOARD HOME PAGE
'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import styles from './dashboard.module.css';
import { listFilings, type FilingSummary } from '@/lib/sahara/filings';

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

// Greeting based on time of day
function getGreeting() {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good Morning';
  if (hour < 17) return 'Good Afternoon';
  return 'Good Evening';
}

const ACTIONS = [
  {
    href: '/dashboard/chat',
    agent: 'Sahara',
    role: 'Filing assistant, tax year 2026',
    title: 'File my tax return',
    text: 'A few yes or no questions, then your documents and figures on one board. Sahara works out your tax and gives you a draft to enter in IRIS.',
    go: 'Start filing',
  },
  {
    href: '/dashboard/wealth',
    agent: 'Nisaab',
    role: 'Wealth statement advisor',
    title: 'Balance my wealth statement',
    text: "Upload all your bank statements. Nisaab reads every transaction, shows what doesn't add up and how to fix it within the law, and fills it into your return.",
    go: 'Open Nisaab',
  },
  {
    href: '/dashboard/vakil',
    agent: 'Vakil',
    role: 'Tax law assistant',
    title: 'Ask about the tax law',
    text: 'Any question about Pakistani income tax, or your own situation, in English or Roman Urdu. Vakil answers from the Income Tax Ordinance and shows the sections.',
    go: 'Ask Vakil',
  },
  {
    href: '/dashboard/amanat',
    agent: 'Amanat',
    role: 'Savings and investment guide',
    title: 'Where should I keep my money?',
    text: 'National Savings, bank deposits, mutual funds and pension funds compared from rates checked every morning, with the tax on each and a plan from what you can save.',
    go: 'Open Amanat',
  },
];

// Skeleton shown while the profile loads (keeps the page shape stable)
function DashboardSkeleton() {
  return (
    <div className={styles.page} aria-busy="true" aria-label="Loading your dashboard">
      <div className={styles.main}>
        <div className={`${styles.skel} ${styles.skelTitle}`} />
        <div className={`${styles.skel} ${styles.skelLine}`} />
        <div className={styles.skelRows}>
          {[0, 1, 2].map((i) => (
            <div key={i} className={`${styles.skel} ${styles.skelRow}`} />
          ))}
        </div>
        <div className={`${styles.skel} ${styles.skelBlock}`} />
      </div>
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
      <div className={styles.centered}>
        <p>Profile not found.</p>
        <button className={styles.centeredBtn} onClick={handleLogout}>
          Back to login
        </button>
      </div>
    );
  }

  const filerText = filerTypes.map((t) => FILER_LABELS[t] ?? t).join(', ');

  return (
    <div className={styles.page}>
      <main className={styles.main}>
        {/* Greeting */}
        <div className={styles.greeting}>
          <h1 className={styles.greetingTitle}>
            {getGreeting()}{profile.first_name ? `, ${profile.first_name}` : ''}
          </h1>
          <p className={styles.greetingSubtitle}>Welcome back to your tax dossier</p>
        </div>

        {/* What to do: one ruled row per assistant */}
        <h2 className={styles.sectionHeading}>Your assistants</h2>
        <ul className={styles.actions}>
          {ACTIONS.map((a) => (
            <li key={a.href}>
              <Link href={a.href} className={styles.actionRow}>
                <span className={styles.actionWho}>
                  <strong>{a.agent}</strong>
                  <span>{a.role}</span>
                </span>
                <span className={styles.actionBody}>
                  <span className={styles.actionTitle}>{a.title}</span>
                  <span className={styles.actionText}>{a.text}</span>
                </span>
                <span className={styles.actionGo}>{a.go}</span>
              </Link>
            </li>
          ))}
        </ul>


        {/* Past and current filings: what Sahara knows about each tax year */}
        <section className={styles.card}>
          <p className={styles.sectionTitle}>Your filings</p>
          <p className={styles.sectionSubtitle}>Each tax year you approved in Sahara, ready for the IRIS extension.</p>
          {filings === null ? (
            <p className={styles.sectionSubtitle}>Loading…</p>
          ) : filings.length === 0 ? (
            <p className={styles.sectionSubtitle}>
              None yet. File your 2026 return in Sahara and press &ldquo;Approve and save&rdquo; at the end.
            </p>
          ) : (
            <table className={styles.filings}>
              <thead><tr><th>Tax year</th><th>Result</th><th>Approved</th><th>IRIS plan</th></tr></thead>
              <tbody>
                {filings.map((f) => (
                  <tr key={f.tax_year}>
                    <td>{f.tax_year - 1}&ndash;{String(f.tax_year).slice(2)}</td>
                    <td>{f.balance === null ? '-' : f.balance < 0 ? `Refund Rs ${Math.round(-f.balance).toLocaleString('en-PK')}`
                      : f.balance > 0 ? `Tax due Rs ${Math.round(f.balance).toLocaleString('en-PK')}` : 'Nothing due'}</td>
                    <td>{new Date(f.updated_at).toLocaleDateString('en-PK', { year: 'numeric', month: 'short', day: 'numeric' })}
                      {f.status === 'filed' ? ' · filed' : ''}</td>
                    <td>{f.has_plan ? 'Ready' : '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className={styles.cardActions}>
            {filings !== null && filings.length === 0 && <Link className={styles.smallBtn} href="/dashboard/chat">File your 2026 return</Link>}
            <Link className={styles.smallBtn} href="/dashboard/history">Open filing history</Link>
          </div>
        </section>

        {/* Profile details */}
        <section className={styles.card}>
          <p className={styles.sectionTitle}>Profile details</p>
          <p className={styles.sectionSubtitle}>Your registered information</p>

          <div className={styles.profileGrid}>
            <Field label="Email" value={authEmail || profile.email} />
            <Field label="Phone" value={profile.phone_number} />
            <Field label="Full name on CNIC" value={profile.full_name_on_cnic} />
            <Field label="CNIC number" value={profile.cnic_number} />
            {filerText && <Field label="Filer type" value={filerText} />}
            {profile.created_at && !Number.isNaN(Date.parse(profile.created_at)) && (
              <Field
                label="Member since"
                value={new Date(profile.created_at).toLocaleDateString('en-PK', {
                  year: 'numeric', month: 'long', day: 'numeric',
                })}
              />
            )}
          </div>
        </section>
      </main>
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div className={styles.profileField}>
      <span className={styles.profileFieldLabel}>{label}</span>
      <span className={styles.profileFieldValue}>{value}</span>
    </div>
  );
}