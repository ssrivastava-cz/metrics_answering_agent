import { useCallback, useEffect, useRef, useState } from "react";
import Sidebar from "./components/Sidebar.jsx";
import ChatWindow from "./components/ChatWindow.jsx";
import ChatInput from "./components/ChatInput.jsx";
import { api } from "./services/api.js";

let localId = 0;
const nextId = () => `m${++localId}`;

// Convert the /history payload into UI messages.
function fromHistory(history) {
  return history.messages.map((m) => ({
    id: nextId(),
    role: m.role === "assistant" && m.metrics?.status === "error" ? "error" : m.role,
    content:
      m.role === "assistant" && m.metrics?.status === "error"
        ? m.metrics.error
        : m.content,
    metrics: m.metrics,
    unavailable: m.role === "assistant" && m.content == null && m.metrics?.status !== "error",
  }));
}

export default function App() {
  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  // conversationId -> { messages, memoryAvailable }
  const [chats, setChats] = useState({});
  const [pendingId, setPendingId] = useState(null);
  const [health, setHealth] = useState(null);
  const [banner, setBanner] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const sendingRef = useRef(false); // guards against double submit before re-render

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await api.listConversations());
    } catch {
      /* sidebar list is non-critical */
    }
  }, []);

  const updateChat = (conversationId, update) =>
    setChats((prev) => {
      const current = prev[conversationId] || { messages: [], memoryAvailable: true };
      return { ...prev, [conversationId]: update(current) };
    });

  const newChat = useCallback(async () => {
    setBanner(null);
    try {
      const { conversation_id } = await api.createConversation();
      setChats((prev) => ({ ...prev, [conversation_id]: { messages: [], memoryAvailable: true } }));
      setActiveId(conversation_id);
      setSidebarOpen(false);
    } catch (error) {
      setBanner(error.message);
    }
  }, []);

  const openConversation = async (conversationId) => {
    setActiveId(conversationId);
    setSidebarOpen(false);
    setBanner(null);
    if (chats[conversationId]) return;
    try {
      const history = await api.history(conversationId);
      setChats((prev) => ({
        ...prev,
        [conversationId]: {
          messages: fromHistory(history),
          memoryAvailable: history.memory_available,
        },
      }));
    } catch (error) {
      setBanner(error.message);
    }
  };

  const send = async (question) => {
    if (sendingRef.current || !activeId) return;
    sendingRef.current = true;
    const conversationId = activeId;
    setPendingId(conversationId);
    setBanner(null);

    updateChat(conversationId, (c) => ({
      ...c,
      messages: [...c.messages, { id: nextId(), role: "user", content: question }],
    }));

    try {
      const reply = await api.chat(question, conversationId);
      updateChat(conversationId, (c) => ({
        ...c,
        messages: [
          ...c.messages,
          {
            id: nextId(),
            role: reply.status === "error" ? "error" : "assistant",
            content: reply.status === "error" ? reply.error : reply.answer,
            metrics: reply.metrics,
          },
        ],
      }));
      refreshConversations();
    } catch (error) {
      updateChat(conversationId, (c) => ({
        ...c,
        messages: [...c.messages, { id: nextId(), role: "error", content: error.message }],
      }));
    } finally {
      sendingRef.current = false;
      setPendingId(null);
    }
  };

  const initialized = useRef(false);
  useEffect(() => {
    if (initialized.current) return; // StrictMode runs effects twice in dev
    initialized.current = true;
    api
      .health()
      .then(setHealth)
      .catch((error) => setHealth({ status: "unavailable", detail: error.message }));
    refreshConversations();
    newChat();
  }, [newChat, refreshConversations]);

  const active = chats[activeId] || { messages: [], memoryAvailable: true };
  const isPending = pendingId === activeId && activeId !== null;
  const agentDown = health && health.status !== "ok";

  return (
    <div className={`app ${sidebarOpen ? "sidebar-open" : ""}`}>
      <Sidebar
        conversations={conversations}
        activeId={activeId}
        model={health?.model}
        onNewChat={newChat}
        onSelect={openConversation}
        onClose={() => setSidebarOpen(false)}
      />
      <div className="backdrop" onClick={() => setSidebarOpen(false)} />

      <main className="main">
        <header className="topbar">
          <button className="icon-button menu-button" onClick={() => setSidebarOpen(true)} aria-label="Open sidebar">
            ☰
          </button>
          <span className="topbar-title">SQLite Agent</span>
        </header>

        {agentDown && (
          <div className="banner banner-error">
            Agent unavailable: {health.detail || "unknown error"}
          </div>
        )}
        {banner && <div className="banner banner-error">{banner}</div>}
        {!active.memoryAvailable && (
          <div className="banner banner-warning">
            The agent's memory of this conversation was lost (the backend restarted). Questions
            and metrics are shown from the database; new questions start without earlier context.
          </div>
        )}

        <ChatWindow messages={active.messages} pending={isPending} />
        <ChatInput onSend={send} disabled={isPending || !activeId || agentDown} />
      </main>
    </div>
  );
}
