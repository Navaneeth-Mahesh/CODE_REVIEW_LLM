from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

NOT_CONFIGURED = ("AI is not configured. Add GEMINI_API_KEY (or another provider's API key) to backend/.env "
                  "and restart the backend.")


def usable_key(value: str) -> bool:
    key = value.strip()
    return bool(key) and key != "your_api_key_here"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    ai_thinking_level: str = "low"  # Gemini 3: low (fastest), medium or high

    # Additional providers. Each is used as soon as its key is set.
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_context_tokens: int = 3000
    mistral_api_key: str = ""
    mistral_model: str = "mistral-small-latest"
    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/free"
    nvidia_api_key: str = ""
    nvidia_model: str = "openai/gpt-oss-20b"
    cerebras_api_key: str = ""
    cerebras_model: str = "gpt-oss-120b"
    # Any other OpenAI-compatible service.
    custom_ai_name: str = ""
    custom_ai_api_key: str = ""
    custom_ai_base_url: str = ""
    custom_ai_model: str = ""
    custom_ai_context_tokens: int = 16_000

    ai_provider_order: str = "gemini,groq,cerebras,mistral,openrouter,nvidia,custom"
    ai_hedge_seconds: float = 8  # also ask a second provider if the first is slower than this; 0 disables
    ai_timeout_seconds: float = 60
    ai_max_retries: int = 2  # used when only one provider is configured
    ai_max_context_tokens: int = 30_000
    ai_requests_per_minute: int = 20

    database_url: str = "sqlite:///./codeclarity.db"

    max_upload_mb: int = 50
    max_uncompressed_mb: int = 100
    max_files: int = 3000
    max_file_kb: int = 512
    retention_hours: int = 72

    semgrep_path: str = ""
    semgrep_timeout_seconds: int = 120
    enable_osv: bool = True

    allowed_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000"
    )
    cookie_secure: bool = False

    @property
    def configured_providers(self) -> dict[str, tuple[str, str]]:
        """{provider id: (key, model)} for every provider with a key, in the preferred order."""
        found = {
            name: (getattr(self, f"{name}_api_key").strip(), getattr(self, f"{name}_model").strip())
            for name in ("gemini", "groq", "cerebras", "mistral", "openrouter", "nvidia")
            if usable_key(getattr(self, f"{name}_api_key")) and getattr(self, f"{name}_model").strip()
        }
        if self.custom_ai_base_url.strip() and self.custom_ai_model.strip() and usable_key(self.custom_ai_api_key):
            found["custom"] = (self.custom_ai_api_key.strip(), self.custom_ai_model.strip())
        wanted = [n.strip().lower() for n in self.ai_provider_order.split(",") if n.strip()]
        order = [n for n in wanted if n in found] + [n for n in found if n not in wanted]
        return {name: found[name] for name in dict.fromkeys(order)}

    @property
    def ai_configured(self) -> bool:
        return bool(self.configured_providers)

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
