// FILE: frontend/app/dashboard/layout.tsx | DASHBOARD LAYOUT: private pages (never indexed), wrapped in the signed-in shell
import type { Metadata } from 'next';
import Shell from './Shell';

export const metadata: Metadata = {
  title: { default: 'Dashboard', template: '%s · SAHARA' },
  robots: { index: false, follow: false, nocache: true },
};

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return <Shell>{children}</Shell>;
}
