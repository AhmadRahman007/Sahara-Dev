// FILE: frontend/lib/nextPath.ts | WHERE TO GO AFTER SIGNING IN
// Login can return the user to the dashboard page they were sent away from (?next=/dashboard/wealth). Only our own
// /dashboard pages are allowed, so a link can't send someone to another site after they sign in.

export function nextPath(): string {
  try {
    const next = new URLSearchParams(window.location.search).get('next') ?? '';
    if (/^\/dashboard(?:\/[A-Za-z0-9\-_/]*)?$/.test(next)) return next;
  } catch {
    // no window (server render): fall through
  }
  return '/dashboard';
}
