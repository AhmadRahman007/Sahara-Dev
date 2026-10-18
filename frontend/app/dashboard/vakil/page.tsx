// FILE: frontend/app/dashboard/vakil/page.tsx | VAKIL PAGE (tax law assistant)
"use client";

// Vakil, SAHARA's tax-law assistant: ask anything about Pakistani income tax law, including your own scenarios.
// Every message goes to the backend's single endpoint (/api/message -> POST /message, kind = "vakil"): the
// orchestrator picks the law agent (salaried, business, freelancer or general), DRAG finds the sections, and the
// answer is written from them only. The conversation (the last few questions and answers) travels in `state`,
// so follow-ups like "and if I'm a non-filer?" work. The chat is kept in this browser only.
// Opened from the filing chat as /dashboard/vakil?q=<question>: that question is asked straight away.

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabaseClient";
import { MAX_MESSAGE_CHARS, type ConversationState, type LawResult, type MessageResponse } from "@/lib/agent/types";
import { LawSources, ReplyText } from "../chat/Cards";
import styles from "../chat/chat.module.css";
import own from "./vakil.module.css";

type VakilMessage = { role: "user" | "vakil"; text: string; law?: LawResult | null; isError?: boolean };
type Saved = { messages: VakilMessage[]; state: ConversationState };

const EXAMPLES = [
  "I sold a plot I bought in 2023. How much tax will I pay?",
  "YouTube ki earning pe tax lagta hai?",
  "Is my medical allowance taxable?",
  "What happens if I file my return late?",
];

function storageKey(userId: string) {
  return `sahara.vakil.${userId}`;
}

function load(userId: string): Saved {
  try {
    const raw = window.localStorage.getItem(storageKey(userId));
    if (raw) return JSON.parse(raw) as Saved;
  } catch {
    // storage blocked or damaged: start fresh
  }
  return { messages: [], state: {} };
}

function save(userId: string, saved: Saved) {
  try {
    window.localStorage.setItem(storageKey(userId), JSON.stringify(saved));
  } catch {
    // storage full or blocked: the chat still works, it just isn't kept
  }
}

