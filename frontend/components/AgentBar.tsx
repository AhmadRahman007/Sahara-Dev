// FILE: frontend/components/AgentBar.tsx | SHARED AGENT TITLE BAR (same on Sahara, Nisaab and Vakil)
import styles from './AgentBar.module.css';

export default function AgentBar({
  letter, name, role, leading, contained, children,
}: {
  letter: string; name: string; role: string; leading?: React.ReactNode; contained?: boolean; children?: React.ReactNode;
}) {
  return (
    <div className={`${styles.bar} ${contained ? styles.contained : ''}`}>
      {leading}
      <span className={styles.avatar} aria-hidden="true">{letter}</span>
      <div className={styles.who}>
        <p className={styles.name}>{name}</p>
        <p className={styles.role}>{role}</p>
      </div>
      <div className={styles.actions}>{children}</div>
    </div>
  );
}