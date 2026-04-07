# GLM Gemini OpenAI Coding Arena

Hackathon prototype for a three-agent live coding match:

1. OpenAI generates 5 random original coding questions by default.
2. GLM writes a solution for each question.
3. Gemini writes an independent solution for each question.
4. OpenAI judges both submissions for correctness, complexity, edge cases, and clarity.
5. The UI streams every round, both code submissions, OpenAI scores, per-round winners, and the final match summary.

Roles are fixed: GLM and Gemini are the coders, and OpenAI is the question setter plus judge. The round count is configurable from 1-10 and every run requires working GLM, Gemini, and OpenAI/OI credentials.

## Stack

- Frontend: Vite + React + TypeScript
- Backend: FastAPI + `httpx`
- Transport: streaming NDJSON from `/api/run`
- Provider defaults: GLM via OpenAI-compatible chat completions, Gemini via Google `generateContent`, OpenAI via Responses API

## Setup

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
npm install
```

Edit `.env`:

```bash
GLM_API_KEY=your_glm_key
GEMINI_API_KEY=your_gemini_key
OPENAI_API_KEY=your_openai_or_oi_key
```

If your GLM key is for the Z.AI coding plan, use:

```bash
GLM_BASE_URL=https://api.z.ai/api/coding/paas/v4
```

## Run

Terminal 1:

```bash
source .venv/bin/activate
uvicorn backend.app.main:app --reload --port 8002
```

Terminal 2:

```bash
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`.

## Provider Notes

- `GLM_API_KIND=chat_completions` is the default because GLM/Z.AI endpoints are OpenAI-compatible.
- `GEMINI_API_KIND=gemini` is the default for Gemini as the second coding contestant.
- `OPENAI_API_KIND=responses` is the default for OpenAI as the independent judge.
- Override `GLM_MODEL`, `GEMINI_MODEL`, `OPENAI_MODEL`, `GLM_BASE_URL`, `GEMINI_BASE_URL`, and `OPENAI_BASE_URL` in `.env` for your exact account/model access.

## Question Source

OpenAI generates the random original coding questions for the match. If question generation returns invalid or incomplete structured output, the run stops with an error instead of substituting local questions.

## Confirming Live API Calls

The UI event feed emits explicit call markers:

- `Live API call started` and `Live API call finished` mean the backend used the provider API.
- `Live API call failed` means the provider call failed or returned invalid structured output.
- The event metadata shows the mode, model, timeout cap, and round, for example `LIVE / gpt-5.1 / round 3 / 90s cap`.
