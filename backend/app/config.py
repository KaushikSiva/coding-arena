from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    """Small .env loader to keep the backend dependency list minimal."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str | None
    base_url: str
    model: str
    api_kind: str
    reasoning_effort: str | None = None
    timeout_seconds: float = 60.0

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.model)


@dataclass(frozen=True)
class Settings:
    codex: ProviderConfig
    glm: ProviderConfig
    gemini: ProviderConfig
    cors_origins: tuple[str, ...]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    _load_dotenv()
    origins = tuple(
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    )
    return Settings(
        codex=ProviderConfig(
            name="OpenAI",
            api_key=os.getenv("OPENAI_API_KEY") or os.getenv("OI_API_KEY"),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            model=os.getenv("OPENAI_MODEL", "gpt-5.1"),
            api_kind=os.getenv("OPENAI_API_KIND", "responses"),
            reasoning_effort=os.getenv("OPENAI_REASONING_EFFORT", "medium"),
            timeout_seconds=float(os.getenv("OPENAI_TIMEOUT_SECONDS", "90")),
        ),
        glm=ProviderConfig(
            name="GLM",
            api_key=os.getenv("GLM_API_KEY"),
            base_url=os.getenv("GLM_BASE_URL", "https://api.z.ai/api/paas/v4"),
            model=os.getenv("GLM_MODEL", "glm-5.1"),
            api_kind=os.getenv("GLM_API_KIND", "chat_completions"),
            reasoning_effort=os.getenv("GLM_REASONING_EFFORT"),
            timeout_seconds=float(os.getenv("GLM_TIMEOUT_SECONDS", "30")),
        ),
        gemini=ProviderConfig(
            name="Gemini",
            api_key=os.getenv("GEMINI_API_KEY"),
            base_url=os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"),
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            api_kind=os.getenv("GEMINI_API_KIND", "gemini"),
            reasoning_effort=os.getenv("GEMINI_EFFORT"),
            timeout_seconds=float(os.getenv("GEMINI_TIMEOUT_SECONDS", "45")),
        ),
        cors_origins=origins,
    )
