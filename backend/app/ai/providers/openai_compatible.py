"""Any service with an OpenAI-style /chat/completions endpoint (Groq, Mistral, OpenRouter, and others)."""

import json
import time
from dataclasses import dataclass, field
from typing import Iterator

import httpx

from app.ai.providers.base import LLMError, LLMProvider

RETRYABLE = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class Spec:
    id: str
    label: str
    base_url: str
    context_tokens: int
    output_tokens: int
    extra: dict = field(default_factory=dict)  # optional request fields, dropped if rejected
    data_note: str = ""


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, spec: Spec, api_key: str, model: str, client: httpx.Client, retries: int = 0, sleep=time.sleep):
        self.spec = spec
        self.name, self.label = spec.id, spec.label
        self.context_tokens = spec.context_tokens
        self.model = model.strip()
        self.key = api_key.strip()
        self.base_url = spec.base_url.rstrip("/")
        self.client, self.retries, self.sleep = client, retries, sleep

    @property
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"}

    def _error(self, response: httpx.Response) -> LLMError:
        try:
            body = response.json()
            error = body.get("error", body)
            detail = error.get("message") or error.get("detail") if isinstance(error, dict) else error
        except (ValueError, AttributeError):
            detail = ""
        detail = str(detail or "").replace(self.key, "[key]")[:300]
        code = response.status_code
        if code in (401, 403):
            return LLMError("auth", f"{self.label} rejected the API key or access to the model. {detail}", 502)
        if code == 402:
            return LLMError("quota", f"{self.label} has no remaining credit on this key. {detail}", 429)
        if code == 404:
            return LLMError("bad_model", f"{self.label} model '{self.model}' was not found. {detail}", 502)
        if code == 413 or (code == 400 and any(w in detail.lower() for w in ("context length", "too large", "maximum context"))):
            return LLMError("too_large", f"The request is too large for {self.label}. {detail}", 413)
        if code == 429:
            header = response.headers.get("retry-after", "")
            wait = float(header) if header.replace(".", "", 1).isdigit() else 0
            return LLMError("rate_limit", f"{self.label} rate limit reached. Wait a moment and retry.", 429, wait)
        if code >= 500:
            return LLMError("unavailable", f"{self.label} is temporarily unavailable.", 502)
        return LLMError("bad_request", f"{self.label} rejected the request ({code}). {detail}", 502)

    def _body(self, system: str, messages: list[dict], max_tokens: int, **more) -> dict:
        return {"model": self.model, "messages": [{"role": "system", "content": system}, *messages],
                "max_tokens": max_tokens, **self.spec.extra, **more}

    def _post(self, body: dict) -> dict:
        for attempt in range(self.retries + 1):
            try:
                response = self.client.post(f"{self.base_url}/chat/completions", json=body, headers=self._headers)
            except httpx.TimeoutException as exc:
                if attempt == self.retries:
                    raise LLMError("timeout", f"{self.label} did not respond in time.", 504) from exc
                self.sleep(2**attempt)
                continue
            except httpx.HTTPError as exc:
                if attempt == self.retries:
                    raise LLMError("network", f"Could not reach {self.label}. Check the server's network connection.") from exc
                self.sleep(2**attempt)
                continue
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError as exc:
                    raise LLMError("bad_response", f"{self.label} returned an unreadable response.") from exc
            if response.status_code in RETRYABLE and attempt < self.retries:
                self.sleep(min(2**attempt, 10))
                continue
            raise self._error(response)
        raise LLMError("unavailable", f"{self.label} request failed.")

    def generate_json(self, system: str, prompt: str, schema: dict) -> str:
        message = (f"{prompt}\n\nRespond with one JSON object, and nothing else, matching this JSON schema:\n"
                   f"{json.dumps(schema, separators=(',', ':'))}")
        body = self._body(system, [{"role": "user", "content": message}], self.spec.output_tokens,
                          response_format={"type": "json_object"})
        try:
            payload = self._post(body)
        except LLMError as exc:
            if exc.code != "bad_request":
                raise
            # Not every model accepts JSON mode or the optional fields; the prompt still asks for JSON.
            for name in ("response_format", *self.spec.extra):
                body.pop(name, None)
            payload = self._post(body)
        try:
            choice = payload["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMError("bad_response", f"{self.label} returned an unexpected response.") from exc
        if choice.get("finish_reason") == "length":
            raise LLMError("too_large", f"The answer from {self.label} was cut off. Select a smaller piece of code.", 413)
        if not text.strip():
            raise LLMError("empty", f"{self.label} returned no text.")
        return text

    def stream(self, system: str, messages: list[dict]) -> Iterator[str]:
        body = self._body(system, messages, self.spec.output_tokens, stream=True)
        dropped = False
        while True:
            produced, finish, done = False, "", False
            try:
                with self.client.stream("POST", f"{self.base_url}/chat/completions", json=body, headers=self._headers) as response:
                    if response.status_code != 200:
                        response.read()
                        if response.status_code == 400 and self.spec.extra and not dropped:
                            for name in self.spec.extra:
                                body.pop(name, None)
                            dropped = True
                            continue
                        raise self._error(response)
                    for line in response.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            done = True
                            break
                        try:
                            payload = json.loads(data)
                        except ValueError:
                            continue
                        if "error" in payload:
                            raise LLMError("unavailable", f"{self.label} reported an error while streaming.")
                        for choice in payload.get("choices") or []:
                            finish = choice.get("finish_reason") or finish
                            text = (choice.get("delta") or {}).get("content")
                            if text:
                                produced = True
                                yield text
            except httpx.TimeoutException as exc:
                raise LLMError("timeout", f"{self.label} did not respond in time.", 504) from exc
            except httpx.HTTPError as exc:
                raise LLMError("network", f"The connection to {self.label} was interrupted.") from exc
            if not produced:
                raise LLMError("empty", f"{self.label} returned no text.")
            if finish == "length":
                yield "\n\n_The answer reached the length limit._"
            elif not finish and not done:
                raise LLMError("interrupted", "The response stream ended early.")
            return

    def ping(self) -> None:
        """A tiny real request: model lists do not always check the key."""
        self._post(self._body("Reply with the word ok.", [{"role": "user", "content": "ok"}], 64))
