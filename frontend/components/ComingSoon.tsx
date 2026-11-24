// FILE: frontend/components/ComingSoon.tsx | PLACEHOLDER FOR AN ASSISTANT THAT IS BEING REBUILT
import Link from 'next/link';
import styles from './ComingSoon.module.css';

export default function ComingSoon({ agent, title, text }: { agent: string; title: string; text: string }) {
  return (
    <main className={styles.wrap}>
      <span className={styles.who}>{agent}</span>
      <h1 className={styles.title}>{title}</h1>
      <p className={styles.text}>{text}</p>
      <Link href="/dashboard" className={styles.back}>← Back to your assistants</Link>
    </main>
  );
}
