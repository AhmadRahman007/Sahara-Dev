// FILE: frontend/app/dashboard/page.tsx | DASHBOARD HOME PAGE
'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import styles from './dashboard.module.css';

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
  freelancer: 'Freelancer',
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
];

// Skeleton shown while the profile loads (keeps the page shape stable)
function DashboardSkeleton() {
  return (
    <div className={styles.page} aria-busy="true" aria-label="Loading your dashboard">
      <header className={styles.topbar}>
        <span className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={32} height={32} />
          SAHARA
        </span>
      </header>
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

  useEffect(() => {
    const checkUser = async () => {
      try {
        const { data: { user } } = await supabase.auth.getUser();

        if (!user) {
          router.push('/auth/login');
          return;
        }

        const types = user.user_metadata?.filer_types;
        if (Array.isArray(types)) setFilerTypes(types);

        const { data: profileData, error } = await supabase
          .from('profiles')
          .select('*')
          .eq('id', user.id)
          .single();

        if (error) {
          console.error('Error fetching profile:', error);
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
      {/* Top bar */}
      <header className={styles.topbar}>
        <span className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={32} height={32} />
          SAHARA
        </span>
        <div className={styles.topbarRight}>
          <span className={styles.topbarUser}>
            {profile.first_name} {profile.last_name}
          </span>
          <button className={styles.logoutBtn} onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <main className={styles.main}>
        {/* Greeting */}
        <div className={styles.greeting}>
          <h1 className={styles.greetingTitle}>
            {getGreeting()}, {profile.first_name}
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

        {/* Profile details */}
        <section className={styles.card}>
          <p className={styles.sectionTitle}>Profile details</p>
          <p className={styles.sectionSubtitle}>Your registered information</p>

          <div className={styles.profileGrid}>
            <Field label="Email" value={profile.email} />
            <Field label="Phone" value={profile.phone_number} />
            <Field label="Full name on CNIC" value={profile.full_name_on_cnic} />
            <Field label="CNIC number" value={profile.cnic_number} />
            {filerText && <Field label="Filer type" value={filerText} />}
            <Field
              label="Member since"
              value={new Date(profile.created_at).toLocaleDateString('en-PK', {
                year: 'numeric', month: 'long', day: 'numeric',
              })}
            />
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