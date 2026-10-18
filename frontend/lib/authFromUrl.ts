// FILE: frontend/lib/authFromUrl.ts | FINISH SIGN-IN FROM AN EMAIL LINK (confirmation or password reset)
// Supabase's email links come back in one of three shapes, depending on project settings:
//   #access_token=…&refresh_token=…   (implicit flow: supabase-js picks it up on its own)
//   ?code=…                           (PKCE flow)
//   ?token_hash=…&type=…              (custom email templates)
// or with ?error=… / #error=… when the link is expired or already used.
import type { EmailOtpType, Session } from '@supabase/supabase-js';
import { supabase } from '@/lib/supabaseClient';

export type LinkResult = { session: Session } | { error: string };

function linkError(): string | null {
  const q = new URLSearchParams(window.location.search);
  const h = new URLSearchParams(window.location.hash.replace(/^#/, ''));
  const desc = q.get('error_description') || h.get('error_description');
  const code = q.get('error_code') || h.get('error_code') || q.get('error') || h.get('error');
  if (!desc && !code) return null;
  const tag = code ? ` (Supabase: ${code})` : '';
  if (code === 'otp_expired') return `This link has expired or has already been used.${tag}`;
  return `${(desc ?? 'This link is not valid.').replace(/\+/g, ' ')}${tag}`;
}

// React runs effects twice in development; an email link must only be used once,
// so every caller on the same page load shares one attempt.
let attempt: { href: string; result: Promise<LinkResult> } | null = null;

export function sessionFromEmailLink(timeoutMs = 10000): Promise<LinkResult> {
  const href = window.location.href;
  if (attempt?.href !== href) attempt = { href, result: resolveLink(timeoutMs) };
  return attempt.result;
}

async function resolveLink(timeoutMs: number): Promise<LinkResult> {
  const err = linkError();
  if (err) {
    // The token may have been used by an earlier click that already signed this browser in.
    const { data } = await supabase.auth.getSession();
    return data.session ? { session: data.session } : { error: err };
  }

  const q = new URLSearchParams(window.location.search);
  const code = q.get('code');
  const tokenHash = q.get('token_hash');
  const type = q.get('type') as EmailOtpType | null;

  if (code) {
    const { data, error } = await supabase.auth.exchangeCodeForSession(code);
    if (error || !data.session) return { error: 'This link could not be used. Open it in the same browser you signed up in, or request a new one.' };
    return { session: data.session };
  }
  if (tokenHash && type) {
    const { data, error } = await supabase.auth.verifyOtp({ token_hash: tokenHash, type });
    if (error || !data.session) return { error: 'This link has expired or has already been used.' };
    return { session: data.session };
  }

  // Implicit flow: supabase-js reads the #access_token itself while it starts up.
  const { data } = await supabase.auth.getSession();
  if (data.session) return { session: data.session };

  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      sub.subscription.unsubscribe();
      resolve({ error: 'We could not sign you in from this link. It may have expired. Try logging in, or request a new link.' });
    }, timeoutMs);
    const { data: sub } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session) {
        clearTimeout(timer);
        sub.subscription.unsubscribe();
        resolve({ session });
      }
    });
  });
}

/** Remove tokens from the address bar so they are not left in history or shared by accident. */
export function clearAuthParamsFromUrl() {
  window.history.replaceState(null, '', window.location.pathname);
}
