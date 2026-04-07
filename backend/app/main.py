from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .config import get_settings
from .orchestrator import run_review_loop
from .schemas import RunRequest


app = FastAPI(title="GLM Gemini OpenAI Coding Arena", version="0.2.0")

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/config")
async def config() -> dict:
    settings = get_settings()

    def provider_payload(provider) -> dict:
        configured = provider.configured
        return {
            "configured": configured,
            "model": provider.model,
            "api_kind": provider.api_kind,
            "timeout_seconds": provider.timeout_seconds,
            "mode": "live" if configured else "missing",
        }

    return {
        "default_question_count": 5,
        "providers": {
            "openai": provider_payload(settings.codex),
            "glm": provider_payload(settings.glm),
            "gemini": provider_payload(settings.gemini),
        },
    }


@app.post("/api/run")
async def run(request: RunRequest) -> StreamingResponse:
    async def event_stream():
        try:
            async for event in run_review_loop(request):
                yield json.dumps(event) + "\n"
        except Exception as exc:  # Keep the frontend stream readable on provider failures.
            yield json.dumps({"type": "error", "message": str(exc)}) + "\n"

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")
