import AgentActions from "./AgentActions.jsx";

const number = new Intl.NumberFormat();

function formatCost(metrics) {
  if (metrics.total_cost == null) return "unknown";
  return `$${metrics.total_cost.toFixed(6)}`;
}

export default function MetricsPanel({ metrics }) {
  const items = [
    ["Input", number.format(metrics.input_tokens)],
    ["Output", number.format(metrics.output_tokens)],
    ["Total tokens", number.format(metrics.total_tokens)],
    ["Est. cost", formatCost(metrics)],
    ["Time", `${metrics.execution_time.toFixed(2)}s`],
    ["Tool calls", metrics.tool_calls],
  ];

  return (
    <div className="metrics">
      <dl className="metrics-grid">
        {items.map(([label, value]) => (
          <div key={label} className="metric">
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {!metrics.usage_complete && (
        <p className="metrics-note">
          Token usage was missing for some LLM calls, so the cost is unknown rather than $0.
        </p>
      )}
      {metrics.agent_actions.length > 0 && <AgentActions actions={metrics.agent_actions} />}
    </div>
  );
}
