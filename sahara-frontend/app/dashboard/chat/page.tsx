"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabaseClient";
import {
  createConversation,
  saveMessage,
  getAllConversations,
  getMessages,
  deleteConversation,
  type Conversation,
  type Message,
} from "@/lib/chatDB";
import { loadIntake } from "@/lib/intake/storage";
import { buildAgentContext, type AgentContext } from "@/lib/agent/context";
import { HISTORY_TURNS, MAX_QUESTION_CHARS, type ChatRequest, type ChatResponse } from "@/lib/agent/types";
import AnswerBlock from "./AnswerBlock";
import styles from "./chat.module.css";

const CONFIRM_WINDOW_MS = 4000;

const SUGGESTIONS = [
  "Was the right amount of tax deducted from my salary this year?",
  "Can I claim a tax credit for charitable donations?",
  "My father gave me money to buy a plot. How do I show it in my wealth statement?",
  "What happens if I file my return after the deadline?",
];

export default function ChatPage() {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [context, setContext] = useState<AgentContext>(() => buildAgentContext(null));
  const [useFigures, setUseFigures] = useState(true);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentConvId, setCurrentConvId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [pendingDeleteId, setPendingDeleteId] = useState<number | null>(null);
  const confirmTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Sign-in check, the user's confirmed figures, and past conversations.
  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getUser();
      if (!data.user) {
        router.push("/auth/login");
        return;
      }
      try {
        setContext(buildAgentContext(await loadIntake(data.user.id)));
      } catch (err) {
        console.error("Could not load your figures:", err);
      }
      setConversations(await getAllConversations());
      setReady(true);
    })();
    return () => {
      if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
    };
  }, [router]);

  useEffect(() => {
    if (currentConvId === null) return;
    getMessages(currentConvId).then(setMessages);
  }, [currentConvId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  // A running timer while SAHARA thinks; local models can take a while.
  useEffect(() => {
    if (!loading) return;
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => {
      clearInterval(timer);
      setElapsed(0);
    };
  }, [loading]);

  function startNewConversation() {
    setCurrentConvId(null);
    setMessages([]);
  }

  async function ask(rawQuestion: string) {
    const question = rawQuestion.trim();
    if (!question || loading || question.length > MAX_QUESTION_CHARS) return;

    let convId = currentConvId;
    if (convId === null) {
      convId = await createConversation(question.slice(0, 60));
      setCurrentConvId(convId);
      setConversations(await getAllConversations());
    }

    const userMessage: Message = {
      conversationId: convId,
      role: "user",
      content: question,
      timestamp: new Date().toISOString(),
    };
    await saveMessage(userMessage);
    // Earlier turns give the server context for follow-up questions. Failed answers,
    // and the questions that led to them, are left out.
    const history = messages
      .filter((m, i) => !m.isError && !(m.role === "user" && messages[i + 1]?.isError))
      .slice(-HISTORY_TURNS)
      .map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, userMessage]);
    setInput("");
    setLoading(true);

    const request: ChatRequest = {
      question,
      profile: useFigures ? context.profile : { filer_types: ["salaried"], tax_year: context.profile.tax_year },
      salary_context: useFigures ? context.salary_context : null,
      history,
    };

    let reply: Message;
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Something went wrong. Please try again.");
      const answer = data as ChatResponse;
      reply = {
        conversationId: convId,
        role: "assistant",
        content: answer.answer,
        citations: answer.citations,
        calculations: answer.calculations,
        warnings: answer.warnings,
        agentUsed: answer.agent_used,
        timestamp: new Date().toISOString(),
      };
    } catch (err) {
      reply = {
        conversationId: convId,
        role: "assistant",
        content: err instanceof Error ? err.message : "Something went wrong. Please try again.",
        isError: true,
        timestamp: new Date().toISOString(),
      };
    }

    await saveMessage(reply);
    setMessages((prev) => [...prev, reply]);
    setLoading(false);
  }

  function handleDeleteClick(id: number) {
    if (pendingDeleteId === id) {
      if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
      setPendingDeleteId(null);
      deleteConversation(id).then(async () => {
        setConversations(await getAllConversations());
        if (currentConvId === id) startNewConversation();
      });
      return;
    }
    setPendingDeleteId(id);
    if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
    confirmTimeout.current = setTimeout(() => setPendingDeleteId(null), CONFIRM_WINDOW_MS);
  }

  if (!ready) {
    return <div className={styles.loadingScreen}>Loading</div>;
  }

  const tooLong = input.length > MAX_QUESTION_CHARS;
  const hasFigures = context.salary_context !== null;

  return (
    <div className={styles.page}>
      {/* ── Conversations ── */}
      <div className={styles.sidebar}>
        <div className={styles.sidebarHeader}>
          <h2 className={styles.sidebarTitle}>SAHARA</h2>
          <button className={styles.newChatBtn} onClick={startNewConversation}>
            New Question
          </button>
        </div>

        <div className={styles.convList}>
          {conversations.map((conv) => {
            const pending = pendingDeleteId === conv.id;
            return (
              <div
                key={conv.id}
                className={`${styles.convItem} ${currentConvId === conv.id ? styles.convItemActive : ""}`}
                onClick={() => setCurrentConvId(conv.id!)}
              >
                <span className={styles.convTitle}>{conv.title}</span>
                <button
                  className={`${styles.deleteBtn} ${pending ? styles.confirming : ""}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    handleDeleteClick(conv.id!);
                  }}
                >
                  {pending ? "confirm" : "×"}
                </button>
              </div>
            );
          })}
        </div>

        <button className={styles.backBtn} onClick={() => router.push("/dashboard")}>
          ← Back to Dashboard
        </button>
      </div>

      {/* ── Consultation ── */}
      <div className={styles.chatArea}>
        {messages.length === 0 && !loading ? (
          <div className={styles.emptyState}>
            <h1 className={styles.emptyTitle}>Ask SAHARA</h1>
            <p className={styles.emptySubtitle}>
              Questions about your salary tax, deductions and filing, answered from the Income Tax Ordinance
              and FBR rules, with the sections it relied on.
            </p>
            <div className={styles.suggestions}>
              {SUGGESTIONS.map((s) => (
                <button key={s} className={styles.suggestion} onClick={() => ask(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className={styles.messages}>
            {messages.map((msg, idx) => (
              <div key={msg.id ?? idx} className={msg.role === "user" ? styles.userBlock : styles.assistantBlock}>
                <span className={styles.messageLabel}>{msg.role === "user" ? "You" : "Sahara"}</span>
                {msg.role === "user" ? (
                  <div className={styles.userContent}>{msg.content}</div>
                ) : msg.isError ? (
                  <div className={`${styles.assistantContent} ${styles.errorContent}`}>{msg.content}</div>
                ) : (
                  <AnswerBlock
                    messageKey={`m${msg.id ?? idx}`}
                    answer={msg.content}
                    citations={msg.citations ?? []}
                    calculations={msg.calculations ?? []}
                    warnings={msg.warnings ?? []}
                    agentUsed={msg.agentUsed}
                  />
                )}
              </div>
            ))}
            {loading && (
              <div className={styles.assistantBlock}>
                <span className={styles.messageLabel}>Sahara</span>
                <div className={styles.loadingText}>
                  Checking the law and your figures… {elapsed}s
                  {elapsed >= 20 && (
                    <span className={styles.loadingHint}> The first answer after starting can take a minute or two.</span>
                  )}
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        )}

        {/* ── What SAHARA knows about the user ── */}
        <div className={styles.contextBar}>
          {hasFigures ? (
            <label className={styles.contextToggle}>
              <input type="checkbox" checked={useFigures} onChange={(e) => setUseFigures(e.target.checked)} />
              <span>
                Use my figures:{" "}
                {context.summary.map((s) => `${s.label} ${s.value}`).join(" · ")}
              </span>
            </label>
          ) : (
            <span>
              Answers are general.{" "}
              <button className={styles.contextLink} onClick={() => router.push("/dashboard/intake")}>
                Add your salary certificate
              </button>{" "}
              for answers based on your own figures.
            </span>
          )}
        </div>

        <form
          className={styles.inputArea}
          onSubmit={(e) => {
            e.preventDefault();
            ask(input);
          }}
        >
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                ask(input);
              }
            }}
            placeholder="Ask about your salary tax, deductions or filing…"
            className={styles.input}
            rows={1}
            disabled={loading}
          />
          <button type="submit" disabled={loading || !input.trim() || tooLong} className={styles.sendBtn}>
            Ask
          </button>
        </form>
        {input.length > MAX_QUESTION_CHARS - 200 && (
          <p className={`${styles.charCount} ${tooLong ? styles.charCountOver : ""}`}>
            {input.length} / {MAX_QUESTION_CHARS}
          </p>
        )}
      </div>
    </div>
  );
}
