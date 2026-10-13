"use client";

// The filing conversation. Every message goes to the backend's single endpoint (/api/message ->
// backend POST /message), which decides what to do with it: record an answer and ask the next
// question, look up the tax law, open the board, or calculate. The backend's conversation state is
// kept with each conversation in the browser and sent back with the next message.

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabaseClient";
import {
  createConversation,
  saveMessage,
  getAllConversations,
  getMessages,
  deleteConversation,
  updateConversationState,
  type Conversation,
  type Message,
} from "@/lib/chatDB";
import {
  MAX_MESSAGE_CHARS,
  type Calculation,
  type ConversationState,
  type Issue,
  type MessageRequest,
  type MessageResponse,
} from "@/lib/agent/types";
import AnswerBlock from "./AnswerBlock";
import styles from "./chat.module.css";

const CONFIRM_WINDOW_MS = 4000;
const MAX_LISTED = 12;

function bullets(items: string[]): string {
  const shown = items.slice(0, MAX_LISTED).map((i) => `- ${i}`);
  if (items.length > MAX_LISTED) shown.push(`- …and ${items.length - MAX_LISTED} more`);
  return shown.join("\n");
}

function messages(list: unknown): string[] {
  return Array.isArray(list) ? list.map((i) => (typeof i === "string" ? i : (i as Issue).message)) : [];
}

/** Turn a backend reply into the message shown in the chat. */
function toMessage(convId: number, r: MessageResponse): Message {
  const parts = [r.reply];
  let calculations: Calculation[] = [];
  let warnings: string[] = [];

  if (r.route === "board" && r.board) {
    const errors = messages(r.board.errors);
    if (errors.length) parts.push(`**Please fix:**\n${bullets(errors)}`);
    const missing = messages(r.board.missing);
    if (missing.length) parts.push(`**Still needed:**\n${bullets(missing)}`);
  }
  if (r.route === "confirm" && r.result) {
    parts.push(`**Summary:**\n${bullets(messages(r.result.summary))}`);
    warnings = messages(r.result.warnings);
  }
  if (r.route === "calculator" && r.result) {
    const tax = r.result.tax as Calculation | null;
    if (tax) {
      calculations = [{ label: "Your income tax, tax year 2026", ...tax }];
      warnings = messages(tax.notes);
    }
    const wealth = r.result.wealth as Calculation | null;
    if (wealth) {
      parts.push(
        wealth.status === "balanced"
          ? "Your wealth statement balances."
          : `Your wealth statement is off by Rs ${Math.abs(Number(wealth.gap)).toLocaleString("en-PK")}. Things to check:\n${bullets(messages(wealth.hints))}`
      );
    }
  }
  if (r.question) parts.push(`**${r.question.text}**`);

  return {
    conversationId: convId,
    role: "assistant",
    content: parts.join("\n\n"),
    route: r.route,
    question: r.question,
    // No answer model yet: the sections found are shown as the sources.
    citations: (r.law?.citations ?? []).map((c) => ({ ...c, cited: true })),
    calculations,
    warnings,
    timestamp: new Date().toISOString(),
  };
}

