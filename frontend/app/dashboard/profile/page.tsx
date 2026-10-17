// FILE: frontend/app/dashboard/profile/page.tsx | EDIT PROFILE PAGE
'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { supabase } from '@/lib/supabaseClient';
import FilerTypeSelect, { FilerType } from '@/components/FilerTypeSelect';
import dash from '../dashboard.module.css';
import form from '../../auth/auth.module.css';
import own from './profile.module.css';

type Note = { kind: 'ok' | 'err'; text: string } | null;

const PHONE_OK = /^\+?[0-9]{10,14}$/;

export default function ProfilePage() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [userId, setUserId] = useState('');
  const [currentEmail, setCurrentEmail] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [phone, setPhone] = useState('');
  const [filerTypes, setFilerTypes] = useState<FilerType[]>([]);
  const [cnicName, setCnicName] = useState('');
  const [cnicNumber, setCnicNumber] = useState('');
  const [busy, setBusy] = useState<'details' | 'email' | null>(null);
  const [detailsNote, setDetailsNote] = useState<Note>(null);
  const [emailNote, setEmailNote] = useState<Note>(null);

  useEffect(() => {
    (async () => {
      const { data: { user } } = await supabase.auth.getUser();
      if (!user) {
        router.push('/auth/login');
        return;
      }
      setUserId(user.id);
      setCurrentEmail(user.email ?? '');
      const types = user.user_metadata?.filer_types;
      if (Array.isArray(types)) setFilerTypes(types as FilerType[]);

      const { data: p } = await supabase.from('profiles').select('*').eq('id', user.id).single();
      if (p) {
        setFirstName(p.first_name ?? '');
        setLastName(p.last_name ?? '');
        setPhone(p.phone_number ?? '');
        setCnicName(p.full_name_on_cnic ?? '');
        setCnicNumber(p.cnic_number ?? '');
      }
      setLoading(false);
    })();
  }, [router]);

  async function saveDetails(e: React.FormEvent) {
    e.preventDefault();
    setDetailsNote(null);
    const cleanPhone = phone.replace(/[\s-]/g, '');
    if (!firstName.trim() || !lastName.trim()) return setDetailsNote({ kind: 'err', text: 'First and last name are required.' });
    if (!PHONE_OK.test(cleanPhone)) return setDetailsNote({ kind: 'err', text: 'Enter a valid phone number, for example +923001234567.' });
    if (filerTypes.length === 0) return setDetailsNote({ kind: 'err', text: 'Select at least one filer type.' });

    setBusy('details');
    try {
      const { error: dbErr } = await supabase
        .from('profiles')
        .update({ first_name: firstName.trim(), last_name: lastName.trim(), phone_number: cleanPhone })
        .eq('id', userId);
      if (dbErr) throw dbErr;

      const { error: authErr } = await supabase.auth.updateUser({
        data: { first_name: firstName.trim(), last_name: lastName.trim(), phone_number: cleanPhone, filer_types: filerTypes },
      });
      if (authErr) throw authErr;

      setPhone(cleanPhone);
      setDetailsNote({ kind: 'ok', text: 'Your details were saved.' });
    } catch (err) {
      setDetailsNote({ kind: 'err', text: err instanceof Error ? err.message : 'Could not save. Please try again.' });
    } finally {
      setBusy(null);
    }
  }

  async function saveEmail(e: React.FormEvent) {
    e.preventDefault();
    setEmailNote(null);
    const next = newEmail.trim();
    if (!next || next.toLowerCase() === currentEmail.toLowerCase()) {
      return setEmailNote({ kind: 'err', text: 'Enter a different email address.' });
    }
    setBusy('email');
    try {
      const { error } = await supabase.auth.updateUser({ email: next });
      if (error) throw error;
      setEmailNote({
        kind: 'ok',
        text: `We sent a confirmation link to ${next}. Your email changes after you open it. You may also be asked to confirm from your current address.`,
      });
      setNewEmail('');
    } catch (err) {
      setEmailNote({ kind: 'err', text: err instanceof Error ? err.message : 'Could not change email. Please try again.' });
    } finally {
      setBusy(null);
    }
  }

  const topbar = (
    <header className={dash.topbar}>
      <Link href="/dashboard" className={dash.brand} aria-label="Back to dashboard">
        <img src="/sahara-mark.svg" alt="" width={32} height={32} />
        SAHARA
      </Link>
      <Link href="/dashboard" className={dash.logoutBtn}>Dashboard</Link>
    </header>
  );

  if (loading) {
    return (
      <div className={dash.page} aria-busy="true" aria-label="Loading your profile">
        {topbar}
        <div className={dash.main}>
          <div className={`${dash.skel} ${dash.skelTitle}`} />
          <div className={`${dash.skel} ${dash.skelLine}`} />
          <div className={`${dash.skel} ${dash.skelBlock}`} />
        </div>
      </div>
    );
  }

  return (
    <div className={dash.page}>
      {topbar}
      <main className={dash.main}>
        <div className={dash.greeting}>
          <h1 className={dash.greetingTitle}>Edit profile</h1>
          <p className={dash.greetingSubtitle}>Update your contact details and filer type</p>
        </div>

        <section className={`${dash.card} ${own.gap}`}>
          <p className={dash.sectionTitle}>Your details</p>
          <p className={dash.sectionSubtitle}>These are used across Sahara.</p>
          {detailsNote && <div className={detailsNote.kind === 'ok' ? form.info : form.error} role="status">{detailsNote.text}</div>}
          <form onSubmit={saveDetails} className={own.form}>
            <div className={form.row}>
              <div>
                <label className={form.label} htmlFor="fn">First name</label>
                <input id="fn" className={form.input} value={firstName} onChange={(e) => setFirstName(e.target.value)} required />
              </div>
              <div>
                <label className={form.label} htmlFor="ln">Last name</label>
                <input id="ln" className={form.input} value={lastName} onChange={(e) => setLastName(e.target.value)} required />
              </div>
            </div>
            <div className={form.fieldGroup}>
              <label className={form.label} htmlFor="ph">Phone number</label>
              <input id="ph" type="tel" className={form.input} value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+92xxxxxxxxxx" required />
            </div>
            <div className={form.fieldGroup}>
              <FilerTypeSelect value={filerTypes} onChange={setFilerTypes} />
            </div>
            <button type="submit" className={form.submitBtn} disabled={busy !== null}>
              {busy === 'details' ? 'Saving…' : 'Save details'}
            </button>
          </form>
        </section>

        <section className={`${dash.card} ${own.gap}`}>
          <p className={dash.sectionTitle}>Email address</p>
          <p className={dash.sectionSubtitle}>Current email: {currentEmail}</p>
          {emailNote && <div className={emailNote.kind === 'ok' ? form.info : form.error} role="status">{emailNote.text}</div>}
          <form onSubmit={saveEmail} className={own.form}>
            <div className={form.fieldGroup}>
              <label className={form.label} htmlFor="em">New email address</label>
              <input id="em" type="email" className={form.input} value={newEmail} onChange={(e) => setNewEmail(e.target.value)} autoComplete="email" required />
              <p className={form.hint}>Your email only changes after you confirm it from the link we send.</p>
            </div>
            <button type="submit" className={form.submitBtn} disabled={busy !== null}>
              {busy === 'email' ? 'Sending…' : 'Change email'}
            </button>
          </form>
        </section>

        <section className={dash.card}>
          <p className={dash.sectionTitle}>Identity</p>
          <p className={dash.sectionSubtitle}>Verified at signup, so it cannot be edited here.</p>
          <div className={dash.profileGrid}>
            <div className={dash.profileField}>
              <span className={dash.profileFieldLabel}>Full name on CNIC</span>
              <span className={dash.profileFieldValue}>{cnicName}</span>
            </div>
            <div className={dash.profileField}>
              <span className={dash.profileFieldLabel}>CNIC number</span>
              <span className={dash.profileFieldValue}>{cnicNumber}</span>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}