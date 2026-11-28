# Architecture

```
Browser (React)
  │  same-origin /api, HttpOnly session cookie
FastAPI ── api/routes ── services ──────── database (SQLite or PostgreSQL)
                 │           │
                 │           └─ tree-sitter, built-in rules, Semgrep (optional), OSV (optional)
                 └──── ai/ ── context_builder → prompts → router → providers (Gemini, OpenAI-compatible)
```

## Backend (`backend/app`)

| Folder | Responsibility |
|---|---|
| `core/` | Settings, sessions, rate limiting, secret detection and redaction |
| `api/` | HTTP routes and ownership checks |
| `services/file_filter.py`, `project_ingestion.py` | Path validation, exclusions, content sniffing, safe ZIP reading |
| `services/code_parser.py` | Symbols, imports, calls, complexity, syntax errors (Tree-sitter, loaded per language) |
| `services/fallback_parser.py` | Pattern-based parsing when a grammar cannot load or fails on a file |
| `compat.py`, `check.py` | Pure-Python SQLAlchemy fallback; environment diagnostics |
| `services/static_analysis.py`, `secret_scan.py`, `semgrep_runner.py` | Findings |
| `services/dependency_analyzer.py` | Manifests, frameworks, vulnerability lookup |
| `services/dsa_detector.py` | Evidence-based concept detection |
| `services/architecture_analyzer.py` | Import resolution, routes, data models, HTTP matching, layers |
| `services/analysis_pipeline.py` | The ten stages, run on a background thread |
| `services/doc_generator.py`, `report_pdf.py` | Markdown and PDF output |
| `ai/` | Provider interface, prompts, token-aware context, caching, validation |
| `models/`, `schemas/`, `database/` | Tables, request and response shapes, engine |

## Data

`projects` (metadata, progress and analysis as JSON), `project_files` (path and text), `chat_messages`, `ai_cache`.
Files are stored only in the database. Uploads are never extracted to their original paths. Semgrep receives copies
with generated names in a temporary folder that is deleted afterwards.

## Analysis pipeline

Structure → languages → dependencies → parsing → symbols → quality → bugs → security → architecture → AI.
Progress is persisted as work happens; the UI polls it. Percentages are completed stages and file counts, never
timers. A failure marks the stage and allows retry. Static results are saved and can be opened before the AI stage
finishes. An AI failure keeps them. Runs interrupted by a restart are marked failed, or completed with warnings if
only the AI stage was unfinished. A file that cannot be parsed is listed in coverage and does not stop the run.

## AI design

- Never the whole project at once. A token estimate bounds every request (`AI_MAX_CONTEXT_TOKENS` and each
  provider's own limit).
- The router orders providers by cooldown, size, current load and preference. It fails over on errors, and for
  explanations starts one extra request after `AI_HEDGE_SECONDS`. The three insight requests run in parallel.
- **Summary**: project index, README, entry points and the most connected files.
- **Review**: two passes (quality, security) over ranked files. Suggestions pointing at files or lines that were
  not supplied are discarded, and the rest are labelled unverified.
- **Explain**: target lines, surrounding code, called definitions, callers and file relationships. Oversized files
  are split at symbol boundaries, explained in sections, then combined.
- **Chat**: BM25-style ranking over function-sized chunks with path and symbol boosts, plus recent history.
- Responses are requested as JSON against a schema, validated with Pydantic, retried once if invalid, and cached
  by content hash. Common formatting slips are repaired, and a plain-text explanation is shown with a note.
  With one provider, HTTP 429 and 5xx errors are retried with backoff; with several, the next one is tried.
- Explanations may report problems by line. Those outside the requested range are discarded; the rest are shown as
  red or amber editor markers labelled as AI suggestions, next to static findings.

## Security

| Risk | Control |
|---|---|
| Path traversal, symlinks, zip bombs | Every entry validated before reading; ratio, size and count limits; no extraction |
| Oversized requests | Body limit enforced while streaming |
| Secrets in uploads | Sensitive files excluded in browser and server; redaction before AI; findings are masked |
| Cross-user access | Hashed cookie token as owner; 404 for others |
| Cross-site requests | SameSite cookie and Origin check |
| Prompt injection | Uploaded text wrapped in unguessable markers and declared untrusted; model has no tools; output validated; chat never loads images or live links |
| Code execution | None: parsers only |

Prompt-injection defences reduce risk but cannot eliminate it. Treat AI output as advice.

## Frontend (`frontend/src`)

`pages/` (welcome and upload, analysis, workspace), `features/` (one folder per section), `components/`,
`services/` (typed API client), `hooks/`, `types/`, `utils/`. Monaco and Three.js are bundled locally and loaded
only when needed.
