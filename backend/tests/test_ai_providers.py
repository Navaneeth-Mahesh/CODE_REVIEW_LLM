"""Several providers working together, against fake HTTP transports. No real AI service is called."""

import json
import threading
import time

import httpx
import pytest

from app.ai import analysis_engine
from app.ai.providers.base import LLMError, LLMProvider
from app.ai.providers.openai_compatible import OpenAICompatibleProvider
from app.ai.providers.registry import build_providers, specs
from app.ai.router import AIRouter, Health, health
from app.core.config import Settings
from app.schemas.ai import Explanation
from tests.conftest import analyse, upload

KEY = "test-key-abcdef123456"
NO_KEYS = {f"{n}_api_key": "" for n in ("gemini", "groq", "cerebras", "mistral", "openrouter", "nvidia", "custom_ai")}


@pytest.fixture(autouse=True)
def _fresh_health():
    health.reset()
    yield
    health.reset()


class Fake(LLMProvider):
    def __init__(self, name, reply="ok", error=None, delay=0.0, context=24_000):
        self.name = self.label = name
        self.model = f"{name}-model"
        self.reply, self.error, self.delay, self.context_tokens = reply, error, delay, context
        self.calls = 0

    def generate_json(self, system, prompt, schema):
        self.calls += 1
        time.sleep(self.delay)
        if self.error:
            raise LLMError(self.error, f"{self.name} {self.error}", 429 if self.error == "rate_limit" else 502)
        return self.reply

    def stream(self, system, messages):
        self.calls += 1
        if self.error:
            raise LLMError(self.error, f"{self.name} {self.error}")
        yield "Hello "
        yield f"from {self.name}"

    def ping(self):
        self.generate_json("", "", {})


def call(p):
    return p.generate_json("s", "p", {})


def router(*providers, hedge=0.0):
    return AIRouter(list(providers), hedge, Health())


def test_failover_and_cooldown():
    first, second = Fake("a", error="rate_limit"), Fake("b", "from b")
    r = router(first, second)
    assert r.run(call) == ("from b", second)
    assert r.run(call)[1] is second
    assert first.calls == 1  # cooling down, so not tried again first


def test_all_failed_message_names_each_provider():
    r = router(Fake("a", error="rate_limit"), Fake("b", error="rate_limit"))
    with pytest.raises(LLMError) as caught:
        r.run(call)
    assert caught.value.status == 429 and "a rate_limit" in caught.value.message and "b rate_limit" in caught.value.message


def test_slow_provider_is_raced():
    slow, fast = Fake("slow", "slow", delay=1.5), Fake("fast", "fast")
    started = time.monotonic()
    result, used = router(slow, fast, hedge=0.1).run(call, hedge=True)
    assert result == "fast" and used is fast and time.monotonic() - started < 1.0


def test_quick_answer_does_not_use_a_second_quota():
    first, second = Fake("a", "a"), Fake("b", "b")
    assert router(first, second, hedge=5).run(call, hedge=True)[1] is first
    assert second.calls == 0


def test_hedged_failure_moves_on_immediately():
    started = time.monotonic()
    result, _ = router(Fake("a", error="unavailable"), Fake("b", "b"), hedge=5).run(call, hedge=True)
    assert result == "b" and time.monotonic() - started < 1


def test_small_providers_are_skipped_for_large_requests():
    small, large = Fake("small", context=3000), Fake("large", context=30_000)
    assert router(small, large).candidates(need=10_000)[0] is large
    assert router(small, large).candidates(need=100)[0] is small


def test_parallel_work_is_spread_across_providers():
    providers = [Fake(n, n, delay=0.3) for n in ("a", "b", "c")]
    r, used = router(*providers), []
    threads = [threading.Thread(target=lambda: used.append(r.run(call)[0])) for _ in range(3)]
    started = time.monotonic()
    for t in threads:
        t.start()
        time.sleep(0.02)
    for t in threads:
        t.join()
    assert sorted(used) == ["a", "b", "c"] and time.monotonic() - started < 0.8


def test_stream_falls_back_before_the_first_text():
    used, chunks = router(Fake("a", error="auth"), Fake("b")).open_stream(lambda p: p.stream("s", []))
    assert used.name == "b" and "".join(chunks) == "Hello from b"


def test_only_providers_with_keys_are_used():
    settings = Settings(_env_file=None, **{**NO_KEYS, "groq_api_key": KEY, "mistral_api_key": "your_api_key_here",
                                           "openrouter_api_key": KEY, "ai_provider_order": "openrouter,groq"})
    assert [p.name for p in build_providers(settings)] == ["openrouter", "groq"]
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        build_providers(Settings(_env_file=None, **NO_KEYS))


def test_custom_provider_needs_url_key_and_model():
    values = {**NO_KEYS, "custom_ai_api_key": KEY, "custom_ai_base_url": "https://example.test/v1"}
    assert not Settings(_env_file=None, **values).ai_configured
    settings = Settings(_env_file=None, custom_ai_model="m", **values)
    assert [p.name for p in build_providers(settings)] == ["custom"]


def compatible(handler, name="groq", retries=0):
    spec = specs(Settings(_env_file=None))[name]
    return OpenAICompatibleProvider(spec, KEY, "the-model", httpx.Client(transport=httpx.MockTransport(handler)), retries, lambda _s: None)


def completion(text, finish="stop"):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}]}


def test_openai_compatible_request_shape():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=completion('{"what": "x"}'))

    assert compatible(handler).generate_json("system text", "prompt text", {"title": "T"}) == '{"what": "x"}'
    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert body["model"] == "the-model" and body["response_format"] == {"type": "json_object"}
    assert body["messages"][0] == {"role": "system", "content": "system text"} and '"title":"T"' in body["messages"][1]["content"]


