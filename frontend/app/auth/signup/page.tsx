// FILE: frontend/app/auth/signup/page.tsx | SIGNUP PAGE
'use client';

import { useCallback, useState } from 'react';
import Tesseract from 'tesseract.js';
import { supabase } from '@/lib/supabaseClient';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import PrivacyConsentModal from './PrivacyConsentModal';
import Notice, { NoticeData } from '@/components/Notice';
import SignedInGate from '@/components/SignedInGate';
import { checkCnic, typedCnicDigits } from '@/lib/cnicCheck';
import { PASSWORD_RULES, passwordProblems, authCallbackUrl, friendlyAuthError } from '@/lib/authRules';
import styles from '../auth.module.css';

const MAX_FILE_BYTES = 5 * 1024 * 1024; // 5MB

type CnicCheckStatus = 'idle' | 'checking' | 'match' | 'mismatch';

const CNIC_FIELDS = new Set(['fullNameOnCnic', 'cnicNumber']);

const REQUIRED: [keyof FormState, string][] = [
  ['email', 'Email address'],
  ['password', 'Password'],
  ['confirmPassword', 'Confirm password'],
  ['firstName', 'First name'],
  ['lastName', 'Last name'],
  ['phoneNumber', 'Phone number'],
  ['fullNameOnCnic', 'Full name on CNIC'],
  ['cnicNumber', 'CNIC number'],
];

type FormState = {
  email: string; password: string; confirmPassword: string; firstName: string; lastName: string;
  fullNameOnCnic: string; cnicNumber: string; phoneNumber: string;
};

