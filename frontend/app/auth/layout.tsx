// FILE: frontend/app/auth/layout.tsx | SIGN-IN PAGES: never indexed (they hold one-time links and tokens)
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Sign in',
  robots: { index: false, follow: false, nocache: true },
};

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return children;
}
