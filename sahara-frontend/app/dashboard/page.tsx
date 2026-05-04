'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import { getAllDocuments, deleteDocument, SavedDocument } from '@/lib/localDB';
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

/* 
  SESSION SETTINGS

  For testing:
  2 minutes = 2 * 60 * 1000

  For normal demo:
  1 hour = 60 * 60 * 1000

  For production-style:
  24 hours = 24 * 60 * 60 * 1000
*/
const SESSION_DURATION_MS = 60 * 60 * 1000; // 1 hour
const SESSION_START_KEY = 'sahara_session_started_at';

function getRemainingSessionTime() {
  const savedStartTime = localStorage.getItem(SESSION_START_KEY);

  if (!savedStartTime) {
    const now = Date.now();
    localStorage.setItem(SESSION_START_KEY, now.toString());
    return SESSION_DURATION_MS;
  }

  const sessionStartTime = Number(savedStartTime);

  if (!sessionStartTime || Number.isNaN(sessionStartTime)) {
    const now = Date.now();
    localStorage.setItem(SESSION_START_KEY, now.toString());
    return SESSION_DURATION_MS;
  }

  const elapsedTime = Date.now() - sessionStartTime;
  return SESSION_DURATION_MS - elapsedTime;
}

function formatTimeLeft(milliseconds: number) {
  const totalSeconds = Math.max(0, Math.floor(milliseconds / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;

  return `${minutes}m ${seconds}s`;
}

export default function Dashboard() {
  const router = useRouter();

  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [localDocs, setLocalDocs] = useState<SavedDocument[]>([]);
  const [sessionTimeLeft, setSessionTimeLeft] = useState(SESSION_DURATION_MS);

  useEffect(() => {
    fetchInitialData();

    // Check session every 30 seconds
    const sessionInterval = setInterval(() => {
      checkSessionExpiry();
    }, 30000);

    // Also check when user comes back to tab
    const handleTabFocus = () => {
      checkSessionExpiry();
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        checkSessionExpiry();
      }
    };

    window.addEventListener('focus', handleTabFocus);
    document.addEventListener('visibilitychange', handleVisibilityChange);

    // Listen to Supabase auth changes
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === 'SIGNED_OUT' || !session) {
        localStorage.removeItem(SESSION_START_KEY);
        router.replace('/auth/login');
      }

      if (event === 'SIGNED_IN') {
        localStorage.setItem(SESSION_START_KEY, Date.now().toString());
      }
    });

    return () => {
      clearInterval(sessionInterval);
      window.removeEventListener('focus', handleTabFocus);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      subscription.unsubscribe();
    };
  }, []);

  const checkSessionExpiry = async () => {
    const {
      data: { session },
    } = await supabase.auth.getSession();

    if (!session) {
      localStorage.removeItem(SESSION_START_KEY);
      router.replace('/auth/login');
      return;
    }

    const remainingTime = getRemainingSessionTime();
    setSessionTimeLeft(remainingTime);

    if (remainingTime <= 0) {
      alert('Your session has expired. Please login again.');

      localStorage.removeItem(SESSION_START_KEY);
      await supabase.auth.signOut();

      router.replace('/auth/login');
    }
  };

  const fetchInitialData = async () => {
    try {
      // 1. Check Auth & Fetch Profile
      const {
        data: { user },
      } = await supabase.auth.getUser();

      if (!user) {
        localStorage.removeItem(SESSION_START_KEY);
        router.replace('/auth/login');
        return;
      }

      // 2. Check custom session expiry
      const remainingTime = getRemainingSessionTime();
      setSessionTimeLeft(remainingTime);

      if (remainingTime <= 0) {
        localStorage.removeItem(SESSION_START_KEY);
        await supabase.auth.signOut();
        router.replace('/auth/login');
        return;
      }

      // 3. Fetch profile
      const { data: profileData, error } = await supabase
        .from('profiles')
        .select('*')
        .eq('id', user.id)
        .single();

      if (error) throw error;

      setProfile(profileData);

      // 4. Fetch locally saved documents
      const docs = await getAllDocuments();
      setLocalDocs(docs);
    } catch (error) {
      console.error('Error:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    localStorage.removeItem(SESSION_START_KEY);
    await supabase.auth.signOut();
    router.replace('/');
  };

  const handleDeleteDoc = async (id: number) => {
    if (confirm('Delete this local record?')) {
      await deleteDocument(id);
      const updated = await getAllDocuments();
      setLocalDocs(updated);
    }
  };

  if (loading) {
    return (
      <div style={{ padding: '50px', textAlign: 'center' }}>
        Loading Sahara Dashboard...
      </div>
    );
  }

  return (
    <div
      style={{
        maxWidth: '900px',
        margin: '0 auto',
        padding: '20px',
        fontFamily: 'sans-serif',
      }}
    >
      {/* Top Navigation */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: '40px',
          borderBottom: '1px solid #eee',
          paddingBottom: '20px',
        }}
      >
        <div>
          <h2 style={{ margin: 0, color: '#1a202c' }}>SAHARA Tax AI</h2>

          <p style={{ margin: '6px 0 0', fontSize: '13px', color: '#718096' }}>
            Session expires in: <strong>{formatTimeLeft(sessionTimeLeft)}</strong>
          </p>
        </div>

        <button
          onClick={handleLogout}
          style={{
            padding: '8px 16px',
            color: '#e53e3e',
            border: '1px solid #e53e3e',
            background: 'none',
            borderRadius: '6px',
            cursor: 'pointer',
          }}
        >
          Logout
        </button>
      </div>

      {/* Profile Card */}
      <div
        style={{
          backgroundColor: '#f7fafc',
          padding: '25px',
          borderRadius: '12px',
          marginBottom: '30px',
          border: '1px solid #e2e8f0',
        }}
      >
        <h3 style={{ marginTop: 0 }}>
          Welcome, {profile?.first_name} {profile?.last_name}
        </h3>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: '1fr 1fr',
            gap: '10px',
            fontSize: '14px',
            color: '#4a5568',
          }}
        >
          <p>
            <strong>CNIC:</strong> {profile?.cnic_number}
          </p>
          <p>
            <strong>Email:</strong> {profile?.email}
          </p>
          <p>
            <strong>Phone:</strong> {profile?.phone_number}
          </p>
        </div>
      </div>

      {/* Main Actions */}
      <div style={{ textAlign: 'center', marginBottom: '40px' }}>
        <button
          onClick={() => router.push('/dashboard/upload')}
          style={{
            padding: '15px 30px',
            backgroundColor: '#3182ce',
            color: 'white',
            border: 'none',
            borderRadius: '8px',
            fontSize: '16px',
            fontWeight: 'bold',
            cursor: 'pointer',
            boxShadow: '0 4px 6px rgba(0,0,0,0.1)',
          }}
        >
          ➕ Process New Salary Slip
        </button>
      </div>
  
      {/* Document History */}
      <h3
        style={{
          borderBottom: '2px solid #3182ce',
          display: 'inline-block',
          marginBottom: '20px',
        }}
      >
        Document History
      </h3>

      {localDocs.length === 0 ? (
        <div
          style={{
            padding: '40px',
            textAlign: 'center',
            border: '2px dashed #cbd5e0',
            borderRadius: '12px',
            color: '#718096',
          }}
        >
          No documents processed yet. Click the button above to start.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '15px' }}>
          {localDocs.map((doc) => (
            <div
              key={doc.id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '15px',
                border: '1px solid #e2e8f0',
                borderRadius: '10px',
                backgroundColor: 'white',
              }}
            >
              <div>
                <div style={{ fontWeight: 'bold', fontSize: '16px' }}>
                  {doc.month || 'Salary Slip'}
                </div>

                <div style={{ fontSize: '12px', color: '#a0aec0' }}>
                  {doc.fileName} • {new Date(doc.savedAt).toLocaleDateString()}
                </div>
              </div>

              <div style={{ textAlign: 'right' }}>
                <div style={{ fontWeight: 'bold', color: '#2d3748' }}>
                  PKR {doc.salary}
                </div>

                <button
                  onClick={() => doc.id && handleDeleteDoc(doc.id)}
                  style={{
                    color: '#e53e3e',
                    fontSize: '12px',
                    background: 'none',
                    border: 'none',
                    cursor: 'pointer',
                    padding: 0,
                    marginTop: '5px',
                  }}
                >
                  Delete
                </button>
                
              </div>
            </div>
          ))}
          
        </div>
      )}
            {/* Tax Consultant AI */}
      <div
        style={{
          marginTop: '30px',
          padding: '20px',
          backgroundColor: '#e0f2fe',
          borderRadius: '8px',
          border: '1px solid #0ea5e9',
        }}
      >
        <h3 style={{ marginTop: 0, color: '#0369a1' }}>
          💬 AI Tax Consultant
        </h3>

        <p>
          Get instant answers about Pakistani tax law, deductions, and strategies
        </p>

        <a
          href="/dashboard/chat"
          style={{
            display: 'inline-block',
            marginTop: 12,
            padding: '10px 20px',
            background: '#0ea5e9',
            color: '#fff',
            borderRadius: 6,
            textDecoration: 'none',
            fontWeight: 600,
          }}
        >
          💬 Start Conversation
        </a>
      </div>
    </div>
  );
}