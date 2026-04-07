# Coding Arena

Coding Arena is a live multi-model coding match. OpenAI generates original coding questions, GLM and Gemini independently solve each round, and OpenAI judges the submissions with scores, rationale, and a final match summary.

## What It Does

- Runs a configurable 1-10 round coding match, defaulting to 5 rounds.
- Uses OpenAI to generate fresh original coding prompts for the match.
- Sends each question to GLM as the first coding contestant.
- Sends each question to Gemini as the second coding contestant.
- Uses OpenAI as the judge for correctness, complexity, edge cases, clarity, and round winner.
- Streams the whole run into the UI as it happens.
- Shows rounds as tabs so each solution and judgment is easy to inspect.
- Produces a final scoreboard and match summary.

## Architecture

```text
React UI
  |
  | POST /api/run
  v
FastAPI backend
  |
  | 1. OpenAI generates questions
  | 2. GLM writes code
  | 3. Gemini writes code
  | 4. OpenAI judges the round
  | 5. Repeat for N rounds
  v
Streaming NDJSON events back to the UI
```

The backend is intentionally real-provider only. If a required API key is missing or a provider call fails, the run stops and the event feed shows the failure.

## Tech Stack

- Frontend: Vite, React, TypeScript
- Backend: FastAPI, `httpx`, Pydantic
- Streaming: newline-delimited JSON from `/api/run`
- Providers:
  - OpenAI Responses API for question generation and judging
  - GLM/Z.AI OpenAI-compatible chat completions for coding
  - Google Gemini `generateContent` for coding

## Project Structure

```text
backend/app/config.py        Provider and environment configuration
backend/app/llm.py           OpenAI-compatible, Gemini, and Responses API clients
backend/app/main.py          FastAPI app, CORS, config endpoint, streaming endpoint
backend/app/orchestrator.py  Match loop and event stream orchestration
backend/app/prompts.py       Question, solution, and judging prompts
backend/app/schemas.py       Request schema
src/App.tsx                  Main React UI and stream handling
src/styles.css               Visual system and responsive layout
```

## Setup

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
npm install
```

Edit `.env` and add your keys:

```bash
OPENAI_API_KEY=your_openai_key
GLM_API_KEY=your_glm_key
GEMINI_API_KEY=your_gemini_key
```

If your OpenAI-compatible key is named `OI_API_KEY`, the backend also accepts that as an alias for `OPENAI_API_KEY`.

## Environment Variables

```bash
OPENAI_API_KEY=
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-5.1
OPENAI_API_KIND=responses
OPENAI_REASONING_EFFORT=medium
OPENAI_TIMEOUT_SECONDS=90

GLM_API_KEY=
GLM_BASE_URL=https://api.z.ai/api/paas/v4
GLM_MODEL=GLM-5
GLM_API_KIND=chat_completions
GLM_TIMEOUT_SECONDS=30

GEMINI_API_KEY=
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
GEMINI_MODEL=gemini-2.5-flash
GEMINI_API_KIND=gemini
GEMINI_TIMEOUT_SECONDS=45

CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

If your GLM account requires the Z.AI coding endpoint, set:

```bash
GLM_BASE_URL=https://api.z.ai/api/coding/paas/v4
```

If your plan does not allow `GLM-5`, try:

```bash
GLM_MODEL=GLM-5-Turbo
```

## Run Locally

Terminal 1, backend:

```bash
cd /Users/kaushiksivakumar/workspace/glm
source .venv/bin/activate
uvicorn backend.app.main:app --reload --port 8002
```

Terminal 2, frontend:

```bash
cd /Users/kaushiksivakumar/workspace/glm
npm run dev -- --host 127.0.0.1
```

Open:

```text
http://127.0.0.1:5173
```

## API

Health check:

```text
GET /health
```

Provider config:

```text
GET /api/config
```

Run a match:

```text
POST /api/run
```

Example body:

```json
{
  "question_count": 5,
  "language": "python",
  "difficulty": "mixed",
  "instructions": "Prefer a clean function-only answer."
}
```

The response streams NDJSON events such as:

```text
agent_started
api_call_started
api_call_finished
run_started
questions_selected
glm_solution
gemini_solution
openai_judgment
match_summary
run_finished
```

## UI Flow

1. Choose round count, difficulty, language, and optional judging instructions.
2. Click `Run N-round match`.
3. Watch OpenAI generate questions.
4. Inspect GLM and Gemini submissions side by side.
5. Use round tabs to navigate completed and in-progress rounds.
6. Read OpenAI's winner, scores, rationale, and final match summary.

## Troubleshooting

- `Failed to fetch`: confirm the backend is running on port `8002` and the frontend is using `http://127.0.0.1:5173`.
- `Missing required provider configuration`: check that `OPENAI_API_KEY`, `GLM_API_KEY`, and `GEMINI_API_KEY` are present in `.env`, then restart the backend.
- `GLM API error 403`: your GLM account may not have access to the configured model. Try `GLM_MODEL=GLM-5-Turbo` or a model your plan allows.
- `GLM API error 429`: the GLM account likely needs available credits or a resource package.
- Provider timeout: increase `OPENAI_TIMEOUT_SECONDS`, `GLM_TIMEOUT_SECONDS`, or `GEMINI_TIMEOUT_SECONDS` in `.env`.

## Security

`.env`, `.venv`, `node_modules`, `dist`, generated assets, caches, and logs are ignored by Git. Keep real API keys in `.env` only.
