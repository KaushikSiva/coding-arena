from __future__ import annotations

from typing import Any

import httpx

from .config import ProviderConfig


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, config: ProviderConfig):
        self.config = config

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int = 6000,
        temperature: float = 0.2,
    ) -> str:
        if not self.config.configured:
            raise LLMError(f"{self.config.name} is missing an API key or model.")

        api_kind = self.config.api_kind.lower().strip()
        if api_kind == "responses":
            return await self._responses(messages, max_output_tokens=max_output_tokens)
        if api_kind in {"chat", "chat_completions", "chat.completions"}:
            return await self._chat_completions(
                messages,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
            )
        if api_kind in {"gemini", "gemini_generate_content", "generate_content"}:
            return await self._gemini_generate_content(
                messages,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
            )
        raise LLMError(f"Unsupported {self.config.name} API kind: {self.config.api_kind}")

    async def _responses(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
    ) -> str:
        instructions = "\n\n".join(item["content"] for item in messages if item["role"] == "system")
        input_messages = [
            {"role": item["role"], "content": item["content"]}
            for item in messages
            if item["role"] != "system"
        ]
        payload: dict[str, Any] = {
            "model": self.config.model,
            "input": input_messages,
            "max_output_tokens": max_output_tokens,
        }
        if instructions:
            payload["instructions"] = instructions
        if self.config.reasoning_effort:
            payload["reasoning"] = {"effort": self.config.reasoning_effort}

        data = await self._post("/responses", payload)
        output_text = data.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text

        chunks: list[str] = []
        for item in data.get("output", []):
            for content in item.get("content", []):
                if content.get("type") in {"output_text", "text"} and content.get("text"):
                    chunks.append(content["text"])
        if chunks:
            return "\n".join(chunks)
        raise LLMError(f"{self.config.name} returned no readable text.")

    async def _chat_completions(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ) -> str:
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_output_tokens,
        }
        data = await self._post("/chat/completions", payload)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.config.name} returned an unexpected response shape.") from exc

    async def _gemini_generate_content(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ) -> str:
        system = "\n\n".join(item["content"] for item in messages if item["role"] == "system")
        user_text = "\n\n".join(item["content"] for item in messages if item["role"] != "system")
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            },
        }
        if system:
            payload["system_instruction"] = {"parts": [{"text": system}]}

        data = await self._post(
            f"/models/{self.config.model}:generateContent",
            payload,
            headers={
                "x-goog-api-key": self.config.api_key or "",
                "Content-Type": "application/json",
            },
        )
        chunks: list[str] = []
        for candidate in data.get("candidates", []):
            content = candidate.get("content", {})
            for part in content.get("parts", []):
                if part.get("text"):
                    chunks.append(part["text"])
        if chunks:
            return "\n".join(chunks)
        raise LLMError(f"{self.config.name} returned no readable text.")

    async def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.config.base_url.rstrip('/')}{path}"
        request_headers = headers or {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        timeout_seconds = self.config.timeout_seconds
        timeout = httpx.Timeout(timeout_seconds, connect=min(20.0, timeout_seconds))
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(url, json=payload, headers=request_headers)
        except httpx.TimeoutException as exc:
            raise LLMError(f"{self.config.name} API timed out after {timeout_seconds:g} seconds.") from exc
        except httpx.RequestError as exc:
            raise LLMError(f"{self.config.name} API request failed: {exc}") from exc

        if response.status_code >= 400:
            detail = response.text[:1200]
            raise LLMError(f"{self.config.name} API error {response.status_code}: {detail}")
        return response.json()
