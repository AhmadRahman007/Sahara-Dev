'use client';

import { useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import styles from './signup.module.css';

export default function SignupPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const [formData, setFormData] = useState({
    email: '',
    password: '',
    firstName: '',
    lastName: '',
    fullNameOnCnic: '',
    cnicNumber: '',
    phoneNumber: '',
  });

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
  };

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');

    try {
      const { data, error } = await supabase.auth.signUp({
        email: formData.email,
        password: formData.password,
        options: {
          data: {
            first_name: formData.firstName,
            last_name: formData.lastName,
            full_name_on_cnic: formData.fullNameOnCnic,
            cnic_number: formData.cnicNumber,
            phone_number: formData.phoneNumber,
          },
        },
      });

      if (error) throw error;

      if (data?.user && !data.session) {
        alert('Please check your email to confirm your account!');
      } else {
        router.push('/dashboard');
      }
    } catch (error: any) {
      setError(error.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.page}>
      <div className={styles.card}>

        {/* Brand */}
        <div className={styles.brand}>
          <div className={styles.brandName}>SAHARA Tax AI</div>
          <div className={styles.brandTagline}>Your personal tax consultant</div>
        </div>

        <hr className={styles.divider} />

        <h1 className={styles.heading}>Create your account</h1>
        <p className={styles.subheading}>Fill in your details to get started</p>

        {error && <div className={styles.error}>{error}</div>}

        <form onSubmit={handleSignup}>

          {/* Account section */}
          <p className={styles.sectionLabel}>Account</p>

          <div className={styles.fieldGroup}>
            <label className={styles.label}>Email address</label>
            <input
              type="email"
              name="email"
              value={formData.email}
              onChange={handleChange}
              required
              placeholder="you@example.com"
              className={styles.input}
            />
          </div>

          <div className={styles.fieldGroup}>
            <label className={styles.label}>Password</label>
            <input
              type="password"
              name="password"
              value={formData.password}
              onChange={handleChange}
              required
              placeholder="••••••••"
              className={styles.input}
            />
          </div>

          {/* Personal section */}
          <p className={styles.sectionLabel}>Personal Details</p>

          <div className={styles.row}>
            <div>
              <label className={styles.label}>First Name</label>
              <input
                type="text"
                name="firstName"
                value={formData.firstName}
                onChange={handleChange}
                required
                placeholder="Ali"
                className={styles.input}
              />
            </div>
            <div>
              <label className={styles.label}>Last Name</label>
              <input
                type="text"
                name="lastName"
                value={formData.lastName}
                onChange={handleChange}
                required
                placeholder="Khan"
                className={styles.input}
              />
            </div>
          </div>

          {/* Identity section */}
          <p className={styles.sectionLabel}>Identity Verification</p>

          <div className={styles.fieldGroup}>
            <label className={styles.label}>Full Name on CNIC</label>
            <input
              type="text"
              name="fullNameOnCnic"
              value={formData.fullNameOnCnic}
              onChange={handleChange}
              required
              placeholder="As printed on your CNIC"
              className={styles.input}
            />
          </div>

          <div className={styles.fieldGroup}>
            <label className={styles.label}>CNIC Number</label>
            <input
              type="text"
              name="cnicNumber"
              value={formData.cnicNumber}
              onChange={handleChange}
              required
              placeholder="xxxxx-xxxxxxx-x"
              className={styles.input}
            />
            <p className={styles.hint}>Format: 42101-1234567-8</p>
          </div>

          <div className={styles.fieldGroup}>
            <label className={styles.label}>Phone Number</label>
            <input
              type="tel"
              name="phoneNumber"
              value={formData.phoneNumber}
              onChange={handleChange}
              required
              placeholder="+92xxxxxxxxxx"
              className={styles.input}
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className={styles.submitBtn}
          >
            {loading ? 'Creating account...' : 'Create Account'}
          </button>

        </form>

        <p className={styles.footer}>
          Already have an account?{' '}
          <Link href="/auth/login">Log in</Link>
        </p>

      </div>
    </div>
  );
}
