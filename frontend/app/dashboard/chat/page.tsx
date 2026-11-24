"use client";

// The filing conversation. Every message goes to the backend's single endpoint (/api/message ->
// backend POST /message), where the father agent decides what to do with it: record an answer and
// ask the next question, answer from the tax law, open the board, check it, or calculate.
// The backend's conversation state and the board draft are kept with each conversation in the
// browser (IndexedDB) and the state is sent back with the next message.

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabaseClient";
import AgentBar from "@/components/AgentBar";
import {
  createConversation,
  saveMessage,
  getAllConversations,
  getMessages,
  deleteConversation,
  updateConversationBoard,
  updateConversationState,
  type Conversation,
  type Message,
} from "@/lib/chatDB";
import {
  MAX_MESSAGE_CHARS,
  type ConversationState,
  type Issue,
  type MessageRequest,
  type MessageResponse,
} from "@/lib/agent/types";
import Board from "./board/Board";
import { applyHandover, formToSend } from "./board/draft";
import { handoverFor } from "@/lib/wealth/store";
import type { Answers, Obj } from "./board/spec";
import { ConfirmCard, DraftCard, LawSources, QuestionCard, ReplyText, ResultCard, type FilingDraft } from "./Cards";
import styles from "./chat.module.css";

const CONFIRM_WINDOW_MS = 4000;
const SAVE_DELAY_MS = 600;
const BOARD_ID = "sahara-board";

function toMessage(convId: number, r: MessageResponse): Message {
  return {
    conversationId: convId,
    role: "assistant",
    content: r.reply,
    route: r.route,
    question: r.question,
    law: r.law,
    board: r.board,
    result: r.result,
    vakil: r.vakil ?? null,
    timestamp: new Date().toISOString(),
  };
}

function lastIndex<T>(list: T[], test: (x: T) => boolean): number {
  for (let i = list.length - 1; i >= 0; i--) if (test(list[i])) return i;
  return -1;
}

