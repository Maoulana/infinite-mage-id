"""Project configuration and .env loader (zero external dependencies)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
SOURCE_DIR = ROOT_DIR / "source"
CONFIG_DIR = ROOT_DIR / "config"
TRANSLATED_DIR = ROOT_DIR / "translated"
CHAPTERS_OUT_DIR = TRANSLATED_DIR / "chapters"
EPUB_OUT_DIR = TRANSLATED_DIR / "epub"
SEASONS_OUT_DIR = TRANSLATED_DIR / "epub_seasons"
COVERS_DIR = ROOT_DIR / "assets" / "covers"
GLOSSARY_PATH = CONFIG_DIR / "glossary.json"
VOLUMES_PATH = CONFIG_DIR / "volumes.json"

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4.1-mini",
    "deepseek": "deepseek-chat",
    "claude": "claude-sonnet-4-20250514",
    "openai_compatible": "llama3.1",
}


def load_dotenv(env_path: Path | None = None) -> dict[str, str]:
    """Load key=value pairs from .env into os.environ (without overwriting existing env vars)."""
    path = env_path or (ROOT_DIR / ".env")
    loaded: dict[str, str] = {}
    if not path.exists():
        return loaded

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and ((value[0] == '"' and value[-1] == '"') or (value[0] == "'" and value[-1] == "'")):
            value = value[1:-1]
        loaded[key] = value
        os.environ.setdefault(key, value)
    return loaded


@dataclass
class Settings:
    provider: str
    model: str
    source_mode: str
    temperature: float
    max_tokens: int
    reasoning_effort: str
    max_chars_per_chunk: int
    delay_seconds: float
    max_retries: int
    gemini_api_key: str
    openai_api_key: str
    deepseek_api_key: str
    anthropic_api_key: str
    openai_compat_base_url: str
    openai_compat_api_key: str

    @classmethod
    def from_env(
        cls,
        provider_override: str | None = None,
        model_override: str | None = None,
        source_override: str | None = None,
    ) -> "Settings":
        load_dotenv()
        provider = (provider_override or os.getenv("TRANSLATOR_PROVIDER") or "gemini").strip().lower()
        model = (model_override or os.getenv("TRANSLATOR_MODEL") or DEFAULT_MODELS.get(provider, "")).strip()
        source_mode = (source_override or os.getenv("TRANSLATOR_SOURCE") or "korean").strip().lower()
        return cls(
            provider=provider,
            model=model,
            source_mode=source_mode,
            temperature=float(os.getenv("TRANSLATOR_TEMPERATURE") or "0.35"),
            max_tokens=int(os.getenv("TRANSLATOR_MAX_TOKENS") or "8192"),
            reasoning_effort=(os.getenv("TRANSLATOR_REASONING_EFFORT") or "").strip().lower(),
            max_chars_per_chunk=int(os.getenv("TRANSLATOR_MAX_CHARS_PER_CHUNK") or "7500"),
            delay_seconds=float(os.getenv("TRANSLATOR_DELAY_SECONDS") or "1.0"),
            max_retries=int(os.getenv("TRANSLATOR_MAX_RETRIES") or "4"),
            gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip(),
            openai_api_key=(os.getenv("OPENAI_API_KEY") or "").strip(),
            deepseek_api_key=(os.getenv("DEEPSEEK_API_KEY") or "").strip(),
            anthropic_api_key=(os.getenv("ANTHROPIC_API_KEY") or "").strip(),
            openai_compat_base_url=(os.getenv("OPENAI_COMPAT_BASE_URL") or "http://localhost:11434/v1").strip().rstrip("/"),
            openai_compat_api_key=(os.getenv("OPENAI_COMPAT_API_KEY") or "ollama").strip(),
        )
