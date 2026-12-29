"""Factory mapping configured providers to async HTTP adapters."""

from __future__ import annotations

import os

import httpx

from epistemic_bench.config import ModelRegistry, ProviderConfig
from epistemic_bench.providers.base import ProviderAdapter, ProviderError
from epistemic_bench.providers.gemini import GeminiProviderAdapter
from epistemic_bench.providers.openai_compat import OpenAICompatibleAdapter


def build_provider_adapter(
    provider_name: str,
    registry: ModelRegistry,
    *,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> ProviderAdapter:
    if provider_name not in registry.providers:
        raise ProviderError(f"Unknown provider '{provider_name}'")

    pcfg: ProviderConfig = registry.providers[provider_name]
    resolved_key = (api_key if api_key is not None else os.getenv(pcfg.env_var, "")).strip()
    if not resolved_key:
        raise ProviderError(
            f"Missing API key for provider '{provider_name}'. "
            f"Set {pcfg.env_var} in your .env file before running real sweeps."
        )

    if provider_name == "gemini":
        return GeminiProviderAdapter(api_key=resolved_key, base_url=pcfg.base_url, client=client)
    if provider_name in ("groq", "openrouter"):
        return OpenAICompatibleAdapter(
            api_key=resolved_key,
            base_url=pcfg.base_url,
            provider_name=provider_name,
            client=client,
        )
    raise ProviderError(f"No adapter implemented for provider '{provider_name}'")
