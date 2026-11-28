"""Provider-neutral LLM interface. Add a provider by implementing LLMProvider."""

from abc import ABC, abstractmethod
from typing import Iterator


class LLMError(Exception):
    def __init__(self, code: str, message: str, status: int = 502, retry_after: float = 0):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.retry_after = retry_after  # seconds, when the provider says


class LLMProvider(ABC):
    name: str
    model: str
    label: str = ""
    context_tokens: int = 24_000  # how much project material fits in one request

    @abstractmethod
    def generate_json(self, system: str, prompt: str, schema: dict) -> str:
        """Return the model's raw JSON text for a response matching `schema`."""

    @abstractmethod
    def stream(self, system: str, messages: list[dict]) -> Iterator[str]:
        """messages: [{'role': 'user'|'assistant', 'content': str}] -> text chunks."""

    @abstractmethod
    def ping(self) -> None:
        """Raise LLMError if the key or model does not work."""
