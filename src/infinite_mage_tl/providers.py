"""Multi-provider LLM API client using Python standard library (Gemini, OpenAI, DeepSeek, Claude)."""

from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import Settings

try:
    import certifi
except ImportError:  # pragma: no cover
    certifi = None


@dataclass(frozen=True)
class LLMResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


class ProviderError(RuntimeError):
    """Raised when an LLM provider call fails permanently."""


def _ssl_context() -> ssl.SSLContext:
    if certifi is not None:
        return ssl.create_default_context(cafile=certifi.where())
    return ssl.create_default_context()


def _http_post_json(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    max_retries: int = 4,
    timeout: int = 180,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **headers}

    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            retryable = exc.code in (429, 500, 502, 503, 504)
            last_err = ProviderError(f"HTTP {exc.code}: {err_body[:500]}")
            if not retryable or attempt == max_retries:
                raise last_err from exc
            wait = min(60.0, (2 ** attempt) * 2.5)
            print(f"  [retry {attempt + 1}/{max_retries}] HTTP {exc.code}, menunggu {wait:.1f}s...")
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_err = ProviderError(f"Koneksi gagal: {exc}")
            if attempt == max_retries:
                raise last_err from exc
            wait = min(45.0, (2 ** attempt) * 2.0)
            print(f"  [retry {attempt + 1}/{max_retries}] Koneksi bermasalah, menunggu {wait:.1f}s...")
            time.sleep(wait)

    raise last_err or ProviderError("Permintaan LLM gagal tanpa detail.")


class BaseProvider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def complete(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        raise NotImplementedError


class GeminiProvider(BaseProvider):
    def complete(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        api_key = self.settings.gemini_api_key
        if not api_key:
            raise ProviderError("GEMINI_API_KEY belum diisi di file .env")

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.model}:generateContent?key={api_key}"
        )
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": self.settings.temperature,
                "maxOutputTokens": 16384,
            },
            # Permissive safety thresholds for fantasy action/battle scenes in novels
            "safetySettings": [
                {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_ONLY_HIGH"},
                {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_ONLY_HIGH"},
                {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_ONLY_HIGH"},
                {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_ONLY_HIGH"},
            ],
        }
        data = _http_post_json(url, headers={}, payload=payload, max_retries=self.settings.max_retries)
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError(f"Gemini tidak mengembalikan kandidat teks: {json.dumps(data)[:400]}")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            finish = candidates[0].get("finishReason", "UNKNOWN")
            raise ProviderError(f"Output Gemini kosong (finishReason={finish}).")
        usage = data.get("usageMetadata", {})
        return LLMResponse(
            text=text,
            input_tokens=int(usage.get("promptTokenCount", 0)),
            output_tokens=int(usage.get("candidatesTokenCount", 0)),
            model=self.settings.model,
        )


class OpenAICompatibleProvider(BaseProvider):
    def __init__(self, settings: Settings, base_url: str, api_key: str, key_name: str) -> None:
        super().__init__(settings)
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.key_name = key_name

    def complete(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        if not self.api_key:
            raise ProviderError(f"{self.key_name} belum diisi di file .env")

        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "temperature": self.settings.temperature,
            "max_tokens": self.settings.max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if self.settings.reasoning_effort:
            payload["reasoning_effort"] = self.settings.reasoning_effort
        data = _http_post_json(url, headers=headers, payload=payload, max_retries=self.settings.max_retries)
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(f"Respons API kosong: {json.dumps(data)[:400]}")
        choice = choices[0]
        text = (choice.get("message", {}).get("content") or "").strip()
        usage = data.get("usage", {})
        if not text:
            finish = choice.get("finish_reason", "unknown")
            r_tok = usage.get("completion_tokens_details", {}).get("reasoning_tokens", 0)
            raise ProviderError(
                f"Model mengembalikan teks kosong (finish_reason={finish}, reasoning_tokens={r_tok}). "
                "Coba set TRANSLATOR_REASONING_EFFORT=none atau perbesar TRANSLATOR_MAX_TOKENS di .env."
            )
        return LLMResponse(
            text=text,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
            model=self.settings.model,
        )


class ClaudeProvider(BaseProvider):
    def complete(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        api_key = self.settings.anthropic_api_key
        if not api_key:
            raise ProviderError("ANTHROPIC_API_KEY belum diisi di file .env")

        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "max_tokens": 8192,
            "temperature": self.settings.temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        data = _http_post_json(url, headers=headers, payload=payload, max_retries=self.settings.max_retries)
        blocks = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        if not text:
            raise ProviderError(f"Output Claude kosong: {json.dumps(data)[:400]}")
        usage = data.get("usage", {})
        return LLMResponse(
            text=text,
            input_tokens=int(usage.get("input_tokens", 0)),
            output_tokens=int(usage.get("output_tokens", 0)),
            model=self.settings.model,
        )


def create_provider(settings: Settings) -> BaseProvider:
    p = settings.provider
    if p == "gemini":
        return GeminiProvider(settings)
    if p == "openai":
        return OpenAICompatibleProvider(
            settings,
            base_url="https://api.openai.com/v1",
            api_key=settings.openai_api_key,
            key_name="OPENAI_API_KEY",
        )
    if p == "deepseek":
        return OpenAICompatibleProvider(
            settings,
            base_url="https://api.deepseek.com/v1",
            api_key=settings.deepseek_api_key,
            key_name="DEEPSEEK_API_KEY",
        )
    if p == "claude":
        return ClaudeProvider(settings)
    if p == "openai_compatible":
        return OpenAICompatibleProvider(
            settings,
            base_url=settings.openai_compat_base_url,
            api_key=settings.openai_compat_api_key,
            key_name="OPENAI_COMPAT_API_KEY",
        )
    raise ProviderError(
        f"Provider tidak dikenal: '{p}'. Pilihan: gemini, openai, deepseek, claude, openai_compatible"
    )
