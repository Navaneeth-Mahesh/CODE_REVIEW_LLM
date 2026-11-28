# CodeClarity.io

**Understand every line. See the bigger picture.**

Upload a software project and explore it: structure, languages, frameworks, functions, findings, security checks,
an architecture map, and AI explanations grounded in your own code, using one AI provider or several together
(Google Gemini, Groq, Mistral, OpenRouter, NVIDIA, Cerebras or any OpenAI-compatible service).

Static analysis works with no API key. AI summaries, explanations, improvements, chat and the AI README need at least one key.

## Requirements

| Tool | Version |
|---|---|
| Python | 3.11 or newer (developed on 3.13) |
| Node.js | 20.19+ or 22.12+ (developed on 22) |
| Optional | PostgreSQL 14+ (tested on 16), Semgrep |

## Quick start

**macOS / Linux**

```sh
./setup.sh
# add one or more AI keys to backend/.env
./start.sh
```

**Windows (PowerShell)**

```powershell
.\setup.ps1
# add one or more AI keys to backend\.env
.\start.ps1
```

If PowerShell does not allow scripts on your computer, run the same steps as individual commands from the project
folder:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
cd frontend; npm.cmd ci; npm.cmd run build; cd ..\backend
.\.venv\Scripts\python.exe -m app.check
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>.

## AI providers

Put at least one key in `backend/.env` (created by setup; copy `backend/.env.example` if needed). Every provider
with a key is used.

| Variable | Get a key | Free use (checked November 2026, subject to change) |
|---|---|---|
| `GEMINI_API_KEY` | <https://aistudio.google.com/apikey> | Free tier, low per-minute limits |
| `GROQ_API_KEY` | <https://console.groq.com/keys> | Free plan, small tokens-per-minute limit |
| `MISTRAL_API_KEY` | <https://console.mistral.ai/api-keys> | Free mode |
| `OPENROUTER_API_KEY` | <https://openrouter.ai/keys> | Free models, small daily limit |
| `NVIDIA_API_KEY` | <https://build.nvidia.com> | Free for prototyping |
| `CEREBRAS_API_KEY` | <https://cloud.cerebras.ai> | Expiring trial credit, not permanently free |

Any other OpenAI-compatible service works through the four `CUSTOM_AI_*` variables.
Restart the backend, then open a project and choose **Settings → Test connections**. For projects analysed before
a key was added, use **Project Overview → Generate AI insights**.

How several providers work together:

- The three analysis requests run in parallel and are spread across providers.
- A provider that fails or is rate limited is skipped for a while and the next one answers.
- If an explanation takes longer than `AI_HEDGE_SECONDS`, a second provider is asked too and the first answer wins.
- Chat switches provider only before the first text arrives.
- Large requests go to providers that can take them. `AI_PROVIDER_ORDER` sets the preference.

One provider is enough. More keys add resilience and, for parallel work, speed. Static results can be opened
while the AI is still working. Keys stay on the server. Never put them in the frontend or commit `backend/.env`.

## Windows: blocked native modules

Windows Application Control (including Smart App Control) can refuse to load some compiled Python files (`.pyd`).
CodeClarity works around the ones that have a safe alternative and does not require any security setting to change.

| Component | If blocked |
|---|---|
| SQLAlchemy speed-ups | The official pure-Python source of the same modules is loaded. Same behaviour, somewhat slower. |
| A Tree-sitter grammar, or Tree-sitter itself | That language uses the built-in fallback parser. Analysis continues with a warning; symbol detail is approximate. |
| ReportLab parts | PDF export answers with an explanation; everything else works. |
| `pydantic_core` | No fallback exists; the backend cannot start. Ask your administrator to approve it, or run the project on a machine or container where it is permitted. |

