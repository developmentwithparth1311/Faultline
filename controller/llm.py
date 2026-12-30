"""Provider-agnostic LLM JSON client."""

import asyncio
import json
import os
import re
from typing import Any

import httpx
from dotenv import load_dotenv

DEFAULT_TIMEOUT_S = 10.0

OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
GROQ_DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
OPENROUTER_DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


class LLMError(RuntimeError):
    """Base error raised when an LLM call fails or returns invalid JSON."""


class LLMTimeoutError(LLMError):
    """Raised when an LLM call exceeds the configured timeout."""


def _extract_json_dict(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from LLM text, stripping optional markdown fences."""
    text = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM returned invalid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise LLMError(f"Expected JSON object from LLM, got {type(parsed).__name__}")
    return parsed


class LLMClient:
    """Calls a configured LLM provider and returns a parsed JSON object."""

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        load_dotenv(override=True)
        self.provider = (provider or os.getenv("LLM_PROVIDER") or "openai").strip().lower()
        self.model = (model or os.getenv("LLM_MODEL") or "gpt-4o-mini").strip()
        self.api_key = (api_key if api_key is not None else os.getenv("LLM_API_KEY", "")).strip()
        self.base_url = (base_url or os.getenv("LLM_BASE_URL") or "").strip().rstrip("/")
        self.timeout_s = timeout_s

    async def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Request a JSON object completion within timeout_s seconds."""
        if not self.api_key and self.provider != "ollama":
            raise LLMError("LLM_API_KEY is not configured")

        try:
            return await asyncio.wait_for(
                self._dispatch(system_prompt, user_prompt),
                timeout=self.timeout_s,
            )
        except (asyncio.TimeoutError, httpx.TimeoutException) as exc:
            raise LLMTimeoutError(f"LLM request timed out after {self.timeout_s}s") from exc
        except LLMError:
            raise
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM HTTP error: {exc}") from exc
        except Exception as exc:
            raise LLMError(f"Unexpected LLM error: {exc}") from exc

    async def _dispatch(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        if self.provider in ("gemini", "google"):
            return await self._call_gemini(system_prompt, user_prompt)
        if self.provider == "anthropic":
            return await self._call_anthropic(system_prompt, user_prompt)
        return await self._call_openai_compatible(system_prompt, user_prompt)

    async def _call_openai_compatible(
        self, system_prompt: str, user_prompt: str
    ) -> dict[str, Any]:
        if self.base_url:
            base = self.base_url
        elif self.provider == "groq":
            base = GROQ_DEFAULT_BASE_URL
        elif self.provider == "openrouter":
            base = OPENROUTER_DEFAULT_BASE_URL
        elif self.provider == "ollama":
            base = "http://localhost:11434/v1"
        else:
            base = OPENAI_DEFAULT_BASE_URL

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
        }

        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(f"{base}/chat/completions", headers=headers, json=payload)
            if resp.status_code >= 400:
                raise LLMError(f"LLM provider error {resp.status_code}: {resp.text[:200]}")
            data = resp.json()

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected OpenAI response structure: {exc}") from exc
        return _extract_json_dict(content)

    async def _call_gemini(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.2,
            },
        }
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(url, params={"key": self.api_key}, json=payload)
            if resp.status_code >= 400:
                raise LLMError(f"Gemini error {resp.status_code}: {resp.text[:200]}")
            data = resp.json()

        try:
            content = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected Gemini response structure: {exc}") from exc
        return _extract_json_dict(content)

    async def _call_anthropic(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": 512,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
            "temperature": 0.2,
        }
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise LLMError(f"Anthropic error {resp.status_code}: {resp.text[:200]}")
            data = resp.json()

        try:
            content = data["content"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected Anthropic response structure: {exc}") from exc
        return _extract_json_dict(content)
