"""Which AI providers are configured, built from backend/.env."""

from functools import lru_cache

import httpx

from app.ai.providers.base import LLMError, LLMProvider
from app.ai.providers.gemini import GeminiProvider
from app.ai.providers.openai_compatible import OpenAICompatibleProvider, Spec
from app.core.config import NOT_CONFIGURED, Settings


def specs(settings: Settings) -> dict[str, Spec]:
    cap = settings.ai_max_context_tokens
    low_effort = {"reasoning_effort": "low"}
    return {
        # Groq's free plan counts input plus output against 8,000 tokens a minute, so requests stay small.
        "groq": Spec("groq", "Groq", "https://api.groq.com/openai/v1", min(cap, settings.groq_context_tokens), 3000, low_effort),
        "cerebras": Spec("cerebras", "Cerebras", "https://api.cerebras.ai/v1", min(cap, 16_000), 6000, low_effort),
        "mistral": Spec("mistral", "Mistral", "https://api.mistral.ai/v1", min(cap, 24_000), 8000),
        "openrouter": Spec("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", min(cap, 24_000), 8000),
        "nvidia": Spec("nvidia", "NVIDIA", "https://integrate.api.nvidia.com/v1", min(cap, 24_000), 8000),
        "custom": Spec("custom", settings.custom_ai_name.strip() or "Custom provider", settings.custom_ai_base_url.strip(),
                       min(cap, settings.custom_ai_context_tokens), 4000),
    }


@lru_cache(maxsize=4)
def _client(timeout: float) -> httpx.Client:
    """Shared so that connections are reused between requests."""
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=10))


def build_providers(settings: Settings, client: httpx.Client | None = None) -> list[LLMProvider]:
    keys = settings.configured_providers
    if not keys:
        raise LLMError("not_configured", NOT_CONFIGURED, 503)
    client = client or _client(settings.ai_timeout_seconds)
    # With several providers, moving to the next one is faster than waiting and retrying.
    retries = 0 if len(keys) > 1 else settings.ai_max_retries
    available = specs(settings)
    providers: list[LLMProvider] = []
    for name, (key, model) in keys.items():
        if name == "gemini":
            providers.append(GeminiProvider(settings, client, retries=retries))
        else:
            providers.append(OpenAICompatibleProvider(available[name], key, model, client, retries))
    return providers
