# SQLite Agent – web frontend

A React (Vite) chat UI for the SQL agent. It only talks to the FastAPI
backend under `/api`; it never touches SQLite or OpenAI, and no `.env`
values reach the browser.

## Run (two terminals, from the project root)

**1. Backend (FastAPI, port 8000)**

```powershell
venv\Scripts\python -m pip install -r requirements.txt   # first time only
venv\Scripts\python -m uvicorn backend.api.main:app --reload --port 8000
```

API docs: http://127.0.0.1:8000/docs

**2. Frontend (Vite, port 5173)**

```powershell
cd frontend
npm install        # first time only
npm run dev
```

Open the URL Vite prints (http://localhost:5173, or 5174 if 5173 is busy).
In development Vite proxies `/api` to `http://127.0.0.1:8000`, so no CORS
setup is needed. To point at another backend: `API_PROXY_TARGET=http://host:port npm run dev`.

## Production build

```powershell
cd frontend
npm run build      # outputs frontend/dist
```

Serve `dist/` from any static host and either reverse-proxy `/api` to the
backend or build with `VITE_API_BASE_URL=https://api.example.com` and add
that site's origin to `FRONTEND_ORIGINS` in the backend `.env`.

## Things to know

- **Conversation memory is in-memory.** The agent uses LangGraph's
  `InMemorySaver`; restarting the backend erases what the agent remembers.
  Questions and metrics survive (they are in `agent_runs`), so old chats
  still appear in the sidebar, but answers are gone and a follow-up starts
  without earlier context. The UI shows a notice in that case.
- **Tool output is never sent to the browser.** Query results and schema
  samples can contain patient data, so "Agent Actions" shows tool name,
  input (e.g. the SQL), status and output size only.
- **Cost is shown as "unknown"** when the model did not report token usage
  for every LLM call, rather than as $0.
- One question at a time per conversation: a second request for a
  conversation that is still answering gets HTTP 409.
- `npm install` may warn that esbuild's install script was not run
  (npm `allow-scripts`). Builds work without it; run
  `npm approve-scripts esbuild` if you want to silence the warning.
