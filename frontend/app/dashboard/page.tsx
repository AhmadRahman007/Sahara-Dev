'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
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

// Greeting based on time of day
function getGreeting() {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good Morning';
  if (hour < 17) return 'Good Afternoon';
  return 'Good Evening';
}

export default function Dashboard() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);

  useEffect(() => {
    const checkUser = async () => {
      try {
        const { data: { user } } = await supabase.auth.getUser();

        if (!user) {
          router.push('/auth/login');
          return;
        }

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

  // ── Loading state ──
  if (loading) {
    return (
      <div className={styles.centered}>
        <p>Loading your dashboard</p>
      </div>
    );
  }

  // ── Profile missing ──
  if (!profile) {
    return (
      <div className={styles.centered}>
        <p>Profile not found.</p>
        <button className={styles.centeredBtn} onClick={handleLogout}>
          Back to Login
        </button>
      </div>
    );
  }

  return (
    <div className={styles.page}>

      {/* ── Top bar ── */}
      <div className={styles.topbar}>
        <span className={styles.topbarBrand}>SAHARA</span>
        <div className={styles.topbarRight}>
          <span className={styles.topbarUser}>
            {profile.first_name} {profile.last_name}
          </span>
          <button className={styles.logoutBtn} onClick={handleLogout}>
            Sign Out
          </button>
        </div>
      </div>

      <div className={styles.main}>

        {/* ── Greeting ── */}
        <div className={styles.greeting}>
          <h1 className={styles.greetingTitle}>
            {getGreeting()}, {profile.first_name}
          </h1>
          <p className={styles.greetingSubtitle}>
            Welcome back to your tax dossier
          </p>
        </div>

        {/* ── What to do ── */}
        <div className={styles.actions}>
          <a href="/dashboard/chat" className={styles.actionCard}>
            <span className={styles.actionKicker}>With Sahara, filing assistant · tax year 2026</span>
            <span className={styles.actionTitle}>File my tax return</span>
            <span className={styles.actionText}>
              A few yes / no questions, then your documents and figures on one board. Sahara works out your tax and
              gives you a draft to enter in IRIS.
            </span>
            <span className={styles.actionGo}>Start filing</span>
          </a>
          <a href="/dashboard/wealth" className={`${styles.actionCard} ${styles.actionCardJohn}`}>
            <span className={styles.actionKicker}>With Nisaab, wealth statement advisor</span>
            <span className={styles.actionTitle}>Balance my wealth statement</span>
            <span className={styles.actionText}>
              Upload all your bank statements. Nisaab reads every transaction, shows what doesn&apos;t add up and how
              to fix it within the law, and fills it into your return.
            </span>
            <span className={styles.actionGo}>Open Nisaab</span>
          </a>
          <a href="/dashboard/vakil" className={`${styles.actionCard} ${styles.actionCardVakil}`}>
            <span className={styles.actionKicker}>With Vakil, tax-law assistant</span>
            <span className={styles.actionTitle}>Ask about the tax law</span>
            <span className={styles.actionText}>
              Any question about Pakistani income tax, or your own situation, in English or Roman Urdu. Vakil answers
              from the Income Tax Ordinance and shows the sections.
            </span>
            <span className={styles.actionGo}>Ask Vakil</span>
          </a>
        </div>

        {/* ── Profile Details ── */}
        <div className={styles.card}>
          <div className={styles.sectionHeader}>
            <div>
              <p className={styles.sectionTitle}>Profile Details</p>
              <p className={styles.sectionSubtitle}>Your registered information</p>
            </div>
          </div>

          <div className={styles.profileGrid}>
            <div className={styles.profileField}>
              <span className={styles.profileFieldLabel}>Email</span>
              <span className={styles.profileFieldValue}>{profile.email}</span>
            </div>
            <div className={styles.profileField}>
              <span className={styles.profileFieldLabel}>Phone</span>
              <span className={styles.profileFieldValue}>{profile.phone_number}</span>
            </div>
            <div className={styles.profileField}>
              <span className={styles.profileFieldLabel}>Full Name on CNIC</span>
              <span className={styles.profileFieldValue}>{profile.full_name_on_cnic}</span>
            </div>
            <div className={styles.profileField}>
              <span className={styles.profileFieldLabel}>CNIC Number</span>
              <span className={styles.profileFieldValue}>{profile.cnic_number}</span>
            </div>
            <div className={styles.profileField}>
              <span className={styles.profileFieldLabel}>Member Since</span>
              <span className={styles.profileFieldValue}>
                {new Date(profile.created_at).toLocaleDateString('en-PK', {
                  year: 'numeric', month: 'long', day: 'numeric'
                })}
              </span>
            </div>
          </div>
        </div>

      </div>
    </div>
  );
}