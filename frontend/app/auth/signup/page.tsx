'use client';

import { useState } from 'react';
import Tesseract from 'tesseract.js';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import PrivacyConsentModal from './PrivacyConsentModal';
import styles from './signup.module.css';

const MAX_FILE_BYTES = 5 * 1024 * 1024; // 5MB

type CnicCheckStatus = 'idle' | 'checking' | 'match' | 'mismatch';

export default function SignupPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [infoMsg, setInfoMsg] = useState('');

  const [formData, setFormData] = useState({
    email: '',
    password: '',
    firstName: '',
    lastName: '',
    fullNameOnCnic: '',
    cnicNumber: '',
    phoneNumber: '',
  });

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

      const nameTokens = formData.fullNameOnCnic
        .toUpperCase()
        .split(/\s+/)
        .filter((t) => t.length > 1);
      const hits = nameTokens.filter((t) => ocrText.includes(t));
      const nameLooksPresent =
        nameTokens.length > 0 && hits.length >= Math.ceil(nameTokens.length * 0.6);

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
      <div className={styles.card}>

        {/* Brand */}
        <div className={styles.brand}>
          <div className={styles.brandName}>SAHARA</div>
          <div className={styles.brandTagline}>Your Personal Tax Dossier</div>
        </div>

        <hr className={styles.divider} />

        <h1 className={styles.heading}>Open Your File</h1>
        <p className={styles.subheading}>Fill in your details to get started</p>

        {error && <div className={styles.error}>{error}</div>}
        {infoMsg && <div className={styles.info}>{infoMsg}</div>}

        <form onSubmit={handleFormSubmit}>

          {/* Account section */}
          <p className={styles.sectionLabel}>Account</p>

          <div className={styles.fieldGroup}>
            <label className={styles.label}>Email Address</label>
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
            <label className={styles.label}>CNIC Photo</label>
            <input
              type="file"
              accept="image/*"
              required
              onChange={handleCnicFileChange}
              className={styles.fileInput}
            />
            <p className={styles.hint}>
              Checked locally in your browser against the name and CNIC number above.
              The photo itself is never uploaded or stored.
            </p>

            {cnicPreview && (
              <div className={styles.cnicPreviewRow}>
                {/* A local preview of the chosen photo (blob URL); next/image can't optimise it. */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={cnicPreview} alt="CNIC preview" className={styles.cnicPreviewImg} />
                <button
                  type="button"
                  className={styles.verifyBtn}
                  onClick={handleVerifyCnic}
                  disabled={cnicCheckStatus === 'checking'}
                >
                  {cnicCheckStatus === 'checking' ? 'Checking…' : 'Verify Against Details'}
                </button>
              </div>
            )}

            {cnicCheckStatus === 'match' && (
              <p className={styles.matchOk}>Matches the details you entered.</p>
            )}

            {cnicCheckStatus === 'mismatch' && (
              <div className={styles.mismatchBox}>
                <p className={styles.mismatchText}>
                  This is a best-effort check and can be wrong — please double-check
                  your details above, or confirm below if you&apos;re sure they&apos;re correct.
                </p>
                <label className={styles.ackRow}>
                  <input
                    type="checkbox"
                    checked={cnicMismatchAck}
                    onChange={(e) => setCnicMismatchAck(e.target.checked)}
                  />
                  <span>My details above are correct as entered.</span>
                </label>
              </div>
            )}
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
            {loading ? 'Opening File…' : 'Create Account'}
          </button>

          <p className={styles.legalNote}>
            By creating an account, you agree to our{' '}
            <Link href="/privacy">Privacy Policy</Link>.
          </p>

        </form>

        <p className={styles.footer}>
          Already have an account?{' '}
          <Link href="/auth/login">Log in</Link>
        </p>

      </div>

      {showConsent && (
        <PrivacyConsentModal
          onAgree={handleAgreeAndContinue}
          onClose={() => setShowConsent(false)}
        />
      )}
    </div>
  );
}