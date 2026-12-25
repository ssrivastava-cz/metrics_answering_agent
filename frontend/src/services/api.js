// All backend access goes through this module. The frontend never talks
// to SQLite or OpenAI directly.
const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function describeError(status, body) {
  const detail = body?.detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors
    return detail.map((d) => d.msg).join("; ");
  }
  if (typeof detail === "string") return detail;
  if (status === 409) return "This conversation is still answering a previous question.";
  if (status === 503) return "The agent is not available. Check the backend logs.";
  return `Request failed with status ${status}.`;
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch {
    throw new ApiError("Cannot reach the backend. Is the API server running on port 8000?", 0);
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    // non-JSON (e.g. proxy error page)
  }

  if (!response.ok) {
    throw new ApiError(describeError(response.status, body), response.status);
  }
  return body;
}

export const api = {
  health: () => request("/api/health"),
  createConversation: () => request("/api/conversations", { method: "POST" }),
  listConversations: () => request("/api/conversations"),
  history: (conversationId) => request(`/api/conversations/${conversationId}/history`),
  runs: (conversationId) => request(`/api/conversations/${conversationId}/runs`),
  chat: (question, conversationId) =>
    request("/api/chat", {
      method: "POST",
      body: JSON.stringify({ question, conversation_id: conversationId }),
    }),
};
