function formatInput(raw) {
  if (!raw) return "";
  try {
    const parsed = JSON.parse(raw);
    // Single-argument tools: show the value itself (usually SQL).
    const values = Object.values(parsed);
    if (values.length === 1 && typeof values[0] === "string") return values[0] || "(no input)";
    return JSON.stringify(parsed, null, 2);
  } catch {
    return raw;
  }
}

function outputSummary(action) {
  if (action.action_status === "no_result") return "No result returned";
  if (action.output_chars == null) return "—";
  // Content is never sent to the browser (may contain patient data).
  return `${action.output_chars.toLocaleString()} characters returned (content withheld)`;
}

export default function AgentActions({ actions }) {
  return (
    <details className="actions">
      <summary>Agent Actions ({actions.length})</summary>
      <ol className="action-list">
        {actions.map((action, index) => (
          <li key={action.tool_call_id || index} className="action">
            <div className="action-header">
              <span className="action-name">{action.action_name}</span>
              <span className={`status status-${action.action_status}`}>{action.action_status}</span>
            </div>
            <pre className="action-input">{formatInput(action.action_input)}</pre>
            <div className="action-output">{outputSummary(action)}</div>
          </li>
        ))}
      </ol>
    </details>
  );
}
