'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import { getAllDocuments, SavedDocument } from '@/lib/localDB';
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

// How long ago a date was
function timeAgo(dateString: string) {
  const diff = Date.now() - new Date(dateString).getTime();
  const mins = Math.floor(diff / 60000);
  const hours = Math.floor(mins / 60);
  const days = Math.floor(hours / 24);
  if (days > 0) return `${days} day${days > 1 ? 's' : ''} ago`;
  if (hours > 0) return `${hours} hour${hours > 1 ? 's' : ''} ago`;
  return `${mins} min${mins > 1 ? 's' : ''} ago`;
}

const STEPS = ['Documents', 'Review', 'Optimize', 'Submit'];

export default function Dashboard() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [recentDocs, setRecentDocs] = useState<SavedDocument[]>([]);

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

    const loadRecentDocs = async () => {
      try {
        const all = await getAllDocuments();
        setRecentDocs(all.slice(0, 4)); // show latest 4 only
      } catch (err) {
        console.error('Could not load local docs:', err);
      }
    };

    checkUser();
    loadRecentDocs();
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

        {/* ── Tax Filing Status ── */}
        <div className={styles.card}>
          <div className={styles.filingCardHeader}>
            <p className={styles.filingCardTitle}>
              Tax Filing Status — 2024–2025
            </p>
            <p className={styles.filingCardSubtitle}>
              Track your progress towards completing your tax return
            </p>
          </div>

          {/* Progress bar */}
          <div className={styles.progressRow}>
            <span className={styles.progressLabel}>Data Gathering</span>
            <span className={styles.progressPercent}>30% Complete</span>
          </div>
          <div className={styles.progressTrack}>
            <div className={styles.progressFill} />
          </div>

          {/* Step indicators */}
          <div className={styles.steps}>
            {STEPS.map((step, i) => (
              <div className={styles.step} key={step}>
                <div className={`${styles.stepDot} ${i === 0 ? styles.stepDotActive : ''}`}>
                  <div className={`${styles.stepDotInner} ${i === 0 ? styles.stepDotInnerActive : ''}`} />
                </div>
                <span className={`${styles.stepLabel} ${i === 0 ? styles.stepLabelActive : ''}`}>
                  {step}
                </span>
              </div>
            ))}
          </div>

          {/* CTA */}
          <a href="/dashboard/intake" className={styles.startBtn}>
            Start New Filing
          </a>{' '}
          <a href="/dashboard/chat" className={styles.uploadNewBtn}>
            Ask SAHARA
          </a>
        </div>

        {/* ── Recent Uploads ── */}
        <div className={styles.card}>
          <div className={styles.sectionHeader}>
            <div>
              <p className={styles.sectionTitle}>Recent Uploads</p>
              <p className={styles.sectionSubtitle}>Your recently added documents</p>
            </div>
            <a href="/dashboard/upload" className={styles.uploadNewBtn}>
              Upload New
            </a>
          </div>

          {recentDocs.length === 0 ? (
            <div className={styles.emptyDocs}>
              No documents uploaded yet. Upload your first salary slip to get started.
            </div>
          ) : (
            <div className={styles.docsGrid}>
              {recentDocs.map((doc) => (
                <div
                  key={doc.id}
                  className={styles.docCard}
                  onClick={() => router.push('/dashboard/documents')}
                >
                  <div className={styles.docThumb}>
                    <span className={styles.docBadge}>DOC</span>
                  </div>
                  <div className={styles.docInfo}>
                    <p className={styles.docName}>{doc.fileName}</p>
                    <p className={styles.docDate}>{timeAgo(doc.savedAt)}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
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