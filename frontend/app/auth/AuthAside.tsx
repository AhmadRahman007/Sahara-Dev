// FILE: frontend/app/auth/AuthAside.tsx | THE LEDGER-GREEN PANEL BESIDE THE SIGN-IN FORMS (brand, one line, a note)
import Link from 'next/link';
import { Guilloche } from '@/components/ui';
import styles from './auth.module.css';

export default function AuthAside({ title, text, note }: { title: string; text: string; note: string }) {
  return (
    <aside className={styles.side}>
      <Guilloche className={styles.guil} />
      <Link href="/" className={styles.brand} aria-label="SAHARA home"><span className={styles.mark} aria-hidden>S</span>SAHARA</Link>
      <div className={styles.sideText}>
        <h2>{title}</h2>
        <p>{text}</p>
      </div>
      <span className={styles.sideNote}>{note}</span>
    </aside>
  );
}
