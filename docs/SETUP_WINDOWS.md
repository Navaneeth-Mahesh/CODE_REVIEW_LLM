# CodeClarity.io: complete setup on Windows

## 1. Install these once

| Software | Version | Where | Check in PowerShell |
|---|---|---|---|
| Python | 3.11 or newer (3.13 works) | https://www.python.org/downloads/ (tick "Add python.exe to PATH") | `python --version` |
| Node.js (includes npm) | 22.12+ or 20.19+ | https://nodejs.org (LTS) | `node --version` and `npm.cmd --version` |

Nothing else is required. PostgreSQL and Semgrep are optional; SQLite is used by default.

## 2. Unzip

Unzip `CodeClarity.zip`. You get a folder `CodeClarity`. Open PowerShell inside it
(File Explorer: Shift + right-click in the folder, "Open PowerShell window here").

## 3. Install the packages

Easiest:

```powershell
.\setup.ps1
```

If PowerShell says scripts are disabled, do not change any security setting. Run the same steps by hand:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
```

Backend packages (installed from `backend\requirements.txt`): fastapi, uvicorn, pydantic, pydantic-settings,
SQLAlchemy, psycopg, python-multipart, httpx, reportlab, tree-sitter and the grammars for Python, JavaScript,
TypeScript, Java, C, C++, Go, Rust, Ruby, PHP and C#, and pytest.
Frontend packages come from `frontend\package-lock.json` (`npm.cmd ci`): React, Vite, TypeScript, Tailwind,
Monaco editor, Three.js and others.

## 4. Check this computer

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.check
```

It lists every component. A line saying `fallback` or `pure-python` is fine: the built-in alternative is used.
It only stops if `pydantic_core`, `fastapi`, `uvicorn`, `sqlalchemy` or `httpx` cannot load.

## 5. Add AI keys (optional but needed for AI features)

Open `backend\.env` in Notepad and paste one or more keys, with no spaces or quotes:

```
GEMINI_API_KEY=...        https://aistudio.google.com/apikey
GROQ_API_KEY=...          https://console.groq.com/keys
MISTRAL_API_KEY=...       https://console.mistral.ai/api-keys
OPENROUTER_API_KEY=...    https://openrouter.ai/keys
NVIDIA_API_KEY=...        https://build.nvidia.com
CEREBRAS_API_KEY=...      https://cloud.cerebras.ai   (expiring trial)
```

Any other OpenAI-compatible service: fill all four `CUSTOM_AI_NAME`, `CUSTOM_AI_API_KEY`,
`CUSTOM_AI_BASE_URL`, `CUSTOM_AI_MODEL`. Never share or commit this file.

## 6. Run the tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

Expected: 152 passed, 1 skipped (the optional Semgrep test). Frontend check: `cd ..\frontend` then `npm.cmd run build`.

## 7. Start the application

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

(or `.\start.ps1` from the project folder). Open http://127.0.0.1:8000 and keep the window open.
Stop with Ctrl+C. After changing `.env`, stop and start again.
In a project open **Settings, Test connections** to confirm each key works.

## 8. Development mode (optional)

Terminal 1: the start command above. Terminal 2: `cd frontend` then `npm.cmd run dev`, open http://localhost:5173.

## Problems

| Message | Fix |
|---|---|
| `python` not found | Reinstall Python with "Add to PATH", reopen PowerShell |
| `npm.ps1 cannot be loaded` | Use `npm.cmd` instead of `npm` |
| `DLL load failed ... Application Control` | Run `python -m app.check`; see README, "Windows: blocked native modules" |
| Page shows `Not Found` | Run `npm.cmd run build` in `frontend`, restart the backend |
| Port 8000 in use | Use `--port 8001` and open that port |
| AI not configured | Add a key to `backend\.env`, restart |
| Database errors after an upgrade | Delete `backend\codeclarity.db*` (projects are removed) |
