'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import { getAllDocuments, deleteDocument, SavedDocument } from '@/lib/localDB';
import styles from './dashboard.module.css'; // Assuming you'll add some CSS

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

export default function Dashboard() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [localDocs, setLocalDocs] = useState<SavedDocument[]>([]);

  useEffect(() => {
    fetchInitialData();
  }, []);

  const fetchInitialData = async () => {
    try {
      // 1. Check Auth & Fetch Profile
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

      if (error) throw error;
      setProfile(profileData);

      // 2. Fetch Locally Saved Documents
      const docs = await getAllDocuments();
      setLocalDocs(docs);

    } catch (error) {
      console.error('Error:', error);
      // Optional: router.push('/auth/login');
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    await supabase.auth.signOut();
    router.push('/');
  };

  const handleDeleteDoc = async (id: number) => {
    if (confirm("Delete this local record?")) {
      await deleteDocument(id);
      const updated = await getAllDocuments();
      setLocalDocs(updated);
    }
  };

  if (loading) return <div style={{ padding: '50px', textAlign: 'center' }}>Loading Sahara Dashboard...</div>;

  return (
    <div style={{ maxWidth: '900px', margin: '0 auto', padding: '20px', fontFamily: 'sans-serif' }}>
      
      {/* Top Navigation */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '40px', borderBottom: '1px solid #eee', paddingBottom: '20px' }}>
        <h2 style={{ margin: 0, color: '#1a202c' }}>SAHARA Tax AI</h2>
        <button onClick={handleLogout} style={{ padding: '8px 16px', color: '#e53e3e', border: '1px solid #e53e3e', background: 'none', borderRadius: '6px', cursor: 'pointer' }}>
          Logout
        </button>
      </div>

      {/* Profile Card */}
      <div style={{ backgroundColor: '#f7fafc', padding: '25px', borderRadius: '12px', marginBottom: '30px', border: '1px solid #e2e8f0' }}>
        <h3 style={{ marginTop: 0 }}>Welcome, {profile?.first_name} {profile?.last_name}</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', fontSize: '14px', color: '#4a5568' }}>
          <p><strong>CNIC:</strong> {profile?.cnic_number}</p>
          <p><strong>Email:</strong> {profile?.email}</p>
          <p><strong>Phone:</strong> {profile?.phone_number}</p>
        </div>
      </div>

      {/* Main Actions */}
      <div style={{ textAlign: 'center', marginBottom: '40px' }}>
        <button 
          onClick={() => router.push('/dashboard/upload')}
          style={{ padding: '15px 30px', backgroundColor: '#3182ce', color: 'white', border: 'none', borderRadius: '8px', fontSize: '16px', fontWeight: 'bold', cursor: 'pointer', boxShadow: '0 4px 6px rgba(0,0,0,0.1)' }}
        >
          ➕ Process New Salary Slip
        </button>
      </div>

      {/* Document History */}
      <h3 style={{ borderBottom: '2px solid #3182ce', display: 'inline-block', marginBottom: '20px' }}>Document History</h3>
      
      {localDocs.length === 0 ? (
        <div style={{ padding: '40px', textAlign: 'center', border: '2px dashed #cbd5e0', borderRadius: '12px', color: '#718096' }}>
          No documents processed yet. Click the button above to start.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '15px' }}>
          {localDocs.map((doc) => (
            <div key={doc.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '15px', border: '1px solid #e2e8f0', borderRadius: '10px', backgroundColor: 'white' }}>
              <div>
                <div style={{ fontWeight: 'bold', fontSize: '16px' }}>{doc.month || 'Salary Slip'}</div>
                <div style={{ fontSize: '12px', color: '#a0aec0' }}>{doc.fileName} • {new Date(doc.savedAt).toLocaleDateString()}</div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontWeight: 'bold', color: '#2d3748' }}>PKR {doc.salary}</div>
                <button 
                  onClick={() => doc.id && handleDeleteDoc(doc.id)}
                  style={{ color: '#e53e3e', fontSize: '12px', background: 'none', border: 'none', cursor: 'pointer', padding: 0, marginTop: '5px' }}
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}