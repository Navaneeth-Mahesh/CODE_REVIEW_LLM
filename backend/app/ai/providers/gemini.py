"""Google Gemini over REST (generateContent). The key is sent only from the server."""

import json
import random
import re
import time
from typing import Iterator

import httpx

from app.ai.providers.base import LLMError, LLMProvider
from app.core.config import NOT_CONFIGURED, Settings, usable_key

RETRYABLE = {429, 500, 502, 503, 504}


class GeminiProvider(LLMProvider):
    name = "gemini"
    label = "Google Gemini"

    def __init__(self, settings: Settings, client: httpx.Client | None = None, sleep=time.sleep,
                 retries: int | None = None):
        if not usable_key(settings.gemini_api_key):
            raise LLMError("not_configured", NOT_CONFIGURED, 503)
        self.settings = settings
        self.retries = max(0, settings.ai_max_retries if retries is None else retries)
        self.context_tokens = settings.ai_max_context_tokens
        self.model = settings.gemini_model.strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", self.model):
            raise LLMError("bad_model", "GEMINI_MODEL contains invalid characters.", 503)
        self.client = client or httpx.Client(timeout=settings.ai_timeout_seconds)
        self.sleep = sleep

    def _url(self, method: str) -> str:
        return f"{self.settings.gemini_base_url}/models/{self.model}:{method}"

    @property
    def _headers(self) -> dict:
        return {"x-goog-api-key": self.settings.gemini_api_key.strip()}

    def _error(self, response: httpx.Response) -> LLMError:
        try:
            detail = response.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            detail = ""
        key = self.settings.gemini_api_key.strip()
        detail = detail.replace(key, "[key]")[:300]
        code = response.status_code
        if code in (401, 403) or (code == 400 and "api key" in detail.lower()):
            return LLMError("auth", f"Gemini rejected the API key. Check GEMINI_API_KEY. {detail}", 502)
        if code == 404:
            return LLMError("bad_model", f"Gemini model '{self.model}' was not found. Set GEMINI_MODEL. {detail}", 502)
        if code == 429:
            return LLMError("rate_limit", "Gemini rate limit or quota reached. Wait a moment and retry.", 429,
                            self._retry_after(response))
        if code in (400, 413) and "token" in detail.lower():
            return LLMError("too_large", "The request exceeds the model's token limit. Select less code.", 413)
        if code >= 500:
            return LLMError("unavailable", "Gemini is temporarily unavailable. Retry shortly.", 502)
        return LLMError("bad_request", f"Gemini rejected the request ({code}). {detail}", 502)

    @staticmethod
    def _retry_after(response: httpx.Response) -> float:
        header = response.headers.get("retry-after", "")
        if header.isdigit():
            return float(header)
        match = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', response.text)
        return float(match.group(1)) if match else 0

    def _delay(self, attempt: int, response: httpx.Response | None) -> float:
        if response is not None and (wait := self._retry_after(response)):
            return min(wait, 15)
        return min(2**attempt + random.random(), 10)

    def _generation_config(self, extra: dict, max_tokens: int) -> dict:
        config = {"maxOutputTokens": max_tokens, **extra}
        # Gemini 3 models think at "medium" unless told otherwise, which is much slower.
        level = self.settings.ai_thinking_level.strip().lower()
        if level and self.model.startswith("gemini-3"):
            config["thinkingConfig"] = {"thinkingLevel": level}
        return config

    def _post(self, body: dict) -> dict:
        retries = self.retries
        for attempt in range(retries + 1):
            try:
                response = self.client.post(self._url("generateContent"), json=body, headers=self._headers)
            except httpx.TimeoutException as exc:
                if attempt == retries:
                    raise LLMError("timeout", "Gemini did not respond in time.", 504) from exc
                self.sleep(self._delay(attempt, None))
                continue
            except httpx.HTTPError as exc:
                if attempt == retries:
                    raise LLMError("network", "Could not reach the Gemini API. Check the server's network connection.", 502) from exc
                self.sleep(self._delay(attempt, None))
                continue
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError as exc:
                    raise LLMError("bad_response", "Gemini returned an unreadable response.") from exc
            if response.status_code in RETRYABLE and attempt < retries:
                self.sleep(self._delay(attempt, response))
                continue
            raise self._error(response)
        raise LLMError("unavailable", "Gemini request failed.")

    @staticmethod
    def _text(payload: dict) -> tuple[str, str]:
        block = payload.get("promptFeedback", {}).get("blockReason")
        if block:
            raise LLMError("blocked", f"Gemini blocked this request ({block}).")
        candidates = payload.get("candidates") or []
        if not candidates:
            return "", ""
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return text, candidates[0].get("finishReason", "")

    def generate_json(self, system: str, prompt: str, schema: dict) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": f"{prompt}\n\nRespond with JSON matching this schema:\n{json.dumps(schema)}"}]}],
            "generationConfig": self._generation_config(
                {"responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}}, 16384),
        }
        try:
            payload = self._post(body)
        except LLMError as exc:
            if exc.code != "bad_request":
                raise
            # Older models use responseMimeType; the schema is already in the prompt.
            body["generationConfig"] = {"maxOutputTokens": 16384, "responseMimeType": "application/json"}
            payload = self._post(body)
        text, reason = self._text(payload)
        if reason == "MAX_TOKENS":
            raise LLMError("too_large", "The answer was cut off at the output limit. Select a smaller piece of code.", 413)
        if not text:
            raise LLMError("empty", f"Gemini returned no text ({reason or 'no candidates'}).")
        return text

    def stream(self, system: str, messages: list[dict]) -> Iterator[str]:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages
            ],
            "generationConfig": self._generation_config({}, 8192),
        }
        retries = self.retries
        attempt = -1
        while attempt < retries:
            attempt += 1
            produced = False
            try:
                with self.client.stream(
                    "POST", self._url("streamGenerateContent"), params={"alt": "sse"}, json=body, headers=self._headers
                ) as response:
                    if response.status_code != 200:
                        response.read()
                        if response.status_code == 400 and "thinkingConfig" in body["generationConfig"]:
                            del body["generationConfig"]["thinkingConfig"]
                            attempt -= 1  # same attempt, without the optional setting
                            continue
                        if response.status_code in RETRYABLE and attempt < retries:
                            self.sleep(self._delay(attempt, response))
                            continue
                        raise self._error(response)
                    finish = ""
                    for line in response.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            payload = json.loads(line[5:].strip())
                        except ValueError:
                            continue
                        if "error" in payload:
                            raise LLMError("unavailable", "Gemini reported an error while streaming.")
                        text, reason = self._text(payload)
                        finish = reason or finish
                        if text:
                            produced = True
                            yield text
                    if not produced:
                        raise LLMError("empty", f"Gemini returned no text ({finish or 'empty stream'}).")
                    if finish == "MAX_TOKENS":
                        yield "\n\n_The answer reached the length limit._"
                    elif not finish:
                        raise LLMError("interrupted", "The response stream ended early.")
                    return
            except httpx.HTTPError as exc:
                if produced or attempt == retries:
                    raise LLMError("network", "The connection to Gemini was interrupted.") from exc
                self.sleep(self._delay(attempt, None))
        raise LLMError("unavailable", "Gemini request failed.")

    def ping(self) -> None:
        try:
            response = self.client.get(f"{self.settings.gemini_base_url}/models/{self.model}", headers=self._headers)
        except httpx.HTTPError as exc:
            raise LLMError("network", "Could not reach the Gemini API. Check the server's network connection.") from exc
        if response.status_code != 200:
            raise self._error(response)
