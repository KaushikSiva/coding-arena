from __future__ import annotations

from pydantic import BaseModel, Field


class RunRequest(BaseModel):
    question_count: int = Field(default=5, ge=1, le=10)
    language: str = Field(default="python", max_length=120)
    difficulty: str = Field(default="mixed", max_length=120)
    instructions: str = Field(default="", max_length=4000)
