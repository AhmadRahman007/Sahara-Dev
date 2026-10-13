"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabaseClient";
import {
  TAX_YEAR_LABEL,
  visibleQuestions,
  outOfScopeReasons,
  isScreeningComplete,
  pruneAnswers,
  type Answer,
  type Answers,
  type QuestionId,
} from "@/lib/intake/config";
import { loadAnswers, saveAnswers } from "@/lib/intake/storage";
import styles from "./intake.module.css";

export default function IntakeScreeningPage() {
  const router = useRouter();
  const [userId, setUserId] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [loading, setLoading] = useState(true);
  const [saveError, setSaveError] = useState("");

  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getUser();
      if (!data.user) {
        router.push("/auth/login");
        return;
      }
      setUserId(data.user.id);
      try {
        setAnswers(await loadAnswers(data.user.id));
      } catch (err) {
        console.error("Could not load answers:", err);
      } finally {
        setLoading(false);
      }
    })();
  }, [router]);

  async function handleAnswer(id: QuestionId, value: Answer) {
    if (!userId) return;
    const next = pruneAnswers({ ...answers, [id]: value });
    setAnswers(next);
    setSaveError("");
    try {
      await saveAnswers(userId, next);
    } catch (err) {
      console.error("Could not save answer:", err);
      setSaveError("Your answer couldn't be saved. Please try again.");
    }
  }

  if (loading) {
    return <div className={styles.loading}>Loading</div>;
  }

  const questions = visibleQuestions(answers);
  const answeredCount = questions.filter((q) => answers[q.id] !== undefined).length;
  const reasons = outOfScopeReasons(answers);
  const complete = isScreeningComplete(answers);

  return (
    <div className={styles.page}>
      <div className={styles.topbar}>
        <span className={styles.topbarBrand}>SAHARA</span>
        <button className={styles.backBtn} onClick={() => router.push("/dashboard")}>
          ← Back to Dashboard
        </button>
      </div>

      <div className={styles.main}>
        <div className={styles.header}>
          <h1 className={styles.title}>About Your Year</h1>
          <p className={styles.subtitle}>{TAX_YEAR_LABEL.toUpperCase()}</p>
        </div>
        <p className={styles.intro}>
          A few yes/no questions decide exactly which documents and details we need from you.
          You can change any answer later.
        </p>
        <p className={styles.progressNote}>
          {answeredCount} OF {questions.length} ANSWERED
        </p>

        <ol className={styles.questionList}>
          {questions.map((q, i) => (
            <li key={q.id} className={styles.question}>
              <span className={styles.questionIdx}>{String(i + 1).padStart(2, "0")}</span>
              <div className={styles.questionBody}>
                <p className={styles.questionText}>{q.text}</p>
                {q.help && <p className={styles.questionHelp}>{q.help}</p>}
              </div>
              <div className={styles.answerGroup} role="group" aria-label={q.text}>
                {(["yes", "no"] as Answer[]).map((value) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={answers[q.id] === value}
                    className={`${styles.answerBtn} ${answers[q.id] === value ? styles.answerBtnActive : ""}`}
                    onClick={() => handleAnswer(q.id, value)}
                  >
                    {value === "yes" ? "Yes" : "No"}
                  </button>
                ))}
              </div>
            </li>
          ))}
        </ol>

        {saveError && <div className={styles.errorBanner}>{saveError}</div>}

        {reasons.length > 0 ? (
          <div className={styles.scopeNotice}>
            <p className={styles.scopeTitle}>SAHARA can&apos;t prepare this return yet</p>
            <ul className={styles.scopeList}>
              {reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
            <p className={styles.scopeHint}>
              For now, please use a tax adviser. If an answer was a mistake, change it above.
            </p>
          </div>
        ) : (
          <button
            className={styles.primaryBtn}
            disabled={!complete}
            onClick={() => router.push("/dashboard/intake/documents")}
          >
            {complete ? "Next" : "Answer All Questions to Continue"}
          </button>
        )}
      </div>
    </div>
  );
}