export default function ChatPage() {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentConvId, setCurrentConvId] = useState<number | null>(null);
  const [convState, setConvState] = useState<ConversationState>({});
  const [draft, setDraft] = useState<Obj>({});
  const [userId, setUserId] = useState<string | null>(null);
  const [johnNote, setJohnNote] = useState<string | undefined>(undefined);
  const [chat, setChat] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [pendingDeleteId, setPendingDeleteId] = useState<number | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const confirmTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saveTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const lastCount = useRef(0);

  // Sign-in check and past filings.
  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getUser();
      if (!data.user) {
        router.push("/auth/login");
        return;
      }
      setConversations(await getAllConversations(data.user.id));
      setUserId(data.user.id);
      setReady(true);
    })();
    return () => {
      if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
      if (saveTimeout.current) clearTimeout(saveTimeout.current);
    };
  }, [router]);

  useEffect(() => {
    if (currentConvId === null || !userId) return;
    let active = true;
    setChat([]);
    lastCount.current = 0;
    getMessages(currentConvId, userId).then((messages) => {
      if (active) setChat((current) => current.length && current.every((m) => m.conversationId === currentConvId) ? current : messages);
    });
    return () => { active = false; };
  }, [currentConvId, userId]);

  // Scroll only the chat pane, never the whole document or the dashboard header.
  useEffect(() => {
    const pane = scrollRef.current;
    if (!pane) return;
    const grew = chat.length > lastCount.current;
    lastCount.current = chat.length;
    const newest = chat[chat.length - 1];
    if (grew && !loading && newest?.route === "board" && newest.board) {
      const board = document.getElementById(BOARD_ID);
      if (board) pane.scrollTo({ top: pane.scrollTop + board.getBoundingClientRect().top - pane.getBoundingClientRect().top - 12, behavior: "auto" });
    } else if (grew || loading) {
      pane.scrollTo({ top: pane.scrollHeight, behavior: "auto" });
    }
  }, [chat, loading]);

  // Composer grows with its text.
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  function openConversation(conv: Conversation) {
    if (loading) return;
    setCurrentConvId(conv.id!);
    setConvState(conv.state ?? {});
    setDraft(conv.board ?? {});
    setSidebarOpen(false);
  }

  function newFiling() {
    if (loading) return;
    setCurrentConvId(null);
    setConvState({});
    setDraft({});
    setChat([]);
    lastCount.current = 0;
    setSidebarOpen(false);
    requestAnimationFrame(() => inputRef.current?.focus({ preventScroll: true }));
  }

  const changeDraft = useCallback(
    (next: Obj) => {
      setDraft(next);
      if (currentConvId === null || !userId) return;
      if (saveTimeout.current) clearTimeout(saveTimeout.current);
      const id = currentConvId;
      const owner = userId;
      saveTimeout.current = setTimeout(() => updateConversationBoard(id, next, owner), SAVE_DELAY_MS);
    },
    [currentConvId, userId]
  );

  // When the board is open, fill the wealth statement (and what Nisaab found) from a balanced
  // wealth statement the user chose to use. Only empty places are filled.
  const boardOpen = chat.some((m) => m.route === "board" && !!m.board);
  useEffect(() => {
    if (!boardOpen || !userId || currentConvId === null) return;
    let cancelled = false;
    handoverFor(userId).then((h) => {
      if (cancelled || !h) return;
      const answers = ((convState.form as Obj | undefined)?.answers as Answers) ?? {};
      setDraft((current) => {
        const next = applyHandover(current, h, answers);
        if (!next) return current;
        updateConversationBoard(currentConvId, next, userId);
        return next;
      });
      setJohnNote(
        `Your wealth statement, and the Zakat, donations and gifts Nisaab found, are filled in from your balanced wealth statement${h.savedAt ? ` (${new Date(h.savedAt).toLocaleDateString("en-PK")})` : ""}. Check them.`
      );
    });
    return () => {
      cancelled = true;
    };
  }, [boardOpen, userId, currentConvId, convState]);

  /** Send one message to the backend. Empty chat text starts (or resumes) the conversation. */
  async function send(request: Omit<MessageRequest, "state">, shown?: string) {
    if (loading) return;
    const text = (request.text ?? "").trim();
    if (text.length > MAX_MESSAGE_CHARS) return;

    if (!userId) return;
    let convId = currentConvId;
    let state = convState;
    if (convId === null) {
      const title = `Tax return 2026 · ${new Date().toLocaleDateString("en-PK", { day: "numeric", month: "short" })}`;
      convId = await createConversation(title, userId);
      state = {};
      setCurrentConvId(convId);
      setConversations(await getAllConversations(userId));
    }

    const userText = shown ?? text;
    if (userText) {
      const userMessage: Message = { conversationId: convId, role: "user", content: userText, timestamp: new Date().toISOString() };
      await saveMessage(userMessage, userId);
      setChat((prev) => [...prev, userMessage]);
    }
    setInput("");
    setLoading(true);
    // Preserve typing focus while waiting for the response.
    requestAnimationFrame(() => inputRef.current?.focus({ preventScroll: true }));

    let reply: Message;
    try {
      const res = await fetch("/api/message", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...request, text, state } satisfies MessageRequest),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Something went wrong. Please try again.");
      const response = data as MessageResponse;
      reply = toMessage(convId, response);
      setConvState(response.state);
      await updateConversationState(convId, response.state, userId);
    } catch (err) {
      reply = {
        conversationId: convId,
        role: "assistant",
        content: err instanceof Error ? err.message : "Something went wrong. Please try again.",
        isError: true,
        timestamp: new Date().toISOString(),
      };
    }

    await saveMessage(reply, userId);
    setChat((prev) => [...prev, reply]);
    setLoading(false);
  }

  const sendText = (t: string) => {
    if (t.trim()) send({ kind: "chat", text: t });
  };
  const checkBoard = () => send({ kind: "form", form: formToSend(draft, false) }, "Check my board");
  const confirmBoard = () => send({ kind: "form", form: formToSend(draft, true) }, "Confirm and calculate");
  const toBoard = () => {
    const pane = scrollRef.current;
    const board = document.getElementById(BOARD_ID);
    if (pane && board) pane.scrollTo({ top: pane.scrollTop + board.getBoundingClientRect().top - pane.getBoundingClientRect().top - 12, behavior: "smooth" });
  };

  function handleDeleteClick(id: number) {
    if (pendingDeleteId === id) {
      if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
      setPendingDeleteId(null);
      deleteConversation(id, userId ?? "").then(async () => {
        if (userId) setConversations(await getAllConversations(userId));
        if (currentConvId === id) newFiling();
      });
      return;
    }
    setPendingDeleteId(id);
    if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
    confirmTimeout.current = setTimeout(() => setPendingDeleteId(null), CONFIRM_WINDOW_MS);
  }

  if (!ready) {
    return (
      <div className={styles.page} aria-busy="true" aria-label="Loading Sahara conversation">
        <aside className={styles.sidebar} aria-hidden="true">
          <div className={styles.loadingBar} />
          <div className={styles.loadingBarShort} />
        </aside>
        <main className={styles.main}>
          <div className={styles.topbar}><span className={styles.topTitle}>Sahara</span></div>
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

  // ─────────── what the board shows ───────────
  const boardAt = lastIndex(chat, (m) => m.route === "board" && !!m.board);
  const lastFormReply = lastIndex(chat, (m) => m.route === "board" || m.route === "confirm" || m.route === "calculator");
  const boardMsg = boardAt >= 0 ? chat[boardAt] : null;
  const atBoard = lastFormReply === boardAt && boardMsg?.board;
  const checked = chat.some((m) => m.role === "user" && m.content === "Check my board");
  // Before the first check, the board shows its own progress, not the backend's list of everything missing.
  const missing: Issue[] = atBoard && checked ? boardMsg!.board!.missing ?? [] : [];
  const errors: Issue[] = atBoard ? boardMsg!.board!.errors ?? [] : [];
  const warnings: Issue[] = atBoard
    ? boardMsg!.board!.warnings ?? []
    : lastFormReply >= 0
      ? ((chat[lastFormReply].result?.warnings as Issue[]) ?? [])
      : [];
  const answers = ((convState.form as Obj | undefined)?.answers as Answers) ?? (boardMsg?.board?.answers as Answers) ?? {};
  const phase = convState.phase as string | undefined;

  const tooLong = input.length > MAX_MESSAGE_CHARS;
  const last = chat[chat.length - 1];
  const placeholder =
    phase === "board" || phase === "confirm"
      ? "Ask about anything on the board…"
      : phase === "calculated"
        ? "Ask about your result or the tax law…"
        : "Answer, or ask about this question…";

  return (
    <div className={styles.page}>
      {/* ── Filings ── */}
      <aside className={`${styles.sidebar} ${sidebarOpen ? styles.sidebarOpen : ""}`}>

        <button className={styles.newBtn} onClick={newFiling} disabled={loading}>
          New filing
        </button>
        <p className={styles.sideLabel}>Your filings</p>
        <div className={styles.convList}>
          {conversations.length === 0 && <p className={styles.sideEmpty}>Your filings will show here.</p>}
          {conversations.map((conv) => {
            const pending = pendingDeleteId === conv.id;
            return (
              <div key={conv.id} className={`${styles.convItem} ${currentConvId === conv.id ? styles.convItemOn : ""}`}>
                <button className={styles.convOpen} onClick={() => openConversation(conv)} disabled={loading}>
                  {conv.title}
                </button>
                <button
                  className={`${styles.deleteBtn} ${pending ? styles.deleteConfirm : ""}`}
                  onClick={() => handleDeleteClick(conv.id!)}
                  disabled={loading}
                  aria-label={pending ? "Confirm delete" : `Delete ${conv.title}`}
                >
                  {pending ? "Delete?" : "×"}
                </button>
              </div>
            );
          })}
        </div>
      </aside>
      {sidebarOpen && <button className={styles.scrim} aria-label="Close menu" onClick={() => setSidebarOpen(false)} />}

      {/* ── Conversation ── */}
      <main className={styles.main}>
        <AgentBar
  letter="S" name="Sahara" role="Filing assistant, tax return 2026"
  leading={
    <button className={styles.menuBtn} onClick={() => setSidebarOpen(true)} aria-label="Open filings">
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden><path d="M3 5h14M3 10h14M3 15h14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
    </button>
  }
>
  <span className={styles.topPhase}>
    {phase === "questions" || !phase ? "Questions" : phase === "board" ? "Board" : phase === "confirm" ? "Checking" : phase === "calculated" ? "Calculated" : "Ended"}
  </span>
</AgentBar>

        <div className={styles.scroll} ref={scrollRef}>
          {chat.length === 0 && !loading ? (
            <div className={styles.welcome}>
              <h1 className={styles.welcomeTitle}>Let&apos;s file your 2026 tax return</h1>
              <p className={styles.welcomeText}>
                For salaried people in Pakistan, for July 2025 to June 2026. Your documents are read on this device and
                never uploaded.
              </p>
              <ol className={styles.steps}>
                <li>
                  <strong>A few yes / no questions</strong>
                  <span>So SAHARA knows what applies to you.</span>
                </li>
                <li>
                  <strong>Your board</strong>
                  <span>The documents and figures your return needs, and nothing else.</span>
                </li>
                <li>
                  <strong>Check and calculate</strong>
                  <span>Confirm a summary, then see your refund or what&apos;s left to pay.</span>
                </li>
              </ol>
              <button className={styles.startBtn} onClick={() => send({ kind: "chat", text: "" })}>
                Start filing
              </button>
              <p className={styles.welcomeFoot}>
                Not sure what a question means? Ask Sahara right there. For any other tax-law question, there&apos;s Vakil, SAHARA&apos;s
                tax-law assistant.
              </p>
            </div>
          ) : (
            <div className={styles.thread}>
              {chat.map((msg, idx) => {
                const isLast = idx === chat.length - 1;
                if (msg.role === "user") {
                  return (
                    <div key={msg.id ?? idx} className={styles.userRow}>
                      <div className={styles.userBubble}>{msg.content}</div>
                    </div>
                  );
                }
                return (
                  <div key={msg.id ?? idx} className={`${styles.botRow} ${idx === boardAt ? styles.botRowWide : ""}`}>
                    <span className={styles.avatar} aria-hidden>
                      S
                    </span>
                    <div className={styles.botBody}>
                      {msg.isError ? (
                        <p className={styles.errorText}>{msg.content}</p>
                      ) : (
                        <>
                          <ReplyText text={msg.content} />
                          {msg.law && <LawSources citations={msg.law.citations ?? []} agent={msg.law.agent?.title} />}
                          {msg.vakil?.question && (
                            <a
                              className={styles.askVakil}
                              href={`/dashboard/vakil?q=${encodeURIComponent(msg.vakil.question)}`}
                              target="_blank"
                              rel="noopener"
                            >
                              Ask Vakil: “{msg.vakil.question}” ↗
                            </a>
                          )}
                          {msg.route === "handoff" && (
                            <p className={styles.handoff}>SAHARA covers resident salaried people for now. Your answers stay saved here.</p>
                          )}
                          {msg.route === "confirm" && msg.result && (
                            <ConfirmCard result={msg.result} active={isLast} busy={loading} onConfirm={confirmBoard} onEdit={toBoard} />
                          )}
                          {msg.route === "calculator" && msg.result && <ResultCard result={msg.result} onEdit={isLast ? toBoard : undefined} />}
                          {msg.route === "calculator" && msg.result?.draft ? <DraftCard draft={msg.result.draft as FilingDraft} /> : null}
                          {idx === boardAt && (
                            <div id={BOARD_ID} className={styles.boardWrap}>
                              <Board
                                answers={answers}
                                draft={draft}
                                onDraft={changeDraft}
                                missing={missing}
                                errors={errors}
                                warnings={warnings}
                                checked={checked}
                                busy={loading}
                                onCheck={checkBoard}
                                notice={johnNote}
                              />
                            </div>
                          )}
                          {msg.route === "board" && idx !== boardAt && <p className={styles.pastQuestion}>Board updated below.</p>}
                          {msg.question && (
                            <QuestionCard question={msg.question} active={isLast && !loading} onAnswer={(a) => sendText(a)} />
                          )}
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
              {loading && (
                <div className={styles.botRow}>
                  <span className={styles.avatar} aria-hidden>
                    S
                  </span>
                  <span className={styles.dots} aria-label="SAHARA is replying">
                    <i />
                    <i />
                    <i />
                  </span>
                </div>
              )}
              {last?.isError && !loading && (
                <button className={styles.retryBtn} onClick={() => send({ kind: "chat", text: "" })}>
                  Try again
                </button>
              )}
              <div ref={endRef} />
            </div>
          )}
        </div>

        <form
          className={styles.composer}
          onSubmit={(e) => {
            e.preventDefault();
            sendText(input);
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
                  sendText(input);
                }
              }}
              placeholder={placeholder}
              aria-label="Message SAHARA"
              rows={1}
              disabled={phase === "done"}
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
              : "SAHARA explains the law and does the arithmetic. Check your return before you file it on IRIS."}
          </p>
        </form>
      </main>
    </div>
  );
}
