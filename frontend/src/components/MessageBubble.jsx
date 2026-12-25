import MetricsPanel from "./MetricsPanel.jsx";

// Minimal, safe inline formatting for **bold** and `code` (no HTML injection).
function renderInline(text) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return <code key={i}>{part.slice(1, -1)}</code>;
    }
    return part;
  });
}

export default function MessageBubble({ message }) {
  const { role, content, metrics, unavailable } = message;

  return (
    <div className={`message-row ${role === "user" ? "user" : "assistant"}`}>
      <div className="message-stack">
        <div className={`bubble ${role}`}>
          {role === "error" && <div className="error-label">Error</div>}
          {unavailable ? (
            <em className="muted">Answer not available — the agent's memory was cleared on restart.</em>
          ) : (
            <div className="bubble-text">{renderInline(content || "")}</div>
          )}
        </div>
        {metrics && <MetricsPanel metrics={metrics} />}
      </div>
    </div>
  );
}
