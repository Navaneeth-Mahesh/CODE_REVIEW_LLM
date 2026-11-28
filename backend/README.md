# Backend

FastAPI, Pydantic, SQLAlchemy. Run from this folder:

```sh
uvicorn app.main:app --port 8000
```

Interactive API reference: <http://127.0.0.1:8000/api/docs> (loads its viewer from a public CDN).
Settings are documented in `.env.example`.

## API

All routes are under `/api`. A session cookie identifies the owner; another session receives 404.
Write requests from a browser must come from an allowed origin.

| Method and path | Purpose |
|---|---|
| `GET /health` | Liveness |
| `GET /config` | Non-secret settings; issues the session cookie |
| `POST /config/test-ai` | Check every configured provider's key and model |
| `GET /projects` · `POST /projects` | List; upload (`archive`, or `files` + JSON `paths`, optional `name`) |
| `GET` / `DELETE /projects/{id}` | Details; delete all data |
| `GET /projects/{id}/tree` · `/file?path=` | Structure; one file |
| `POST /projects/{id}/analysis` | Start (202) |
| `GET /projects/{id}/analysis/status` | Stage-by-stage progress |
| `GET /projects/{id}/analysis` | Results |
| `POST /projects/{id}/analysis/ai` | Retry AI insights only |
| `POST /projects/{id}/explain` · `/improve` | AI explanation; AI suggestion |
| `GET` / `POST` / `DELETE /projects/{id}/chat` | History; ask (server-sent events `refs`, `delta`, `done`, `error`); clear |
| `GET /projects/{id}/docs/{readme\|functions\|classes\|api}` | Markdown (`?ai=true` for the AI README) |
| `GET /projects/{id}/report.pdf` | PDF report |

Example without a browser (the cookie jar keeps the session):

```sh
curl -c jar -b jar -F "archive=@project.zip" -F "name=Demo" http://127.0.0.1:8000/api/projects
curl -c jar -b jar -X POST http://127.0.0.1:8000/api/projects/ID/analysis
curl -c jar -b jar http://127.0.0.1:8000/api/projects/ID/analysis/status
```

## Diagnostics

`python -m app.check` reports which compiled modules load, which SQLAlchemy mode is active and which languages use
the fallback parser. It changes nothing.

## AI providers

Services with an OpenAI-style `/chat/completions` endpoint need no code: use the `CUSTOM_AI_*` settings.
To add a named one, add its key and model to `app/core/config.py` (including `configured_providers`), its address
and limits to `app/ai/providers/registry.py`, and its variables to `.env.example`. A service with a different API
implements `LLMProvider` (`app/ai/providers/base.py`: `generate_json`, `stream`, `ping`), raises `LLMError` for
failures, and is constructed in `build_providers`. `app/ai/router.py` handles failover and load spreading.
