"""Makes several AI providers work as one: spreads parallel work, fails over, and races slow requests."""

import logging
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Callable, Iterator, TypeVar

from app.ai.providers.base import LLMError, LLMProvider

log = logging.getLogger("codeclarity.ai")
R = TypeVar("R")

# How long a provider is moved to the back of the queue after each kind of failure, in seconds.
COOLDOWN = {"rate_limit": 45, "quota": 600, "auth": 600, "bad_model": 600, "unavailable": 20, "timeout": 30, "network": 20}


class Health:
    """Shared between requests, so a rate-limited provider is not tried first again straight away."""

    def __init__(self):
        self.lock = threading.Lock()
        self.busy: dict[str, int] = {}
        self.until: dict[str, float] = {}
        self.error: dict[str, str] = {}

    def reset(self):
        with self.lock:
            self.busy.clear()
            self.until.clear()
            self.error.clear()


health = Health()
_pool = ThreadPoolExecutor(max_workers=24, thread_name_prefix="ai")


class AIRouter:
    def __init__(self, providers: list[LLMProvider], hedge_seconds: float = 0, state: Health = health):
        if not providers:
            raise ValueError("At least one provider is required.")
        self.providers, self.hedge_seconds, self.state = providers, hedge_seconds, state

    @property
    def signature(self) -> list[str]:
        """Identifies the configuration, for the answer cache."""
        return sorted(f"{p.name}:{p.model}" for p in self.providers)

    def candidates(self, need: int = 0) -> list[LLMProvider]:
        """Best first: not cooling down, large enough, idle, then the configured order."""
        now = time.monotonic()
        with self.state.lock:
            def rank(item):
                index, p = item
                cooling = max(0.0, self.state.until.get(p.name, 0) - now)
                return (cooling > 0, need > p.context_tokens * 0.7, self.state.busy.get(p.name, 0), cooling, index)

            return [p for _, p in sorted(enumerate(self.providers), key=rank)]

    def _begin(self, p: LLMProvider):
        with self.state.lock:
            self.state.busy[p.name] = self.state.busy.get(p.name, 0) + 1

    def _end(self, p: LLMProvider):
        with self.state.lock:
            self.state.busy[p.name] = max(0, self.state.busy.get(p.name, 0) - 1)

    def _failed(self, p: LLMProvider, error: LLMError):
        seconds = max(COOLDOWN.get(error.code, 0), min(error.retry_after, 900))
        if len(self.providers) > 1:
            log.warning("AI provider %s failed (%s)", p.name, error.code)
        with self.state.lock:
            self.state.error[p.name] = error.message
            if seconds:
                self.state.until[p.name] = time.monotonic() + seconds

    def _succeeded(self, p: LLMProvider):
        with self.state.lock:
            self.state.until.pop(p.name, None)
            self.state.error.pop(p.name, None)

    def _attempt(self, p: LLMProvider, task: Callable[[LLMProvider], R]) -> R:
        try:
            result = task(p)
        except LLMError as exc:
            self._failed(p, exc)
            raise
        finally:
            self._end(p)
        self._succeeded(p)
        return result

    def _combined(self, errors: list[tuple[LLMProvider, LLMError]]) -> LLMError:
        if len(errors) == 1:
            return errors[0][1]
        detail = " | ".join(f"{p.label or p.name}: {e.message}" for p, e in errors)
        codes = {e.code for _, e in errors}
        status = 429 if codes <= {"rate_limit", "quota"} else errors[-1][1].status
        code = codes.pop() if len(codes) == 1 else "all_failed"
        return LLMError(code, f"All {len(errors)} AI providers failed. {detail}"[:900], status)

    def run(self, task: Callable[[LLMProvider], R], need: int = 0, hedge: bool = False) -> tuple[R, LLMProvider]:
        """Run `task` on the best provider, moving on if it fails.

        With `hedge`, a second provider is also started when the first has not answered after
        `hedge_seconds`, and whichever answers first wins.
        """
        queue = self.candidates(need)
        errors: list[tuple[LLMProvider, LLMError]] = []
        if not (hedge and self.hedge_seconds > 0 and len(queue) > 1):
            for p in queue:
                self._begin(p)
                try:
                    return self._attempt(p, task), p
                except LLMError as exc:
                    errors.append((p, exc))
            raise self._combined(errors)

        running = {}

        def start():
            p = queue.pop(0)
            self._begin(p)
            running[_pool.submit(self._attempt, p, task)] = p

        start()
        hedged = False
        while running:
            timeout = self.hedge_seconds if queue and not hedged else None
            done, _ = wait(running, timeout=timeout, return_when=FIRST_COMPLETED)
            if not done:
                hedged = True  # only ever one extra request, to spare free quotas
                start()
                continue
            for future in done:
                p = running.pop(future)
                try:
                    return future.result(), p
                except LLMError as exc:
                    errors.append((p, exc))
            if not running and queue:
                start()
        raise self._combined(errors)

    def open_stream(self, request: Callable[[LLMProvider], Iterator[str]]) -> tuple[LLMProvider, Iterator[str]]:
        """Start streaming from the first provider that produces text. No switching after that."""
        errors: list[tuple[LLMProvider, LLMError]] = []
        for p in self.candidates():
            self._begin(p)
            try:
                chunks = iter(request(p))
                first = next(chunks, None)
            except LLMError as exc:
                self._failed(p, exc)
                errors.append((p, exc))
                self._end(p)
                continue
            except BaseException:
                self._end(p)
                raise
            self._succeeded(p)

            def stream(p=p, first=first, chunks=chunks):
                try:
                    if first is not None:
                        yield first
                    yield from chunks
                except LLMError as exc:
                    self._failed(p, exc)
                    raise
                finally:
                    self._end(p)

            return p, stream()
        raise self._combined(errors)

    def status(self) -> list[dict]:
        now = time.monotonic()
        with self.state.lock:
            return [{"id": p.name, "label": p.label or p.name, "model": p.model,
                     "cooling_seconds": int(max(0, self.state.until.get(p.name, 0) - now))} for p in self.providers]
