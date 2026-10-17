// FILE: frontend/app/auth/signup/page.tsx | SIGNUP PAGE
'use client';

import { useState } from 'react';
import Tesseract from 'tesseract.js';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import PrivacyConsentModal from './PrivacyConsentModal';
import FilerTypeSelect, { FilerType } from '@/components/FilerTypeSelect';
import styles from '../auth.module.css';

const MAX_FILE_BYTES = 5 * 1024 * 1024; // 5MB

type CnicCheckStatus = 'idle' | 'checking' | 'match' | 'mismatch';

export default function SignupPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [infoMsg, setInfoMsg] = useState('');

  const [formData, setFormData] = useState({
    email: '', password: '', firstName: '', lastName: '',
    fullNameOnCnic: '', cnicNumber: '', phoneNumber: '',
  });
  const [filerTypes, setFilerTypes] = useState<FilerType[]>([]);

  const [cnicFile, setCnicFile] = useState<File | null>(null);
  const [cnicPreview, setCnicPreview] = useState<string | null>(null);
  const [cnicCheckStatus, setCnicCheckStatus] = useState<CnicCheckStatus>('idle');
  const [cnicMismatchAck, setCnicMismatchAck] = useState(false);

  const [showConsent, setShowConsent] = useState(false);
  const [hasAgreed, setHasAgreed] = useState(false);

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
  };

  function handleCnicFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      setError('CNIC photo is larger than 5MB. Please upload a smaller image.');
      return;
    }
    setCnicFile(file);
    setCnicPreview(URL.createObjectURL(file));
    setCnicCheckStatus('idle');
    setCnicMismatchAck(false);
    setError('');
  }

  async function handleVerifyCnic() {
    if (!cnicFile) return;
    setCnicCheckStatus('checking');
    setError('');
    try {
      const result = await Tesseract.recognize(cnicFile, 'eng');
      const ocrText = result.data.text.toUpperCase();

      const typedDigits = formData.cnicNumber.replace(/\D/g, '');
      const digitsMatch = typedDigits.length === 13 && ocrText.replace(/\D/g, '').includes(typedDigits);

      const nameTokens = formData.fullNameOnCnic.toUpperCase().split(/\s+/).filter((t) => t.length > 1);
      const hits = nameTokens.filter((t) => ocrText.includes(t));
      const nameLooksPresent = nameTokens.length > 0 && hits.length >= Math.ceil(nameTokens.length * 0.6);

      setCnicCheckStatus(digitsMatch && nameLooksPresent ? 'match' : 'mismatch');
    } catch (err) {
      console.error('CNIC verification failed:', err);
      setCnicCheckStatus('mismatch');
    }
  }

  async function performSignup() {
    setLoading(true);
    setError('');
    setInfoMsg('');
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
            filer_types: filerTypes,
            privacy_consented_at: new Date().toISOString(),
            cnic_photo_check_status: cnicCheckStatus,
          },
        },
      });
      if (error) throw error;

      if (data?.user && !data.session) {
        setInfoMsg('Check your email to confirm your account before signing in.');
      } else {
        router.push('/dashboard');
      }
    } catch (error: unknown) {
      setError(error instanceof Error ? error.message : 'Something went wrong. Please try again.');
    } finally {
      setLoading(false);
    }
  }

  function handleFormSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');

    if (filerTypes.length === 0) {
      setError('Select at least one filer type.');
      return;
    }
    if (cnicCheckStatus === 'idle' || cnicCheckStatus === 'checking') {
      setError('Please verify your CNIC photo against your details before continuing.');
      return;
    }
    if (cnicCheckStatus === 'mismatch' && !cnicMismatchAck) {
      setError(
        'We could not confirm your CNIC photo matches the details you entered. Please double-check your name and CNIC number, or confirm below that they are correct.'
      );
      return;
    }
    if (!hasAgreed) {
      setShowConsent(true);
      return;
    }
    performSignup();
  }

  function handleAgreeAndContinue() {
    setHasAgreed(true);
    setShowConsent(false);
    performSignup();
  }

  return (
    <div className={styles.page}>
      <aside className={styles.side}>
        <Link href="/" className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={36} height={36} />
          SAHARA
        </Link>
        <div className={styles.sideText}>
          <h2>Start a return that checks itself.</h2>
          <p>Tell us how you earn. You can pick more than one, for example a job and freelance work.</p>
        </div>
        <span className={styles.sideNote}>Your CNIC photo is checked in your browser and never uploaded.</span>
      </aside>

      <main className={styles.main}>
        <div className={styles.form}>
          <h1 className={styles.heading}>Create account</h1>
          <p className={styles.subheading}>Fill in your details to get started</p>

          {error && <div className={styles.error} role="alert">{error}</div>}
          {infoMsg && <div className={styles.info}>{infoMsg}</div>}

          <form onSubmit={handleFormSubmit}>
            <p className={styles.sectionLabel}>Account</p>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="email">Email address</label>
              <input id="email" type="email" name="email" value={formData.email} onChange={handleChange}
                required autoComplete="email" placeholder="you@example.com" className={styles.input} />
            </div>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="password">Password</label>
              <input id="password" type="password" name="password" value={formData.password} onChange={handleChange}
                required autoComplete="new-password" className={styles.input} />
            </div>

            <p className={styles.sectionLabel}>Personal details</p>
            <div className={styles.row}>
              <div>
                <label className={styles.label} htmlFor="firstName">First name</label>
                <input id="firstName" type="text" name="firstName" value={formData.firstName} onChange={handleChange}
                  required placeholder="Ali" className={styles.input} />
              </div>
              <div>
                <label className={styles.label} htmlFor="lastName">Last name</label>
                <input id="lastName" type="text" name="lastName" value={formData.lastName} onChange={handleChange}
                  required placeholder="Khan" className={styles.input} />
              </div>
            </div>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="phoneNumber">Phone number</label>
              <input id="phoneNumber" type="tel" name="phoneNumber" value={formData.phoneNumber} onChange={handleChange}
                required placeholder="+92xxxxxxxxxx" className={styles.input} />
            </div>

            <p className={styles.sectionLabel}>Filer type</p>
            <div className={styles.fieldGroup}>
              <FilerTypeSelect value={filerTypes} onChange={setFilerTypes} />
            </div>

            <p className={styles.sectionLabel}>Identity verification</p>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="fullNameOnCnic">Full name on CNIC</label>
              <input id="fullNameOnCnic" type="text" name="fullNameOnCnic" value={formData.fullNameOnCnic}
                onChange={handleChange} required placeholder="As printed on your CNIC" className={styles.input} />
            </div>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="cnicNumber">CNIC number</label>
              <input id="cnicNumber" type="text" name="cnicNumber" value={formData.cnicNumber}
                onChange={handleChange} required placeholder="xxxxx-xxxxxxx-x" className={styles.input} />
              <p className={styles.hint}>Format: 42101-1234567-8</p>
            </div>
            <div className={styles.fieldGroup}>
              <label className={styles.label} htmlFor="cnicPhoto">CNIC photo</label>
              <input id="cnicPhoto" type="file" accept="image/*" required onChange={handleCnicFileChange}
                className={styles.fileInput} />
              <p className={styles.hint}>
                Checked locally in your browser against the name and CNIC number above. The photo itself is never uploaded or stored.
              </p>

              {cnicPreview && (
                <div className={styles.cnicPreviewRow}>
                  {/* Local blob preview; next/image cannot optimise it. */}
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={cnicPreview} alt="CNIC preview" className={styles.cnicPreviewImg} />
                  <button type="button" className={styles.verifyBtn} onClick={handleVerifyCnic}
                    disabled={cnicCheckStatus === 'checking'}>
                    {cnicCheckStatus === 'checking' ? 'Checking…' : 'Verify against details'}
                  </button>
                </div>
              )}

              {cnicCheckStatus === 'match' && <p className={styles.matchOk}>Matches the details you entered.</p>}

              {cnicCheckStatus === 'mismatch' && (
                <div className={styles.mismatchBox}>
                  <p className={styles.mismatchText}>
                    This is a best-effort check and can be wrong. Please double-check your details above,
                    or confirm below if you are sure they are correct.
                  </p>
                  <label className={styles.ackRow}>
                    <input type="checkbox" checked={cnicMismatchAck} onChange={(e) => setCnicMismatchAck(e.target.checked)} />
                    <span>My details above are correct as entered.</span>
                  </label>
                </div>
              )}
            </div>

            <button type="submit" disabled={loading} className={styles.submitBtn}>
              {loading ? 'Creating account…' : 'Create account'}
            </button>
            <p className={styles.legalNote}>
              By creating an account, you agree to our <Link href="/privacy">Privacy Policy</Link>.
            </p>
          </form>

          <p className={styles.footer}>
            Already have an account? <Link href="/auth/login">Log in</Link>
          </p>
        </div>
      </main>

      {showConsent && (
        <PrivacyConsentModal onAgree={handleAgreeAndContinue} onClose={() => setShowConsent(false)} />
      )}
    </div>
  );
}