def test_openai_compatible_drops_unsupported_options():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "response_format" in body:
            return httpx.Response(400, json={"error": {"message": "response_format is not supported"}})
        return httpx.Response(200, json=completion("{}"))

    compatible(handler).generate_json("s", "p", {})
    assert "response_format" not in bodies[1] and "reasoning_effort" not in bodies[1]


@pytest.mark.parametrize("status,code", [(401, "auth"), (402, "quota"), (404, "bad_model"), (413, "too_large"),
                                         (429, "rate_limit"), (503, "unavailable")])
def test_openai_compatible_errors_never_leak_the_key(status, code):
    provider = compatible(lambda _r: httpx.Response(status, json={"error": {"message": f"bad {KEY}"}}))
    with pytest.raises(LLMError) as caught:
        provider.generate_json("s", "p", {})
    assert caught.value.code == code and KEY not in caught.value.message


def test_openai_compatible_stream():
    events = [{"choices": [{"delta": {"content": "Hel"}}]}, {"choices": [{"delta": {"content": "lo"}, "finish_reason": "stop"}]}]
    text = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    provider = compatible(lambda _r: httpx.Response(200, text=text))
    assert "".join(provider.stream("s", [{"role": "user", "content": "q"}])) == "Hello"
    cut = compatible(lambda _r: httpx.Response(200, text=f"data: {json.dumps(events[0])}\n\n"))
    with pytest.raises(LLMError, match="ended early"):
        list(cut.stream("s", []))


# ------------------------------------------------------------------ untidy model output

@pytest.mark.parametrize("raw", [
    '```json\n{"what": "A"}\n```',
    '<think>hmm {"x": 1}</think>{"what": "A"}',
    'Here is the explanation:\n{"what": "A"}\nHope that helps.',
    '{"explanation": {"what": "A"}}',
    '{"what": "A", "why": null, "steps": ["first", {"description": "second"}], "inputs": "n", "related": [ "f" ],'
    ' "concepts": null, "problems": [{"line": "2", "severity": "High", "title": "Bug"}, {"title": "no line"}]}',
])
def test_imperfect_json_is_accepted(raw):
    assert analysis_engine.structured(Fake("a", raw), "p", Explanation).what == "A"


def test_repaired_values():
    raw = ('{"what": "A", "steps": ["first"], "inputs": "n", "problems": [{"line": "2", "severity": "High", "title": "Bug"},'
           ' {"title": "no line"}, "text"]}')
    answer = analysis_engine.structured(Fake("a", raw), "p", Explanation)
    assert answer.steps[0].detail == "first" and answer.inputs == ["n"]
    assert [(p.line, p.severity) for p in answer.problems] == [(2, "error")]


def test_plain_text_explanation_is_shown_with_a_note():
    text = "This function opens a database connection and returns it to the caller. " * 3
    answer = analysis_engine.structured(Fake("a", text), "p", Explanation)
    assert answer.what.startswith("This function") and "plain text" in answer.caveats[0]


# ------------------------------------------------------------------ through the API

def test_explanation_keeps_only_problems_inside_the_selection(client, project, monkeypatch):
    raw = json.dumps({"what": "w", "problems": [{"line": 6, "severity": "error", "title": "inside"},
                                                {"line": 99, "severity": "error", "title": "outside"}]})
    monkeypatch.setattr(analysis_engine, "get_provider", lambda: AIRouter([Fake("a", error="unavailable"), Fake("b", raw)]))
    response = client.post(f"/api/projects/{project}/explain", json={"kind": "selection", "path": "app/db.py", "start_line": 6, "end_line": 7})
    assert response.status_code == 200, response.text
    data = response.json()
    assert [p["title"] for p in data["explanation"]["problems"]] == ["inside"] and data["model"] == "b-model"


def test_results_are_available_while_ai_is_still_working(client, settings, monkeypatch):
    release = threading.Event()
    summary = json.dumps({"summary": "S", "purpose": "P", "what_it_does": [], "how_it_works": "H"})

    class Slow(Fake):
        def generate_json(self, system, prompt, schema):
            if schema["title"] == "ProjectSummary":
                return summary
            release.wait(10)
            return '{"suggestions": []}'

    monkeypatch.setattr(settings, "gemini_api_key", KEY)
    monkeypatch.setattr(analysis_engine, "get_provider", lambda: Slow("slow"))
    project_id = upload(client).json()["id"]
    client.post(f"/api/projects/{project_id}/analysis")
    try:
        for _ in range(200):
            state = client.get(f"/api/projects/{project_id}/analysis/status").json()
            result = client.get(f"/api/projects/{project_id}/analysis")
            if result.status_code == 200 and (result.json()["ai"] or {}).get("summary"):
                break
            time.sleep(0.05)
        assert state["status"] == "running" and state["progress"]["results_ready"] is True
        assert result.json()["metrics"]["functions"] > 0 and result.json()["ai"]["status"] == "running"
    finally:
        release.set()
    for _ in range(200):
        if client.get(f"/api/projects/{project_id}/analysis/status").json()["status"] != "running":
            break
        time.sleep(0.05)
    assert client.get(f"/api/projects/{project_id}/analysis").json()["ai"]["status"] == "completed"


def test_config_lists_providers_without_keys(client, settings, monkeypatch):
    for name, value in {"groq_api_key": KEY, "mistral_api_key": KEY}.items():
        monkeypatch.setattr(settings, name, value)
    response = client.get("/api/config")
    assert [p["id"] for p in response.json()["ai"]["providers"]] == ["groq", "mistral"]
    assert KEY not in response.text