export default function VakilPage() {
  const router = useRouter();
  const [userId, setUserId] = useState<string | null>(null);
  const [messages, setMessages] = useState<VakilMessage[]>([]);
  const [state, setState] = useState<ConversationState>({});
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const busy = useRef(false);

  useEffect(() => {
    const pane = scrollRef.current;
    if (pane) pane.scrollTo({ top: pane.scrollHeight, behavior: "auto" });
  }, [messages, loading]);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  function send(text: string) {
    if (userId) ask(userId, text, messages, state);
  }

  async function ask(uid: string, text: string, history: VakilMessage[], convState: ConversationState) {
    const t = text.trim();
    if (!t || busy.current || t.length > MAX_MESSAGE_CHARS) return;
    busy.current = true;
    const withUser = [...history, { role: "user" as const, text: t }];
    setMessages(withUser);
    setInput("");
    setLoading(true);
    requestAnimationFrame(() => inputRef.current?.focus({ preventScroll: true }));
    let reply: VakilMessage;
    let nextState = convState;
    try {
      const res = await fetch("/api/message", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: "vakil", text: t, state: convState }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Vakil couldn't answer right now. Please try again.");
      const r = data as MessageResponse;
      reply = { role: "vakil", text: r.reply, law: r.law };
      nextState = r.state;
    } catch (err) {
      reply = { role: "vakil", text: err instanceof Error ? err.message : "Please try again.", isError: true };
    }
    const all = [...withUser, reply];
    setMessages(all);
    setState(nextState);
    save(uid, { messages: all, state: nextState });
    setLoading(false);
    busy.current = false;
  }

  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getUser();
      if (!data.user) {
        router.push("/auth/login");
        return;
      }
      const saved = load(data.user.id);
      setMessages(saved.messages);
      setState(saved.state);
      setUserId(data.user.id);
      // Opened from the filing chat with a question: ask it straight away.
      const q = new URLSearchParams(window.location.search).get("q");
      if (q) {
        window.history.replaceState(null, "", "/dashboard/vakil");
        await ask(data.user.id, q, saved.messages, saved.state);
      }
    })();
  }, [router]);

  function newChat() {
    setMessages([]);
    setState({});
    if (userId) save(userId, { messages: [], state: {} });
  }

  if (!userId) {
    return (
      <div className={styles.page} aria-busy="true" aria-label="Loading Vakil conversation">
        
        <main className={styles.main}>
          <div className={styles.topbar}><span className={styles.topTitle}>Vakil · tax-law assistant</span></div>
          <div className={styles.scroll}>
            <div className={styles.loadingContent} role="status">
              <div className={styles.loadingBarShort} />
              <div className={styles.loadingBar} />
              <span className={styles.dots} aria-label="Loading"><i /><i /><i /></span>
            </div>
          </div>
          <div className={styles.composer} aria-hidden="true"><div className={styles.composerBox}><div className={styles.loadingComposer} /></div></div>
        </main>
      </div>
    );
  }

  const tooLong = input.length > MAX_MESSAGE_CHARS;

  return (
    <div className={styles.page}>
      <main className={styles.main}>
        <header className={styles.topbar}>
          <button className={own.back} onClick={() => router.push("/dashboard")} aria-label="Back to dashboard">
            ←
          </button>
          <span className={styles.topTitle}>Vakil · tax-law assistant</span>
          <button className={own.newChat} onClick={newChat} disabled={loading || messages.length === 0}>
            New chat
          </button>
        </header>

        <div className={styles.scroll} ref={scrollRef}>
          {messages.length === 0 && !loading ? (
            <div className={styles.welcome}>
              <h1 className={styles.welcomeTitle}>Ask Vakil about the tax law</h1>
              <p className={styles.welcomeText}>
                Anything about Pakistani income tax, including your own situation. Vakil answers from the Income Tax
                Ordinance and shows the sections it used. Follow-up questions are fine: it remembers the conversation.
              </p>
              <div className={own.examples}>
                {EXAMPLES.map((e) => (
                  <button key={e} className={own.example} onClick={() => send(e)}>
                    {e}
                  </button>
                ))}
              </div>
              <p className={styles.welcomeFoot}>
                Vakil explains the law; it doesn&apos;t file your return. For that, use Sahara on the dashboard.
              </p>
            </div>
          ) : (
            <div className={styles.thread}>
              {messages.map((m, i) =>
                m.role === "user" ? (
                  <div key={i} className={styles.userRow}>
                    <div className={styles.userBubble}>{m.text}</div>
                  </div>
                ) : (
                  <div key={i} className={styles.botRow}>
                    <span className={`${styles.avatar} ${own.avatar}`} aria-hidden>
                      V
                    </span>
                    <div className={styles.botBody}>
                      {m.isError ? (
                        <p className={styles.errorText}>{m.text}</p>
                      ) : (
                        <>
                          <ReplyText text={m.text} />
                          {m.law && <LawSources citations={m.law.citations ?? []} agent={m.law.agent?.title} />}
                        </>
                      )}
                    </div>
                  </div>
                )
              )}
              {loading && (
                <div className={styles.botRow}>
                  <span className={`${styles.avatar} ${own.avatar}`} aria-hidden>
                    V
                  </span>
                  <span className={styles.dots} aria-label="Vakil is looking it up">
                    <i />
                    <i />
                    <i />
                  </span>
                </div>
              )}
              <div ref={endRef} />
            </div>
          )}
        </div>

        <form
          className={styles.composer}
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
        >
          <div className={styles.composerBox}>
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  send(input);
                }
              }}
              placeholder="Ask about the tax law, in English or Roman Urdu…"
              aria-label="Message Vakil"
              rows={1}
            />
            <button type="submit" className={styles.sendBtn} disabled={loading || !input.trim() || tooLong} aria-label="Send">
              <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden>
                <path d="M9 14V4M4.5 8.5 9 4l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
          </div>
          <p className={`${styles.composerNote} ${tooLong ? styles.composerOver : ""}`}>
            {input.length > MAX_MESSAGE_CHARS - 200
              ? `${input.length} / ${MAX_MESSAGE_CHARS}`
              : "Vakil answers from the law's text, but it isn't a lawyer. For anything unusual, ask a tax adviser."}
          </p>
        </form>
      </main>
    </div>
  );
}
