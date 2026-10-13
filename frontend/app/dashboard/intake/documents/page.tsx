"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabaseClient";
import {
  TAX_YEAR_LABEL,
  buildChecklist,
  isScreeningComplete,
  outOfScopeReasons,
} from "@/lib/intake/config";
import { loadIntake, saveIntake, type IntakeRecord, type Row, type UploadEntry } from "@/lib/intake/storage";
import { itemStatus, rowsFor } from "@/lib/intake/progress";
import UploadCard from "./UploadCard";
import FieldCard from "./FieldCard";
import intake from "../intake.module.css";
import styles from "./documents.module.css";

export default function IntakeDocumentsPage() {
  const router = useRouter();
  const [record, setRecord] = useState<IntakeRecord | null>(null);
  const [saveError, setSaveError] = useState("");
  const recordRef = useRef<IntakeRecord | null>(null);
  const saveQueue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getUser();
      if (!data.user) {
        router.push("/auth/login");
        return;
      }
      try {
        const saved = await loadIntake(data.user.id);
        // This page only makes sense once screening is finished and in scope.
        if (!isScreeningComplete(saved.answers) || outOfScopeReasons(saved.answers).length > 0) {
          router.replace("/dashboard/intake");
          return;
        }

        // Fill name and CNIC from the signup profile the first time.
        if (!saved.values.identity) {
          const { data: profile } = await supabase
            .from("profiles")
            .select("full_name_on_cnic, cnic_number")
            .eq("id", data.user.id)
            .single();
          if (profile) {
            saved.values.identity = [{ name: profile.full_name_on_cnic ?? "", cnic: profile.cnic_number ?? "" }];
          }
        }

        recordRef.current = saved;
        setRecord(saved);
      } catch (err) {
        console.error("Could not load your filing:", err);
        router.replace("/dashboard/intake");
      }
    })();
  }, [router]);

  /** Apply a change, show it at once, and save it in order. */
  function update(change: (prev: IntakeRecord) => IntakeRecord) {
    const prev = recordRef.current;
    if (!prev) return;
    const next = change(prev);
    recordRef.current = next;
    setRecord(next);
    saveQueue.current = saveQueue.current
      .then(() => saveIntake(next))
      .then(() => setSaveError(""))
      .catch((err) => {
        console.error("Could not save:", err);
        setSaveError("Your last change couldn't be saved. Please try again.");
      });
  }

  const setRows = (itemId: string, rows: Row[]) =>
    update((r) => ({ ...r, values: { ...r.values, [itemId]: rows } }));

  const addUpload = (itemId: string, entry: UploadEntry) =>
    update((r) => ({ ...r, uploads: { ...r.uploads, [itemId]: [...(r.uploads[itemId] ?? []), entry] } }));

  const updateUpload = (itemId: string, id: string, patch: Partial<UploadEntry>) =>
    update((r) => ({
      ...r,
      uploads: {
        ...r.uploads,
        [itemId]: (r.uploads[itemId] ?? []).map((e) => (e.id === id ? { ...e, ...patch } : e)),
      },
    }));

  const removeUpload = (itemId: string, id: string) =>
    update((r) => ({
      ...r,
      uploads: { ...r.uploads, [itemId]: (r.uploads[itemId] ?? []).filter((e) => e.id !== id) },
    }));

  if (!record) {
    return <div className={intake.loading}>Loading</div>;
  }

  const groups = buildChecklist(record.answers);
  const allItems = groups.flatMap((g) => g.items);
  const statuses = new Map(allItems.map((item) => [item.id, itemStatus(item, record)]));
  const doneCount = allItems.filter((item) => statuses.get(item.id) === "done").length;
  const allDone = doneCount === allItems.length;
  const percent = Math.round((doneCount / allItems.length) * 100);
  const profileCnic = record.values.identity?.[0]?.cnic;

  return (
    <div className={intake.page}>
      <div className={intake.topbar}>
        <span className={intake.topbarBrand}>SAHARA</span>
        <button className={intake.backBtn} onClick={() => router.push("/dashboard")}>
          ← Back to Dashboard
        </button>
      </div>

      <div className={intake.main}>
        <div className={intake.header}>
          <h1 className={intake.title}>Documents and Details</h1>
          <p className={intake.subtitle}>{TAX_YEAR_LABEL.toUpperCase()}</p>
        </div>
        <p className={intake.intro}>
          Upload each document and fill in each set of details. After an upload, check the figures we read
          before confirming them. Everything is saved as you go, so you can come back later.
        </p>
        <button className={intake.linkBtn} onClick={() => router.push("/dashboard/intake")}>
          ← Change my answers
        </button>

        <div className={styles.progress}>
          <div className={styles.progressRow}>
            <span>
              {doneCount} OF {allItems.length} COMPLETE
            </span>
            <span>{percent}%</span>
          </div>
          <div className={styles.progressTrack}>
            <div className={styles.progressFill} style={{ width: `${percent}%` }} />
          </div>
        </div>

        {saveError && <div className={styles.error}>{saveError}</div>}

        {groups.map(({ section, items }) => (
          <section key={section.id} className={styles.section}>
            <div className={intake.sectionHead}>
              <h2 className={intake.sectionTitle}>{section.title}</h2>
              <p className={intake.sectionDesc}>{section.description}</p>
            </div>
            {items.map((item) =>
              item.kind === "upload" ? (
                <UploadCard
                  key={item.id}
                  item={item}
                  entries={record.uploads[item.id] ?? []}
                  status={statuses.get(item.id) ?? "missing"}
                  context={{ cnic: profileCnic }}
                  onAdd={(entry) => addUpload(item.id, entry)}
                  onUpdate={(id, patch) => updateUpload(item.id, id, patch)}
                  onRemove={(id) => removeUpload(item.id, id)}
                />
              ) : (
                <FieldCard
                  key={item.id}
                  item={item}
                  rows={rowsFor(item, record)}
                  status={statuses.get(item.id) ?? "missing"}
                  onChange={(rows) => setRows(item.id, rows)}
                />
              )
            )}
          </section>
        ))}

        <div className={styles.startPanel}>
          {record.startedAt ? (
            <p className={styles.startedNote}>
              Started on{" "}
              {new Date(record.startedAt).toLocaleString("en-PK", { dateStyle: "medium", timeStyle: "short" })}.
              You can now ask SAHARA questions about your return.
            </p>
          ) : (
            <p className={styles.startHint}>
              {allDone
                ? "Everything is in. Start preparing your return."
                : `Still to finish: ${allItems
                    .filter((item) => statuses.get(item.id) !== "done")
                    .map((item) => item.label)
                    .join(", ")}.`}
            </p>
          )}
          <button
            className={intake.primaryBtn}
            disabled={!allDone}
            onClick={() => {
              if (!record.startedAt) update((r) => ({ ...r, startedAt: new Date().toISOString() }));
              router.push("/dashboard/chat");
            }}
          >
            {record.startedAt ? "Ask SAHARA" : "Start"}
          </button>
        </div>
      </div>
    </div>
  );
}
