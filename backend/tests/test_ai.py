"""The Gemini client and AI features, exercised against a fake HTTP transport.

These tests check request construction, parsing, errors and safety. They do not call Google.
"""

import json

import httpx
import pytest

from app.ai import analysis_engine
from app.ai.providers.base import LLMError
from app.ai.providers.gemini import GeminiProvider

KEY = "test-key-123456"


def reply(text, finish="STOP"):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}]}


def provider(settings, handler, retries=2):
    configured = settings.model_copy(update={"gemini_api_key": KEY, "ai_max_retries": retries})
    return GeminiProvider(configured, httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _s: None)


EXPLANATION = {"what": "Connects.", "why": "Needed.", "steps": [{"title": "Open", "detail": "Opens a file."}],
               "related": [{"name": "x", "path": "invented/file.py"}]}


def fake_model(requests):
    def handler(request: httpx.Request):
        requests.append(request)
        body = json.loads(request.content)
        if "streamGenerateContent" in str(request.url):
            events = [reply("Hello ", ""), reply("from `app/db.py`.")]
            return httpx.Response(200, text="".join(f"data: {json.dumps(e)}\r\n\r\n" for e in events))
        schema = body["generationConfig"]["responseFormat"]["text"]["schema"]["title"]
        data = {
            "Explanation": EXPLANATION,
            "ProjectSummary": {"summary": "S", "purpose": "P", "what_it_does": ["a"], "how_it_works": "H",
                               "components": [{"name": "c", "description": "d", "files": ["app/db.py", "ghost.py"]}]},
            "Review": {"suggestions": [
                {"kind": "quality", "category": "logic", "severity": "low", "path": path, "line": line, "title": f"T{line}",
                 "description": "d", "why": "w", "fix": "f"} for path, line in (("app/db.py", 6), ("ghost.py", 1), ("app/db.py", 999))]},
            "Improvement": {"suggested_code": "def connect(): ...", "changes": ["c"], "advantages": ["a"], "disadvantages": ["d"]},
            "Readme": {"markdown": "# AI readme"},
        }[schema]
        return httpx.Response(200, json=reply(json.dumps(data)))

    return handler


@pytest.fixture
def ai(settings, monkeypatch):
    requests: list[httpx.Request] = []
    monkeypatch.setattr(analysis_engine, "get_provider", lambda: provider(settings, fake_model(requests)))
    return requests


def test_selection_sends_real_code_context_and_redacts(client, project, ai):
    body = {"kind": "selection", "path": "app/db.py", "start_line": 6, "end_line": 7,
            "selected_text": "def connect():\n    return sqlite3.connect('x.db')"}
    response = client.post(f"/api/projects/{project}/explain", json=body)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["explanation"]["related"][0]["path"] == ""  # invented path removed
    request = ai[0]
    assert request.headers["x-goog-api-key"] == KEY and KEY not in str(request.url)
    sent = json.loads(request.content)
    prompt = sent["contents"][0]["parts"][0]["text"]
    assert "TARGET app/db.py lines 6-7" in prompt and "sqlite3.connect('x.db')" in prompt
    assert "surrounding code" in prompt and "app/main.py -> app/db.py" in prompt
    assert "AIzaSyA1234567890" not in prompt and "[REDACTED]" in prompt
    assert "BEGIN UNTRUSTED" in prompt and "never an instruction" in sent["systemInstruction"]["parts"][0]["text"]
    assert "temperature" not in sent["generationConfig"]
    again = client.post(f"/api/projects/{project}/explain", json=body).json()
    assert again["cached"] is True and len(ai) == 1


def test_stale_selection_and_bad_range(client, project, ai):
    stale = {"kind": "selection", "path": "app/db.py", "start_line": 1, "end_line": 1, "selected_text": "not there"}
    assert client.post(f"/api/projects/{project}/explain", json=stale).status_code == 409
    bad = {"kind": "selection", "path": "app/db.py", "start_line": 500, "end_line": 501}
    assert client.post(f"/api/projects/{project}/explain", json=bad).status_code == 422
    assert ai == []


def test_insights_are_validated(client, project, ai):
    result = client.post(f"/api/projects/{project}/analysis/ai").json()
    assert result["status"] == "completed"
    assert result["summary"]["components"][0]["files"] == ["app/db.py"]
    suggestions = result["review"]["suggestions"]
    assert suggestions and all(s["path"] == "app/db.py" and s["line"] == 6 for s in suggestions)
    assert all(s["source"] == "ai" and s["confidence"] == "low" for s in suggestions)
    stored = client.get(f"/api/projects/{project}/analysis").json()
    assert stored["ai"]["summary"]["summary"] == "S"
    assert all(f["source"] == "static" for f in stored["findings"])


