# VoiceOps Sandbox

A web app for building, visualising, deploying, and test-running n8n workflows.
**Speak or type** a plain-English description to generate a workflow with AI — or
paste raw n8n workflow JSON — then see a live node graph, deploy it to a local n8n
instance, trigger a test run with mock data, and watch execution results light up
the graph green/red per node.

## Features

- 🎤 **Voice input** — dictate a workflow description (browser-native, no setup).
- ✨ **Generate with AI** — natural language → n8n workflow JSON via a free,
  open-weight model on OpenRouter; the graph renders automatically.
- 🧩 **Read-only graph** — a clean React Flow visualisation with per-node icons and
  directional arrows between connected nodes.
- 🚀 **Deploy & test** — pushes the workflow to a real n8n instance and runs it
  with mock data, all through the backend (the n8n credential never reaches the browser).
- 🟢🔴 **Live results** — nodes turn green/red and a table shows each node's output.

## Architecture

| Service  | Port | What it is                                            |
|----------|------|-------------------------------------------------------|
| frontend | 5173 | React + Vite + React Flow UI                          |
| backend  | 8000 | FastAPI — all n8n + AI calls go through here           |
| n8n      | 5678 | Real n8n instance (Docker) the workflows deploy to     |

## Prerequisites

- Docker & Docker Compose
- Python 3.11+ (only to run the tests locally, outside Docker)

## Setup

```bash
docker-compose up --build
```

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000
- n8n UI: http://localhost:5678

### Enable "Generate with AI" (and voice)

Generation uses a **free, open-weight model via [OpenRouter](https://openrouter.ai)**.
To enable it:

```bash
cp .env.example .env
# edit .env and paste a free key from https://openrouter.ai/keys
docker-compose up --build
```

- Without a key, the rest of the app still works — the AI box just shows a clear
  "add a key" message.
- `OPENROUTER_MODEL` is a comma-separated **fallback chain** of free models. The
  free tier is a shared, frequently rate-limited pool, so the backend tries each
  model in order (with retries) until one has capacity. A generation typically
  takes ~20–30s; if every free model is saturated it returns a clear "try again
  shortly" message.
- Generated workflows always render and deploy. Because each n8n node has a
  version-specific parameter schema, a *test run* of a generated workflow may show
  red nodes (or n8n may flag parameters to fix) — exactly like any hand-written
  workflow with incomplete parameters. Tweak the JSON in the editor and re-run.

**Voice** uses the browser's built-in Web Speech API — no key or install. It works
in Chrome / Edge / Safari (the 🎤 button is hidden where unsupported, e.g. Firefox),
needs `localhost` (or HTTPS), and the browser will ask for mic permission the first time.

## How to Use

1. **🎤 Speak** your workflow (or type it) into the "Generate with AI" box,
   e.g. *"When a webhook is called, post the request body to a Slack channel."*
2. Click **✨ Generate** — the JSON fills the editor and the graph renders.
   *(Or skip AI entirely and paste n8n workflow JSON, then click **Visualise**.)*
3. Click **Deploy & Test** to deploy to n8n and run a live test with mock data.
4. Watch nodes turn green (success) or red (error) on the graph.
5. View per-node output in the Execution Results table below the graph.

## API

| Method & path                        | Purpose                                            |
|--------------------------------------|----------------------------------------------------|
| `GET  /health`                       | Backend + n8n reachability                          |
| `POST /workflow/generate`            | Natural language → n8n workflow JSON (OpenRouter)   |
| `POST /workflow/deploy`              | Import + activate a workflow in n8n                 |
| `POST /workflow/run`                 | Run with mock data, poll, return per-node results   |
| `GET  /workflow/result/{exec_id}`    | Fetch a parsed execution result                     |
| `DELETE /workflow/{workflow_id}`     | Archive + delete a workflow                         |
| `GET  /workflows`                    | List workflows                                      |

## Running Tests

`test_ai_generator.py` runs offline; `test_backend.py` needs the stack running
(`docker-compose up`).

```bash
pip install pytest httpx pytest-asyncio
pytest tests/test_ai_generator.py -v   # offline: JSON extraction/repair logic
pytest tests/test_backend.py -v        # needs the running stack
```

## Test Workflows

| File | Description |
|------|-------------|
| `simple_webhook.json` | Webhook trigger → HTTP Request (2 nodes) |
| `email_to_drive.json` | Gmail Trigger → Google Drive → Slack (3 nodes) |
| `multi_branch.json` | Webhook → IF node → Branch A (Slack) or Branch B (Drive) (4 nodes) |
| `invalid_workflow.json` | Valid JSON but missing required n8n fields — tests error handling |

## Implementation Notes

Verified end-to-end against `n8nio/n8n` 2.21.x. A few details differ from a naive
integration because of how current n8n actually behaves:

- **Auth.** Modern n8n won't let you preseed a public API key via env, so the
  backend performs the one-time owner setup + login on startup and authenticates
  to the internal `/rest/` API with the session cookie. The frontend never sees
  any credential — all n8n calls go through the FastAPI backend.
- **Test runs.** n8n refuses to manually run a trigger-based workflow that has no
  pinned data (it waits for a live webhook instead). So `/workflow/run` pins the
  mock payload onto the trigger node and starts the execution from it. Every node
  is also set to continue-on-error so credential-less nodes (Slack/Drive) surface
  as red instead of halting the run — exactly the green/red graph the app shows.
- **Execution data** is returned by n8n in `flatted` encoding (reference-based
  arrays); the backend decodes it back to plain JSON before parsing node results.
- **Delete.** n8n 2.x requires a workflow to be archived before deletion, so the
  delete path archives first, then deletes.
- **AI generation** (`POST /workflow/generate`, see `backend/ai_generator.py`) calls
  an open-weight model on OpenRouter (OpenAI-compatible API). The reply is stripped
  of any markdown/prose, parsed, and normalised — missing ids/positions/settings are
  filled in and the connection shape is repaired to n8n's doubly-nested `main` form —
  so the output is always valid n8n JSON. The extraction/repair logic is covered by
  `tests/test_ai_generator.py`.
- **Voice** is client-side only: the 🎤 button uses the browser's Web Speech API to
  transcribe speech into the prompt box, then the normal generate flow takes over.
- **Graph edges.** The custom React Flow node exposes left (target) / right (source)
  handles, and edges carry an arrowhead marker, so connections render as directional
  arrows that follow n8n's `connections` order. Handles tint to the node's run status.