To see what loads on your computer:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.check
```

`CODECLARITY_PURE_PYTHON=1` forces the pure-Python SQLAlchemy modules, which is useful for testing them.

## Manual setup and development mode

Terminal 1, backend:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

Terminal 2, frontend with hot reload:

```sh
cd frontend
npm ci
npm run dev                        # http://localhost:5173
```

The dev server proxies `/api` to port 8000.

## Using it

1. Import a folder, files or a ZIP (or drag and drop), name the project, upload.
2. Check the detected details and press **Start analysis**.
3. Explore the workspace:
   - **Overview**: metrics, components, entry files, technologies, coverage.
   - **Explorer**: file tree, search, editor. Select code and use **Explain Selection** (also Ctrl/Cmd+E).
   - **Code Intelligence**: explain files, functions, classes or lines; algorithm, DSA, flow, complexity and
     dependency views; improvement suggestions with a side-by-side comparison; static code facts.
   - **Issues & Bugs** and **Security**: static findings, kept separate from AI suggestions.
   - **Architecture**: interactive map of resolved imports and matched HTTP calls.
   - **Ask CodeClarity**: streaming chat with file references.
   - **Learning Mode**, **Documentation** (Markdown download), **Export PDF**, **Settings**.

## Optional extras

**PostgreSQL**: create a database and set in `backend/.env`:

```
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/codeclarity
```

Tables are created automatically. SQLite is the default and uses the same code.

**Semgrep** (adds taint-style security rules from `backend/app/rules/semgrep.yml`). Use a separate environment:

```sh
python3 -m venv ~/.semgrep-venv
~/.semgrep-venv/bin/pip install -r backend/requirements-semgrep.txt
# backend/.env  (use the full path)
SEMGREP_PATH=/home/you/.semgrep-venv/bin/semgrep
```

## Tests

```sh
cd backend && python -m pytest          # set SEMGREP_TEST_PATH to include the Semgrep test
cd frontend && npm run build            # type check and production build
```

To run the tests against PostgreSQL, set `TEST_DATABASE_URL` to an empty throwaway database.
AI tests use fake HTTP transports and fake providers: they check requests, parsing, failover and error handling
without calling any AI service. Blocked-module tests simulate the Windows import error. One test is skipped when
Semgrep is not installed.

Windows PowerShell:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

## Privacy

- Uploaded code is parsed, never executed.
- `.env` files, keys, credentials, dependencies, build output and binaries are excluded.
- Projects belong to the browser session that uploaded them and are deleted after 72 hours (`RETENTION_HOURS`),
  or immediately from the interface. Clearing cookies removes access.
- Source is stored unencrypted in the database.
- AI features send excerpts to the providers you configured, with detected secrets redacted. With several keys,
  excerpts can go to any of them. Detection is pattern based and cannot catch everything. Some free tiers may use
  input to improve their models: check each provider's terms before uploading private code.
- With `ENABLE_OSV=true`, dependency names and versions are sent to `api.osv.dev`.

## Troubleshooting

| Symptom | What to do |
|---|---|
| "AI is not configured" | Set a key such as `GEMINI_API_KEY` in `backend/.env`, not the root folder, then restart. |
| A provider "rejected the API key" | Create a new key and check for spaces or quotes. |
| "model … was not found" | Set that provider's `*_MODEL` to a model listed for your account. |
| "rate limit" or "All … AI providers failed" | Wait, add another provider, then use **Retry AI insights**. The message names each failure. |
| AI is slow | Add a second key, keep `AI_THINKING_LEVEL=low`, or lower `AI_HEDGE_SECONDS`. |
| "DLL load failed … Application Control policy" | Run `python -m app.check` (see **Windows: blocked native modules**). |
| "PDF export is unavailable" | A library needed for PDF could not load; `python -m app.check` shows which. |
| "Cannot reach the backend" | Start the backend on port 8000. |
| Page at port 8000 shows `Not Found` | Build the frontend (`npm run build`), then restart the backend. |
| "Request origin is not allowed" | Add your address to `ALLOWED_ORIGINS`. |
| Upload too large / too many files | Remove generated folders or raise the limits in `backend/.env`. |
| Project disappeared | Retention expired, cookies were cleared, or you switched between `localhost` and `127.0.0.1` (separate sessions). |
| Port already in use | Start with another `--port`; for dev mode set `CODECLARITY_API` to match. |
| PowerShell blocks scripts | Use the individual commands under **Quick start**. |
| Dependencies "NOT checked" | `api.osv.dev` is unreachable from the server. |
| Database errors after upgrading the code | There are no migrations yet. For SQLite delete `backend/codeclarity.db*`. |

## Known limitations

- Static analysis finds patterns, not proofs. An empty list does not mean the code is safe.
- Detailed rules cover Python and JavaScript/TypeScript. C, C++, Java, Go, Rust, Ruby, PHP and C# get symbol
  extraction, secret scanning and generic checks (plus a few Semgrep rules for some). Other languages are viewable
  and available to the AI, but not parsed.
- DSA detection is heuristic. Each result shows its evidence and confidence.
- Architecture edges come from resolvable imports and literal request paths. Dynamic imports, dependency injection
  and router prefixes set in another file may be missed.
- Chat retrieval is keyword and structure based (no embeddings), so it can miss relevant code.
- The fallback parser is pattern based: it can miss unusual declarations and does not report most syntax errors.
- Red bars show findings from static analysis and AI suggestions. AI-reported problems are unverified.
- Very large files are explained in at most six sections; the answer states what was not covered.
- Built for local or small trusted use: one server process, in-memory rate limits, background threads, anonymous
  cookie sessions. Before public hosting add HTTPS (`COOKIE_SECURE=true`), real accounts, quotas (visitors would
  spend your AI quota), a job queue and database migrations.

## Layout

```
backend/    FastAPI application, analysis services, AI layer, tests
frontend/   React + TypeScript + Vite interface
docs/       Architecture and API notes
```

Windows step-by-step: [docs/SETUP_WINDOWS.md](docs/SETUP_WINDOWS.md).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [backend/README.md](backend/README.md).