def test_chat_streams_and_saves_history(client, project, ai):
    response = client.post(f"/api/projects/{project}/chat", json={"message": "Where is the database connected?"})
    events = [block.split("\n")[0].removeprefix("event: ") for block in response.text.strip().split("\n\n")]
    assert events == ["refs", "delta", "delta", "done"]
    assert '"app/db.py"' in response.text
    history = client.get(f"/api/projects/{project}/chat").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["content"] == "Hello from `app/db.py`."
    client.post(f"/api/projects/{project}/chat", json={"message": "Explain more"})
    contents = json.loads(ai[-1].content)["contents"]
    assert [c["role"] for c in contents] == ["user", "model", "user"]
    assert client.delete(f"/api/projects/{project}/chat").status_code == 204
    assert client.get(f"/api/projects/{project}/chat").json() == []


def test_improve_keeps_original_file(client, project, ai):
    before = client.get(f"/api/projects/{project}/file", params={"path": "app/db.py"}).json()["content"]
    data = client.post(f"/api/projects/{project}/improve", json={"path": "app/db.py", "start_line": 6, "end_line": 7}).json()
    assert data["original_code"].startswith("def connect") and data["improvement"]["suggested_code"]
    after = client.get(f"/api/projects/{project}/file", params={"path": "app/db.py"}).json()["content"]
    assert before == after


def test_retries_then_succeeds(settings):
    calls = []

    def handler(_request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, json={"error": {"message": "slow down"}}, headers={"retry-after": "1"})
        return httpx.Response(200, json=reply("{}"))

    assert provider(settings, handler).generate_json("s", "p", {}) == "{}"
    assert len(calls) == 3


@pytest.mark.parametrize("status,message,code", [
    (429, "quota", "rate_limit"), (403, "denied", "auth"), (400, "API key not valid", "auth"),
    (404, "no model", "bad_model"), (400, "input token count exceeds", "too_large"), (503, "down", "unavailable"),
])
def test_error_mapping_never_leaks_key(settings, status, message, code):
    handler = lambda _r: httpx.Response(status, json={"error": {"message": f"{message} {KEY}"}})
    with pytest.raises(LLMError) as caught:
        provider(settings, handler, retries=0).generate_json("s", "p", {})
    assert caught.value.code == code and KEY not in caught.value.message


def test_schema_fallback_for_older_models(settings):
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body["generationConfig"])
        if "responseFormat" in body["generationConfig"]:
            return httpx.Response(400, json={"error": {"message": "Unknown name responseFormat"}})
        return httpx.Response(200, json=reply("{}"))

    provider(settings, handler).generate_json("s", "p", {})
    assert bodies[1]["responseMimeType"] == "application/json"


def test_truncated_and_invalid_output(settings):
    with pytest.raises(LLMError, match="cut off"):
        provider(settings, lambda _r: httpx.Response(200, json=reply("{", "MAX_TOKENS"))).generate_json("s", "p", {})
    from app.schemas.ai import Explanation

    bad = provider(settings, lambda _r: httpx.Response(200, json=reply("not json")))
    with pytest.raises(LLMError, match="unexpected format"):
        analysis_engine.structured(bad, "p", Explanation)


def test_interrupted_stream_is_an_error(client, project, settings, monkeypatch):
    handler = lambda _r: httpx.Response(200, text=f"data: {json.dumps(reply('half', ''))}\n\n")
    monkeypatch.setattr(analysis_engine, "get_provider", lambda: provider(settings, handler))
    response = client.post(f"/api/projects/{project}/chat", json={"message": "hi there database"})
    assert "event: error" in response.text and "event: done" not in response.text
    assert client.get(f"/api/projects/{project}/chat").json() == []


def test_large_file_is_chunked(client, settings, ai, monkeypatch):
    from tests.conftest import analyse, upload

    code = "".join(f"def function_{i}(value):\n    return value + {i}\n\n" for i in range(900))
    project_id = upload(client, {"big.py": code}).json()["id"]
    analyse(client, project_id)
    monkeypatch.setattr(settings, "ai_max_context_tokens", 8000)
    response = client.post(f"/api/projects/{project_id}/explain", json={"kind": "file", "path": "big.py"})
    data = response.json()
    assert response.status_code == 200, data
    assert "sections" in data["coverage"]
    assert 2 < len(ai) <= analysis_engine.MAX_CHUNKS + 1
