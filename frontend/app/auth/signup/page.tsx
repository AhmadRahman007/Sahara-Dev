// FILE: frontend/app/auth/signup/page.tsx | SIGNUP PAGE
'use client';

import { useState } from 'react';
import Tesseract from 'tesseract.js';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import PrivacyConsentModal from './PrivacyConsentModal';
import FilerTypeSelect, { FilerType } from '@/components/FilerTypeSelect';
import { checkCnic, typedCnicDigits } from '@/lib/cnicCheck';
import styles from '../auth.module.css';

const MAX_FILE_BYTES = 5 * 1024 * 1024; // 5MB

type CnicCheckStatus = 'idle' | 'checking' | 'match' | 'mismatch';

const CNIC_FIELDS = new Set(['fullNameOnCnic', 'cnicNumber']);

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
  const [cnicProblems, setCnicProblems] = useState<string[]>([]);

  const [showConsent, setShowConsent] = useState(false);
  const [hasAgreed, setHasAgreed] = useState(false);

  function resetCnicCheck() {
    setCnicCheckStatus('idle');
    setCnicProblems([]);
  }

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
    // A check only counts for the exact name and number it was run against.
    if (CNIC_FIELDS.has(e.target.name)) resetCnicCheck();
  };

  function handleCnicFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    resetCnicCheck();
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      setCnicFile(null);
      setCnicPreview(null);
      setError('CNIC photo is larger than 5MB. Please upload a smaller image.');
      return;
    }
    setCnicFile(file);
    setCnicPreview(URL.createObjectURL(file));
    setError('');
  }

  async function handleVerifyCnic() {
    if (!cnicFile) return;
    setError('');
    if (!typedCnicDigits(formData.cnicNumber)) {
      setError('Enter your CNIC number in the format 42101-1234567-8 before verifying.');
      return;
    }
    if (!formData.fullNameOnCnic.trim()) {
      setError('Enter your full name as printed on your CNIC before verifying.');
      return;
    }
    setCnicCheckStatus('checking');
    try {
      const result = await Tesseract.recognize(cnicFile, 'eng');
      const check = checkCnic(formData.cnicNumber, formData.fullNameOnCnic, result.data.text);

      const problems: string[] = [];
      if (!check.numberOk) {
        problems.push(
          check.numbersOnCard.length > 0
            ? `The CNIC number on this photo (${check.numbersOnCard.join(', ')}) does not match the number you entered.`
            : 'We could not read a CNIC number on this photo.'
        );
      }
      if (!check.nameOk) {
        problems.push('The name on this photo does not match the name you entered.');
      }
      setCnicProblems(problems);
      setCnicCheckStatus(check.ok ? 'match' : 'mismatch');
    } catch (err) {
      console.error('CNIC verification failed:', err);
      setCnicProblems(['We could not read this photo.']);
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
    if (cnicCheckStatus !== 'match') {
      setError('Your CNIC photo does not match the name and CNIC number you entered. You cannot sign up until they match.');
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
                <div className={styles.mismatchBox} role="alert">
                  {cnicProblems.map((p) => (
                    <p key={p} className={styles.mismatchText}>{p}</p>
                  ))}
                  <p className={styles.mismatchText}>
                    Fix your details above, or upload a clearer photo of the front of your CNIC, then verify again.
                  </p>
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