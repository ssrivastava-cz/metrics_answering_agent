function formatCost(cost) {
  return cost == null ? "cost n/a" : `$${cost.toFixed(4)}`;
}

export default function Sidebar({ conversations, activeId, model, onNewChat, onSelect, onClose }) {
  const listed = conversations.some((c) => c.conversation_id === activeId);

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <h1 className="app-name">SQLite Agent</h1>
        <button className="icon-button close-button" onClick={onClose} aria-label="Close sidebar">
          ✕
        </button>
      </div>

      <button className="new-chat" onClick={onNewChat}>
        + New Chat
      </button>

      <nav className="conversation-list" aria-label="Previous conversations">
        <div className="section-label">Conversations</div>
        {!listed && activeId && (
          <button className="conversation active" title={activeId}>
            <span className="conversation-title">New conversation</span>
          </button>
        )}
        {conversations.map((c) => (
          <button
            key={c.conversation_id}
            className={`conversation ${c.conversation_id === activeId ? "active" : ""}`}
            onClick={() => onSelect(c.conversation_id)}
            title={c.title}
          >
            <span className="conversation-title">{c.title}</span>
            <span className="conversation-meta">
              {c.runs} {c.runs === 1 ? "question" : "questions"} · {formatCost(c.total_cost)}
            </span>
          </button>
        ))}
        {conversations.length === 0 && <p className="empty-note">No previous conversations.</p>}
      </nav>

      <div className="sidebar-footer">
        <div className="section-label">Conversation ID</div>
        <code className="conversation-id">{activeId || "—"}</code>
        {model && <div className="model-name">Model: {model}</div>}
      </div>
    </aside>
  );
}
