// FILE: frontend/app/dashboard/profile/page.tsx | EDIT PROFILE PAGE
'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { supabase } from '@/lib/supabaseClient';
import FilerTypeSelect, { FilerType } from '@/components/FilerTypeSelect';
import styles from './profile.module.css';

const PHONE_RE = /^(\+92|0092|0)3\d{9}$/;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function ProfileSkeleton() {
  return (
    <div className={styles.page} aria-busy="true" aria-label="Loading your profile">
      <header className={styles.topbar}>
        <span className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={28} height={28} />
          <span>SAHARA</span>
        </span>
      </header>
      <div className={styles.main}>
        <div className={`${styles.skel} ${styles.skelTitle}`} />
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className={`${styles.skel} ${styles.skelField}`} />
        ))}
      </div>
    </div>
  );
}

export default function ProfilePage() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [userId, setUserId] = useState('');
  const [currentEmail, setCurrentEmail] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [filerTypes, setFilerTypes] = useState<FilerType[]>([]);
  const [cnicName, setCnicName] = useState('');
  const [cnicNumber, setCnicNumber] = useState('');

  useEffect(() => {
    (async () => {
      try {
        const { data: { user } } = await supabase.auth.getUser();
        if (!user) {
          router.push('/auth/login');
          return;
        }
        const { data: p, error: pErr } = await supabase.from('profiles').select('*').eq('id', user.id).single();
        if (pErr) throw pErr;

        setUserId(user.id);
        setCurrentEmail(user.email ?? p.email ?? '');
        setEmail(user.email ?? p.email ?? '');
        setFirstName(p.first_name ?? '');
        setLastName(p.last_name ?? '');
        setPhone(p.phone_number ?? '');
        setCnicName(p.full_name_on_cnic ?? '');
        setCnicNumber(p.cnic_number ?? '');
        const types = user.user_metadata?.filer_types;
        if (Array.isArray(types)) setFilerTypes(types as FilerType[]);
      } catch (e) {
        console.error('Profile load failed:', e);
        setError('We could not load your profile. Please go back and try again.');
      } finally {
        setLoading(false);
      }
    })();
  }, [router]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setNotice('');

    const cleanPhone = phone.replace(/[\s\-()]/g, '');
    const cleanEmail = email.trim();
    if (!firstName.trim() || !lastName.trim()) return setError('First name and last name are required.');
    if (!PHONE_RE.test(cleanPhone)) return setError('Enter a valid Pakistani mobile number, for example +923001234567 or 03001234567.');
    if (!EMAIL_RE.test(cleanEmail)) return setError('Enter a valid email address.');
    if (filerTypes.length === 0) return setError('Select at least one filer type.');

    setSaving(true);
    try {
      const { data: rows, error: upErr } = await supabase
        .from('profiles')
        .update({ first_name: firstName.trim(), last_name: lastName.trim(), phone_number: cleanPhone })
        .eq('id', userId)
        .select('id');
      if (upErr) throw upErr;
      if (!rows || rows.length === 0) {
        throw new Error('Your changes could not be saved because the database did not allow the update. Ask the backend developer to enable profile updates.');
      }

      const emailChanged = cleanEmail.toLowerCase() !== currentEmail.toLowerCase();
      const attrs: { email?: string; data: Record<string, unknown> } = {
        data: { first_name: firstName.trim(), last_name: lastName.trim(), phone_number: cleanPhone, filer_types: filerTypes },
      };
      if (emailChanged) attrs.email = cleanEmail;
      const { error: authErr } = await supabase.auth.updateUser(attrs);
      if (authErr) throw authErr;

      setPhone(cleanPhone);
      setNotice(
        emailChanged
          ? 'Your details are saved. We sent a confirmation link to your new email address. Your email changes once you confirm it.'
          : 'Your changes are saved.'
      );
      if (emailChanged) setEmail(currentEmail);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <ProfileSkeleton />;

  return (
    <div className={styles.page}>
      <header className={styles.topbar}>
        <Link href="/dashboard" className={styles.brand} aria-label="Sahara dashboard">
          <img src="/sahara-mark.svg" alt="" width={28} height={28} />
          <span>SAHARA</span>
        </Link>
        <Link href="/dashboard" className={styles.dashBtn}>Dashboard</Link>
      </header>

      <main className={styles.main}>
        <h1 className={styles.title}>Edit profile</h1>
        <p className={styles.subtitle}>Keep your contact details up to date.</p>

        {error && <div className={styles.error} role="alert">{error}</div>}
        {notice && <div className={styles.notice} role="status">{notice}</div>}

        <form onSubmit={handleSave}>
          <p className={styles.sectionLabel}>Contact details</p>
          <div className={styles.row}>
            <div>
              <label className={styles.label} htmlFor="firstName">First name</label>
              <input id="firstName" className={styles.input} value={firstName} onChange={(e) => setFirstName(e.target.value)} required />
            </div>
            <div>
              <label className={styles.label} htmlFor="lastName">Last name</label>
              <input id="lastName" className={styles.input} value={lastName} onChange={(e) => setLastName(e.target.value)} required />
            </div>
          </div>
          <div className={styles.fieldGroup}>
            <label className={styles.label} htmlFor="phone">Phone number</label>
            <input id="phone" type="tel" className={styles.input} value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+923001234567" required />
          </div>
          <div className={styles.fieldGroup}>
            <label className={styles.label} htmlFor="email">Email address</label>
            <input id="email" type="email" className={styles.input} value={email} onChange={(e) => setEmail(e.target.value)} required />
            <p className={styles.hint}>If you change your email, we send a confirmation link to the new address. You keep signing in with the old one until you confirm.</p>
          </div>

          <p className={styles.sectionLabel}>Filer type</p>
          <div className={styles.fieldGroup}>
            <FilerTypeSelect value={filerTypes} onChange={setFilerTypes} />
          </div>

          <p className={styles.sectionLabel}>Verified identity</p>
          <div className={styles.readonly}>
            <div className={styles.readRow}><span>Full name on CNIC</span><span>{cnicName}</span></div>
            <div className={styles.readRow}><span>CNIC number</span><span>{cnicNumber}</span></div>
          </div>
          <p className={styles.hint}>These were verified when you signed up, so they cannot be edited here. Contact support if one is wrong.</p>

          <div className={styles.actions}>
            <button type="submit" className={styles.saveBtn} disabled={saving}>{saving ? 'Saving…' : 'Save changes'}</button>
            <Link href="/dashboard" className={styles.cancelLink}>Cancel</Link>
          </div>
        </form>
      </main>
    </div>
  );
}