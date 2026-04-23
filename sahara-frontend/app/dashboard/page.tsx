'use client';

import { useEffect, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';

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
  const [user, setUser] = useState<{ id: string } | null>(null);

  useEffect(() => {
    checkUser();
  }, []);

  const checkUser = async () => {
    try {
      // Check if user is authenticated
      const { data: { user } } = await supabase.auth.getUser();

      if (!user) {
        // Not logged in, redirect to login
        router.push('/auth/login');
        return;
      }

      setUser(user);

      // Fetch profile data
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

  const handleLogout = async () => {
    await supabase.auth.signOut();
    router.push('/');
  };

  if (loading) {
    return (
      <div style={{ padding: '40px', textAlign: 'center' }}>
        <h2>Loading...</h2>
      </div>
    );
  }

  if (!profile) {
    return (
      <div style={{ padding: '40px', textAlign: 'center' }}>
        <h2>Profile not found</h2>
        <button onClick={handleLogout}>Logout</button>
      </div>
    );
  }

  return (
    <div style={{ padding: '40px', maxWidth: '800px', margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '30px' }}>
        <h1>Dashboard</h1>
        <button
          onClick={handleLogout}
          style={{
            padding: '10px 20px',
            backgroundColor: '#dc2626',
            color: 'white',
            border: 'none',
            borderRadius: '5px',
            cursor: 'pointer',
          }}
        >
          Logout
        </button>
      </div>

      <div style={{ backgroundColor: '#f3f4f6', padding: '20px', borderRadius: '8px', marginBottom: '30px' }}>
        <h2 style={{ marginTop: 0 }}>Welcome, {profile.first_name}!</h2>
        <p style={{ color: '#666' }}>Your profile information:</p>
      </div>

      <div style={{ backgroundColor: 'white', border: '1px solid #e5e7eb', borderRadius: '8px', padding: '20px' }}>
        <h3 style={{ marginTop: 0, borderBottom: '2px solid #0070f3', paddingBottom: '10px' }}>Profile Details</h3>
        
        <div style={{ display: 'grid', gap: '15px' }}>
          <div>
            <strong>Email:</strong>
            <div style={{ color: '#666', marginTop: '5px' }}>{profile.email}</div>
          </div>

          <div>
            <strong>First Name:</strong>
            <div style={{ color: '#666', marginTop: '5px' }}>{profile.first_name}</div>
          </div>

          <div>
            <strong>Last Name:</strong>
            <div style={{ color: '#666', marginTop: '5px' }}>{profile.last_name}</div>
          </div>

          <div>
            <strong>Full Name on CNIC:</strong>
            <div style={{ color: '#666', marginTop: '5px' }}>{profile.full_name_on_cnic}</div>
          </div>

          <div>
            <strong>CNIC Number:</strong>
            <div style={{ color: '#666', marginTop: '5px' }}>{profile.cnic_number}</div>
          </div>

          <div>
            <strong>Phone Number:</strong>
            <div style={{ color: '#666', marginTop: '5px' }}>{profile.phone_number}</div>
          </div>

          <div>
            <strong>Account Created:</strong>
            <div style={{ color: '#666', marginTop: '5px' }}>
              {new Date(profile.created_at).toLocaleDateString()}
            </div>
          </div>
        </div>
      </div>

      <div style={{ marginTop: '30px', padding: '20px', backgroundColor: '#eff6ff', borderRadius: '8px', border: '1px solid #0070f3' }}>
  <h3 style={{ marginTop: 0, color: '#0070f3' }}>📄 Document Processing</h3>
  <p>Upload your salary slip or document and extract data instantly.</p>

  <a
    href="/dashboard/upload"
    style={{
      display: "inline-block",
      marginTop: 20,
      padding: "10px 20px",
      background: "#0070f3",
      color: "#fff",
      borderRadius: 6,
      textDecoration: "none"
    }}
  >
    📄 Upload & Extract Document
  </a>
</div>
    </div>
  );
}