export default function ChatPage() {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentConvId, setCurrentConvId] = useState<number | null>(null);
  const [convState, setConvState] = useState<ConversationState>({});
  const [chat, setChat] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [pendingDeleteId, setPendingDeleteId] = useState<number | null>(null);
  const confirmTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Sign-in check and past conversations.
  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getUser();
      if (!data.user) {
        router.push("/auth/login");
        return;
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
    getMessages(currentConvId).then(setChat);
  }, [currentConvId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat, loading]);

  function openConversation(conv: Conversation) {
    setCurrentConvId(conv.id!);
    setConvState(conv.state ?? {});
  }

  function newFiling() {
    setCurrentConvId(null);
    setConvState({});
    setChat([]);
  }

  /** Send one message to the backend. Empty text starts (or resumes) the conversation. */
  async function send(rawText: string) {
    const text = rawText.trim();
    if (loading || text.length > MAX_MESSAGE_CHARS) return;

    let convId = currentConvId;
    let state = convState;
    if (convId === null) {
      const title = `Tax return 2026 · ${new Date().toLocaleDateString("en-PK")}`;
      convId = await createConversation(title);
      state = {};
      setCurrentConvId(convId);
      setConversations(await getAllConversations());
    }

    if (text) {
      const userMessage: Message = {
        conversationId: convId,
        role: "user",
        content: text,
        timestamp: new Date().toISOString(),
      };
      await saveMessage(userMessage);
      setChat((prev) => [...prev, userMessage]);
    }
    setInput("");
    setLoading(true);

    const request: MessageRequest = { kind: "chat", text, state };
    let reply: Message;
    try {
      const res = await fetch("/api/message", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Something went wrong. Please try again.");
      const response = data as MessageResponse;
      reply = toMessage(convId, response);
      setConvState(response.state);
      await updateConversationState(convId, response.state);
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
    setChat((prev) => [...prev, reply]);
    setLoading(false);
  }

  function handleDeleteClick(id: number) {
    if (pendingDeleteId === id) {
      if (confirmTimeout.current) clearTimeout(confirmTimeout.current);
      setPendingDeleteId(null);
      deleteConversation(id).then(async () => {
        setConversations(await getAllConversations());
        if (currentConvId === id) newFiling();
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

  const tooLong = input.length > MAX_MESSAGE_CHARS;
  const last = chat[chat.length - 1];
  const quickReplies = !loading && last?.role === "assistant" && last.question ? last.question.options : [];

  return (
    <div className={styles.page}>
      {/* ── Conversations ── */}
      <div className={styles.sidebar}>
        <div className={styles.sidebarHeader}>
          <h2 className={styles.sidebarTitle}>SAHARA</h2>
          <button className={styles.newChatBtn} onClick={newFiling}>
            New Filing
          </button>
        </div>

        <div className={styles.convList}>
          {conversations.map((conv) => {
            const pending = pendingDeleteId === conv.id;
            return (
              <div
                key={conv.id}
                className={`${styles.convItem} ${currentConvId === conv.id ? styles.convItemActive : ""}`}
                onClick={() => openConversation(conv)}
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

      {/* ── Filing conversation ── */}
      <div className={styles.chatArea}>
        {chat.length === 0 && !loading ? (
          <div className={styles.emptyState}>
            <h1 className={styles.emptyTitle}>File your 2026 tax return</h1>
            <p className={styles.emptySubtitle}>
              SAHARA asks you a few questions, then you add your documents and figures. You can ask about the tax
              law at any point; SAHARA answers from the Income Tax Ordinance and then carries on.
            </p>
            <div className={styles.suggestions}>
              <button className={styles.suggestion} onClick={() => send("")}>
                Start filing
              </button>
            </div>
          </div>
        ) : (
          <div className={styles.messages}>
            {chat.map((msg, idx) => (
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
                  />
                )}
              </div>
            ))}
            {loading && (
              <div className={styles.assistantBlock}>
                <span className={styles.messageLabel}>Sahara</span>
                <div className={styles.loadingText}>Thinking…</div>
              </div>
            )}
            {quickReplies.length > 0 && (
              <div className={styles.suggestions}>
                {quickReplies.map((option) => (
                  <button key={option} className={styles.suggestion} onClick={() => send(option)}>
                    {option.charAt(0).toUpperCase() + option.slice(1)}
                  </button>
                ))}
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        )}

        <form
          className={styles.inputArea}
          onSubmit={(e) => {
            e.preventDefault();
            if (input.trim()) send(input);
          }}
        >
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                if (input.trim()) send(input);
              }
            }}
            placeholder="Answer, or ask anything about your tax…"
            className={styles.input}
            rows={1}
            disabled={loading}
          />
          <button type="submit" disabled={loading || !input.trim() || tooLong} className={styles.sendBtn}>
            Send
          </button>
        </form>
        {input.length > MAX_MESSAGE_CHARS - 200 && (
          <p className={`${styles.charCount} ${tooLong ? styles.charCountOver : ""}`}>
            {input.length} / {MAX_MESSAGE_CHARS}
          </p>
        )}
      </div>
    </div>
  );
}