export default function SignupPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<NoticeData | null>(null);
  const closeNotice = useCallback(() => setNotice(null), []);
  const [sentTo, setSentTo] = useState<string | null>(null); // email we sent the confirmation link to
  const [resending, setResending] = useState(false);

  const [formData, setFormData] = useState<FormState>({
    email: '', password: '', confirmPassword: '', firstName: '', lastName: '',
    fullNameOnCnic: '', cnicNumber: '', phoneNumber: '',
  });
  const [isSalaried, setIsSalaried] = useState(false);

  const [cnicFile, setCnicFile] = useState<File | null>(null);
  const [cnicPreview, setCnicPreview] = useState<string | null>(null);
  const [cnicCheckStatus, setCnicCheckStatus] = useState<CnicCheckStatus>('idle');
  const [cnicProblems, setCnicProblems] = useState<string[]>([]);

  const [showConsent, setShowConsent] = useState(false);
  const [hasAgreed, setHasAgreed] = useState(false);

  const pwProblems = passwordProblems(formData.password);
  const pwTouched = formData.password.length > 0;
  const confirmTouched = formData.confirmPassword.length > 0;
  const passwordsMatch = formData.password === formData.confirmPassword;

  function fail(title: string, body?: React.ReactNode) {
    setNotice({ kind: 'error', title, body });
  }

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
      fail('Photo too large', 'Your CNIC photo is larger than 5 MB. Please upload a smaller image.');
      return;
    }
    setCnicFile(file);
    setCnicPreview(URL.createObjectURL(file));
    setNotice(null);
  }

  async function handleVerifyCnic() {
    if (!cnicFile) return;
    if (!typedCnicDigits(formData.cnicNumber)) {
      fail('Check your CNIC number', 'Enter it in the format 42101-1234567-8 before verifying.');
      return;
    }
    if (!formData.fullNameOnCnic.trim()) {
      fail('Name missing', 'Enter your full name exactly as printed on your CNIC before verifying.');
      return;
    }
    setNotice(null);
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
    setNotice(null);
    const email = formData.email.trim();
    try {
      const { data, error } = await supabase.auth.signUp({
        email,
        password: formData.password,
        options: {
          emailRedirectTo: authCallbackUrl(),
          data: {
            first_name: formData.firstName.trim(),
            last_name: formData.lastName.trim(),
            full_name_on_cnic: formData.fullNameOnCnic.trim(),
            cnic_number: formData.cnicNumber.trim(),
            phone_number: formData.phoneNumber.trim(),
            filer_types: ['salaried'],
            privacy_consented_at: new Date().toISOString(),
            cnic_photo_check_status: cnicCheckStatus,
          },
        },
      });
      if (error) throw error;

      // Supabase answers an already-registered email with a user that has no identities
      // (it does not say so outright, to avoid revealing which emails exist).
      if (data.user && (data.user.identities?.length ?? 0) === 0) {
        setNotice({
          kind: 'error',
          title: 'An account with this email already exists',
          body: 'You cannot create a second account with the same email. Log in instead.',
          action: { label: 'Go to log in', onClick: () => router.push('/auth/login') },
        });
        return;
      }

      if (data.session) {
        localStorage.setItem('sahara_session_started_at', Date.now().toString());
        router.replace('/dashboard');
        return;
      }

      setSentTo(email);
      setNotice({
        kind: 'info',
        title: 'Confirm your email to finish',
        body: <>We sent a confirmation link to <strong>{email}</strong>. Open it on this device and you will go straight to your dashboard.</>,
      });
    } catch (err: unknown) {
      const { title, body, accountExists } = friendlyAuthError(err);
      setNotice({
        kind: 'error',
        title,
        body,
        action: accountExists ? { label: 'Go to log in', onClick: () => router.push('/auth/login') } : undefined,
      });
    } finally {
      setLoading(false);
    }
  }

  async function handleResend() {
    if (!sentTo) return;
    setResending(true);
    const { error } = await supabase.auth.resend({ type: 'signup', email: sentTo, options: { emailRedirectTo: authCallbackUrl() } });
    setResending(false);
    if (error) {
      const { title, body } = friendlyAuthError(error);
      setNotice({ kind: 'error', title, body });
    } else {
      setNotice({ kind: 'success', title: 'Link sent again', body: `Check ${sentTo}, including the spam folder.`, autoCloseMs: 6000 });
    }
  }

  function handleFormSubmit(e: React.FormEvent) {
    e.preventDefault();

    const missing = REQUIRED.filter(([k]) => !formData[k].trim()).map(([, label]) => label);
    if (missing.length) {
      return fail('Some details are missing', `Please fill in: ${missing.join(', ')}.`);
    }
    if (pwProblems.length) {
      return fail('Password is too weak', `Your password needs ${pwProblems.join(', ')}.`);
    }
    if (!passwordsMatch) {
      return fail('Passwords do not match', 'The password and confirm password fields must be exactly the same.');
    }
    if (!isSalaried) {
      return fail('Confirm you are a salaried person', 'SAHARA currently files returns for salaried individuals only.');
    }
    if (!cnicFile) {
      return fail('CNIC photo missing', 'Upload a photo of the front of your CNIC and verify it.');
    }
    if (cnicCheckStatus === 'idle' || cnicCheckStatus === 'checking') {
      return fail('Verify your CNIC photo', 'Press "Verify against details" before creating your account.');
    }
    if (cnicCheckStatus !== 'match') {
      return fail('CNIC does not match', 'Your CNIC photo must match the name and CNIC number you entered before you can sign up.');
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
      <Notice notice={notice} onClose={closeNotice} />

      <aside className={styles.side}>
        <Link href="/" className={styles.brand}>
          <img src="/sahara-mark.svg" alt="" width={36} height={36} />
          SAHARA
        </Link>
        <div className={styles.sideText}>
          <h2>Start a return that checks itself.</h2>
          <p>SAHARA prepares income tax returns for salaried individuals in Pakistan.</p>
        </div>
        <span className={styles.sideNote}>Your CNIC photo is checked in your browser and never uploaded.</span>
      </aside>

      <main className={styles.main}>
        <div className={styles.form}>
          {sentTo ? (
            <div className={styles.sentPanel}>
              <span className={styles.sentMark} aria-hidden>✉</span>
              <h1 className={styles.heading}>Check your inbox</h1>
              <p className={styles.sentText}>
                We sent a confirmation link to <strong>{sentTo}</strong>. Click it and you will land
                directly in your dashboard. It can take a minute, and sometimes it lands in spam.
              </p>
              <button type="button" className={styles.submitBtn} onClick={handleResend} disabled={resending}>
                {resending ? 'Sending…' : 'Resend the link'}
              </button>
              <p className={styles.footer}>
                Wrong email?{' '}
                <button type="button" className={styles.linkBtn} onClick={() => { setSentTo(null); setNotice(null); }}>
                  Go back and change it
                </button>
              </p>
            </div>
          ) : (
            <SignedInGate>
              <h1 className={styles.heading}>Create account</h1>
              <p className={styles.subheading}>Fill in your details to get started</p>

              <form onSubmit={handleFormSubmit} noValidate>
                <p className={styles.sectionLabel}>Account</p>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="email">Email address</label>
                  <input id="email" type="email" name="email" value={formData.email} onChange={handleChange}
                    autoComplete="email" placeholder="you@example.com" className={styles.input} />
                </div>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="password">Password</label>
                  <input id="password" type="password" name="password" value={formData.password} onChange={handleChange}
                    autoComplete="new-password" className={styles.input}
                    aria-invalid={pwTouched && pwProblems.length > 0} aria-describedby="pwRules" />
                  <ul id="pwRules" className={styles.rules}>
                    {PASSWORD_RULES.map((r) => {
                      const ok = r.test(formData.password);
                      return (
                        <li key={r.id} className={ok ? styles.ruleOk : pwTouched ? styles.ruleBad : undefined}>
                          <span aria-hidden>{ok ? '✓' : '•'}</span> {r.label}
                        </li>
                      );
                    })}
                  </ul>
                </div>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="confirmPassword">Confirm password</label>
                  <input id="confirmPassword" type="password" name="confirmPassword" value={formData.confirmPassword}
                    onChange={handleChange} autoComplete="new-password"
                    className={`${styles.input} ${confirmTouched && !passwordsMatch ? styles.inputBad : ''}`}
                    aria-invalid={confirmTouched && !passwordsMatch} />
                  {confirmTouched && (
                    <p className={passwordsMatch ? styles.fieldOk : styles.fieldBad}>
                      {passwordsMatch ? '✓ Passwords match' : 'Passwords do not match'}
                    </p>
                  )}
                </div>

                <p className={styles.sectionLabel}>Personal details</p>
                <div className={styles.row}>
                  <div>
                    <label className={styles.label} htmlFor="firstName">First name</label>
                    <input id="firstName" type="text" name="firstName" value={formData.firstName} onChange={handleChange}
                      autoComplete="given-name" placeholder="Ali" className={styles.input} />
                  </div>
                  <div>
                    <label className={styles.label} htmlFor="lastName">Last name</label>
                    <input id="lastName" type="text" name="lastName" value={formData.lastName} onChange={handleChange}
                      autoComplete="family-name" placeholder="Khan" className={styles.input} />
                  </div>
                </div>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="phoneNumber">Phone number</label>
                  <input id="phoneNumber" type="tel" name="phoneNumber" value={formData.phoneNumber} onChange={handleChange}
                    autoComplete="tel" placeholder="+92xxxxxxxxxx" className={styles.input} />
                </div>

                <p className={styles.sectionLabel}>Filer type</p>
                <label className={`${styles.radioCard} ${isSalaried ? styles.radioCardOn : ''}`}>
                  <input type="radio" name="filerType" value="salaried" checked={isSalaried}
                    onChange={() => setIsSalaried(true)} />
                  <span>
                    <strong>I am a salaried person</strong>
                    <span className={styles.radioHint}>I earn a salary from an employer. SAHARA currently supports salaried filers only.</span>
                  </span>
                </label>

                <p className={styles.sectionLabel}>Identity verification</p>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="fullNameOnCnic">Full name on CNIC</label>
                  <input id="fullNameOnCnic" type="text" name="fullNameOnCnic" value={formData.fullNameOnCnic}
                    onChange={handleChange} placeholder="As printed on your CNIC" className={styles.input} />
                </div>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="cnicNumber">CNIC number</label>
                  <input id="cnicNumber" type="text" name="cnicNumber" value={formData.cnicNumber}
                    onChange={handleChange} placeholder="xxxxx-xxxxxxx-x" className={styles.input} />
                  <p className={styles.hint}>Format: 42101-1234567-8</p>
                </div>
                <div className={styles.fieldGroup}>
                  <label className={styles.label} htmlFor="cnicPhoto">CNIC photo</label>
                  <input id="cnicPhoto" type="file" accept="image/*" onChange={handleCnicFileChange}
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

                  {cnicCheckStatus === 'match' && <p className={styles.matchOk}>✓ Matches the details you entered.</p>}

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
            </SignedInGate>
          )}
        </div>
      </main>

      {showConsent && (
        <PrivacyConsentModal onAgree={handleAgreeAndContinue} onClose={() => setShowConsent(false)} />
      )}
    </div>
  );
}
