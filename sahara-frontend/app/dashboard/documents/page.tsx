'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { getAllDocuments, deleteDocument, SavedDocument } from '@/lib/localDB';
import styles from './documents.module.css';

const CONFIRM_WINDOW_MS = 4000;

function formatPKR(value: string): string {
  const n = Number(value);
  if (!value || Number.isNaN(n)) return '—';
  return `PKR ${n.toLocaleString('en-PK')}`;
}

function formatDate(dateString: string): string {
  return new Date(dateString).toLocaleDateString('en-PK', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

export default function DocumentsPage() {
  const router = useRouter();
  const [docs, setDocs] = useState<SavedDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [pendingDeleteId, setPendingDeleteId] = useState<number | null>(null);
  const confirmTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    loadDocs();
    return () => {
      if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
    };
  }, []);

  async function loadDocs() {
    setLoading(true);
    try {
      const all = await getAllDocuments();
      setDocs(all);
    } catch (err) {
      console.error('Could not load documents:', err);
    } finally {
      setLoading(false);
    }
  }

  function handleRemoveClick(id: number | undefined) {
    if (id === undefined) return;

    if (pendingDeleteId === id) {
      // second click — actually delete
      if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
      setPendingDeleteId(null);
      deleteDocument(id)
        .then(() => setDocs((prev) => prev.filter((d) => d.id !== id)))
        .catch((err) => console.error('Delete failed:', err));
      return;
    }

    // first click — arm confirm state, auto-revert after a few seconds
    setPendingDeleteId(id);
    if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
    confirmTimeout.current = setTimeout(() => {
      setPendingDeleteId(null);
    }, CONFIRM_WINDOW_MS);
  }

  return (
    <div className={styles.page}>
      <div className={styles.topbar}>
        <span className={styles.topbarBrand}>SAHARA</span>
        <button className={styles.backBtn} onClick={() => router.push('/dashboard')}>
          ← Back to Dashboard
        </button>
      </div>

      <div className={styles.main}>
        <div className={styles.header}>
          <h1 className={styles.title}>Filed Documents</h1>
          <p className={styles.subtitle}>EVERY DOCUMENT YOU HAVE SAVED, STORED LOCALLY ON THIS DEVICE</p>
        </div>

        {loading ? (
          <div className={styles.emptyState}>Loading your documents</div>
        ) : docs.length === 0 ? (
          <div className={styles.emptyState}>
            No documents on file yet.
            <br />
            <button className={styles.uploadLink} onClick={() => router.push('/dashboard/upload')}>
              Upload your first salary slip
            </button>
          </div>
        ) : (
          <div className={styles.entryList}>
            {docs.map((doc) => {
              const pending = pendingDeleteId === doc.id;
              return (
                <div className={styles.entry} key={doc.id}>
                  <span className={styles.entryIdx} />
                  <div className={styles.entryMain}>
                    <p className={styles.entryName}>
                      {doc.month || 'Undated Slip'} — {doc.employeeName || 'Unnamed Employee'}
                    </p>
                    <p className={styles.entryMeta}>
                      {doc.fileName} · added {formatDate(doc.savedAt)}
                      {doc.employeeId ? ` · ID ${doc.employeeId}` : ''}
                    </p>
                  </div>
                  <span className={styles.entrySum}>{formatPKR(doc.salary)}</span>
                  <button
                    className={`${styles.removeBtn} ${pending ? styles.confirming : ''}`}
                    onClick={() => handleRemoveClick(doc.id)}
                  >
                    {pending ? 'Confirm' : 'Remove'}
                  </button>
                </div>
              );
            })}
          </div>
        )}

        <div className={styles.footNote}>
          {docs.length} document{docs.length !== 1 ? 's' : ''} on file
        </div>
      </div>
    </div>
  );
}