"use client";

import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabaseClient";
import { getAllDocuments } from "@/lib/localDB";
import {
  createConversation,
  saveMessage,
  getAllConversations,
  getMessages,
  deleteConversation,
  type Conversation,
  type Message,
} from "@/lib/chatDB";
import ReactMarkdown from "react-markdown";
import styles from "./chat.module.css";


export default function ChatPage() {
  const router = useRouter();
  const [user, setUser] = useState<any>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentConvId, setCurrentConvId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    checkUser();
    loadConversations();
  }, []);

  useEffect(() => {
    if (currentConvId) {
      loadMessages(currentConvId);
    }
  }, [currentConvId]);

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const checkUser = async () => {
    const { data: { user } } = await supabase.auth.getUser();
    if (!user) {
      router.push("/auth/login");
      return;
    }
    setUser(user);
  };

  const loadConversations = async () => {
    const convs = await getAllConversations();
    setConversations(convs);
  };

  const loadMessages = async (convId: number) => {
    const msgs = await getMessages(convId);
    setMessages(msgs);
  };

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  const startNewConversation = async () => {
    const convId = await createConversation("New Chat");
    await loadConversations();
    setCurrentConvId(convId);
    setMessages([]);
  };

  const handleSend = async () => {
  if (!input.trim() || loading) return;

  let convId = currentConvId;

  // Create conversation if first message
  if (!convId) {
    convId = await createConversation(input.slice(0, 50));
    setCurrentConvId(convId);
    await loadConversations();
  }

  const userMessage: Omit<Message, "id"> = {
    conversationId: convId,
    role: "user",
    content: input,
    timestamp: new Date().toISOString(),
  };

  await saveMessage(userMessage);
  setMessages((prev) => [...prev, userMessage as Message]);
  setInput("");
  setLoading(true);

  try {
    // Get user's financial data
    const docs = await getAllDocuments();
    const financialData = docs.map((d) => ({
      fileName: d.fileName,
      employeeName: d.employeeName,
      salary: d.salary,
      month: d.month,
    }));

    // Build conversation history
    const chatHistory = messages.map((m) => ({
      role: m.role,
      content: m.content,
    }));

    chatHistory.push({ role: "user", content: input });

    console.log('Sending request to /api/chat...');

    // Call API with timeout
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 60000); // 30 second timeout

    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: chatHistory,
        userFinancialData: financialData,
      }),
      signal: controller.signal,
    });

    clearTimeout(timeoutId);

    console.log('Response status:', response.status);

    // Check if response is OK
    if (!response.ok) {
      const errorText = await response.text();
      console.error('API error response:', errorText);
      throw new Error(`API returned ${response.status}: ${errorText}`);
    }

    // Parse JSON
    const data = await response.json();
    console.log('Response data:', data);

    if (data.error) {
      throw new Error(data.error);
    }

    if (!data.message) {
      throw new Error('No message in response');
    }

    const assistantMessage: Omit<Message, "id"> = {
      conversationId: convId,
      role: "assistant",
      content: data.message,
      timestamp: new Date().toISOString(),
    };

    await saveMessage(assistantMessage);
    setMessages((prev) => [...prev, assistantMessage as Message]);

  } catch (error: any) {
    console.error("Chat error:", error);
    
    // Show specific error to user
    let errorMsg = "Failed to get response. ";
    if (error.name === 'AbortError') {
      errorMsg += "Request timed out.";
    } else if (error.message.includes('API key')) {
      errorMsg += "API key not configured. Check .env.local file.";
    } else {
      errorMsg += error.message || "Unknown error.";
    }
    
    // Add error message to chat
    const errorMessage: Omit<Message, "id"> = {
      conversationId: convId,
      role: "assistant",
      content: `❌ Error: ${errorMsg}`,
      timestamp: new Date().toISOString(),
    };
    
    await saveMessage(errorMessage);
    setMessages((prev) => [...prev, errorMessage as Message]);
    
  } finally {
    setLoading(false);
  }
};

  const handleDeleteConv = async (id: number) => {
    if (!confirm("Delete this conversation?")) return;
    await deleteConversation(id);
    await loadConversations();
    if (currentConvId === id) {
      setCurrentConvId(null);
      setMessages([]);
    }
  };

  if (!user) {
    return (
      <div style={{ padding: '40px', textAlign: 'center' }}>
        Loading...
      </div>
    );
  }

  return (
    <div className={styles.page}>
      {/* Sidebar */}
      <div className={styles.sidebar}>
        <div className={styles.sidebarHeader}>
          <h2 className={styles.sidebarTitle}>SAHARA Tax AI</h2>
          <button className={styles.newChatBtn} onClick={startNewConversation}>
            + New Chat
          </button>
        </div>

        <div className={styles.convList}>
          {conversations.map((conv) => (
            <div
              key={conv.id}
              className={`${styles.convItem} ${currentConvId === conv.id ? styles.convItemActive : ""}`}
              onClick={() => setCurrentConvId(conv.id!)}
            >
              <span className={styles.convTitle}>{conv.title}</span>
              <button
                className={styles.deleteBtn}
                onClick={(e) => {
                  e.stopPropagation();
                  handleDeleteConv(conv.id!);
                }}
              >
                🗑
              </button>
            </div>
          ))}
        </div>

        <button className={styles.backBtn} onClick={() => router.push("/dashboard")}>
          ← Back to Dashboard
        </button>
      </div>

      {/* Chat Area */}
      <div className={styles.chatArea}>
        {messages.length === 0 && !currentConvId ? (
          <div className={styles.emptyState}>
            <h1>💬 Tax Consultant AI</h1>
            <p>Ask me anything about Pakistani tax law, deductions, or financial planning</p>
          </div>
        ) : (
          <div className={styles.messages}>
            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={msg.role === "user" ? styles.userMessage : styles.assistantMessage}
              >
                {msg.role === "assistant" ? (
                  <ReactMarkdown>{msg.content}</ReactMarkdown>
                ) : (
                  <p>{msg.content}</p>
                )}
              </div>
            ))}
            {loading && (
              <div className={styles.assistantMessage}>
                <p>Thinking...</p>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        )}

        {/* Input */}
        <div className={styles.inputArea}>
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyPress={(e) => e.key === "Enter" && handleSend()}
            placeholder="Ask about tax laws, deductions, strategies..."
            className={styles.input}
            disabled={loading}
          />
          <button 
            onClick={handleSend} 
            disabled={loading || !input.trim()} 
            className={styles.sendBtn}
          >
            Send
          </button>
        </div>
      </div>
    </div>
  );
}