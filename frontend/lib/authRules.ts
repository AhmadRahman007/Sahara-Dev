// FILE: frontend/lib/authRules.ts | PASSWORD RULES, AUTH REDIRECT URL, FRIENDLY SUPABASE ERRORS

export const PASSWORD_RULES = [
  { id: 'length', label: 'At least 10 characters', need: 'at least 10 characters', test: (p: string) => p.length >= 10 },
  { id: 'number', label: 'At least 1 number', need: 'a number', test: (p: string) => /\d/.test(p) },
  { id: 'special', label: 'At least 1 special character (e.g. ! @ # $ %)', need: 'a special character', test: (p: string) => /[^A-Za-z0-9\s]/.test(p) },
];

/** What the password is still missing, e.g. ["a number", "a special character"]. Empty when valid. */
export function passwordProblems(password: string): string[] {
  return PASSWORD_RULES.filter((r) => !r.test(password)).map((r) => r.need);
}

/** Where the email confirmation link sends the user (must be allowed in Supabase → Auth → URL Configuration). */
export function authCallbackUrl(): string {
  return `${window.location.origin}/auth/callback`;
}

type Friendly = { title: string; body: string; accountExists?: boolean; notConfirmed?: boolean };

/** Turn a Supabase auth error into something a user can act on. */
export function friendlyAuthError(err: unknown): Friendly {
  const e = (err ?? {}) as { code?: string; status?: number; message?: string };
  const code = e.code ?? '';
  const msg = e.message ?? '';

  if (code === 'user_already_exists' || code === 'email_exists' || /already registered/i.test(msg)) {
    return { title: 'An account with this email already exists', body: 'You cannot create a second account with the same email. Log in instead.', accountExists: true };
  }
  if (code === 'email_not_confirmed' || /email not confirmed/i.test(msg)) {
    return { title: 'Your email is not confirmed yet', body: 'Open the confirmation link we emailed you, or send a new one.', notConfirmed: true };
  }
  if (code === 'invalid_credentials' || /invalid login credentials/i.test(msg)) {
    return { title: 'Wrong email or password', body: 'Check both and try again.' };
  }
  if (code === 'over_email_send_rate_limit' || code === 'over_request_rate_limit' || e.status === 429) {
    return { title: 'Too many attempts', body: 'Please wait a few minutes before trying again.' };
  }
  if (code === 'same_password') {
    return { title: 'Choose a different password', body: 'Your new password must be different from your old one.' };
  }
  if (code === 'weak_password') {
    return { title: 'Password is too weak', body: msg || 'Choose a stronger password.' };
  }
  if (code === 'email_address_invalid' || code === 'validation_failed') {
    return { title: 'Check your email address', body: msg || 'That email address is not valid.' };
  }
  return { title: 'Something went wrong', body: msg || 'Please try again.' };
}
