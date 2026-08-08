"""Pluggable LLM provider layer.

Default provider is "heuristic": a deterministic, offline, zero-dependency
text engine, so Oorigoo runs fully free with no API keys and no third-party
licensing exposure out of the box. "ollama" (local, open-source models) and
"openai" / "anthropic" (bring-your-own-key) are optional drop-in upgrades
for higher-quality reasoning -- nothing in the app requires them.
"""
from __future__ import annotations

import re

from app.core import config


class LLMProvider:
    def complete(self, prompt: str, context: str = "") -> str:
        raise NotImplementedError


class HeuristicProvider(LLMProvider):
    """Rule-based summarizer/reasoner. No network calls, no model weights."""

    def complete(self, prompt: str, context: str = "") -> str:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", context) if s.strip()]
        top = sentences[:5] if sentences else ["No supporting context was available."]
        bullet_points = "\n".join(f"- {s}" for s in top)
        return f"{prompt.strip()}\n{bullet_points}"


class OllamaProvider(LLMProvider):
    """Local, free, open-source models served by Ollama (https://ollama.com)."""

    def complete(self, prompt: str, context: str = "") -> str:
        import requests

        full_prompt = f"{prompt}\n\nContext:\n{context}" if context else prompt
        resp = requests.post(
            f"{config.OLLAMA_BASE_URL}/api/generate",
            json={"model": config.OLLAMA_MODEL, "prompt": full_prompt, "stream": False},
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip()


class OpenAIProvider(LLMProvider):
    def complete(self, prompt: str, context: str = "") -> str:
        from openai import OpenAI

        client = OpenAI(api_key=config.OPENAI_API_KEY)
        full_prompt = f"{prompt}\n\nContext:\n{context}" if context else prompt
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": full_prompt}],
        )
        return resp.choices[0].message.content.strip()


class AnthropicProvider(LLMProvider):
    def complete(self, prompt: str, context: str = "") -> str:
        import anthropic

        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        full_prompt = f"{prompt}\n\nContext:\n{context}" if context else prompt
        resp = client.messages.create(
            model="claude-sonnet-5",
            max_tokens=1024,
            messages=[{"role": "user", "content": full_prompt}],
        )
        return resp.content[0].text.strip()


def get_provider() -> LLMProvider:
    provider = config.LLM_PROVIDER.lower()
    if provider == "ollama":
        return OllamaProvider()
    if provider == "openai":
        return OpenAIProvider()
    if provider == "anthropic":
        return AnthropicProvider()
    return HeuristicProvider()
