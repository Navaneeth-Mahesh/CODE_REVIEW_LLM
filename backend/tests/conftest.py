import io
import os
import tempfile
import time
import zipfile

# Configure an isolated environment before the app is imported.
_TMP = tempfile.mkdtemp(prefix="cc-tests-")
os.environ.update(
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_TMP}/test.db"), GEMINI_API_KEY="", ENABLE_OSV="false",
    GROQ_API_KEY="", CEREBRAS_API_KEY="", MISTRAL_API_KEY="", OPENROUTER_API_KEY="", NVIDIA_API_KEY="", CUSTOM_AI_API_KEY="",
    SEMGREP_PATH="semgrep-not-installed-in-tests", MAX_UPLOAD_MB="5", AI_REQUESTS_PER_MINUTE="1000",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import rate_limiter  # noqa: E402
from app.main import app  # noqa: E402

SAMPLE = {
    "demo/README.md": "# Demo\nA demo project.\n",
    "demo/requirements.txt": "fastapi==0.110.0\n",
    "demo/app/main.py": (
        "import os\nfrom fastapi import FastAPI\nfrom .db import connect\n\napp = FastAPI()\n\n\n"
        "@app.get('/api/items')\ndef items(q: str):\n    conn = connect()\n"
        "    return conn.execute(f\"SELECT * FROM items WHERE name = '{q}'\")\n"
    ),
    "demo/app/db.py": (
        "import sqlite3\n\nAPI_KEY = 'AIzaSyA1234567890abcdefghijklmnopqrstuv'\n\n\n"
        "def connect():\n    return sqlite3.connect('x.db')\n\n\n"
        "def fact(n):\n    return 1 if n < 2 else n * fact(n - 1)\n"
    ),
    "demo/web/api.ts": "export const load = () => fetch('/api/items?q=a');\n",
    "demo/.env": "SECRET=topsecret\n",
    "demo/node_modules/pkg/index.js": "module.exports = 1\n",
}


def make_zip(entries: dict[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in entries.items():
            archive.writestr(name, body)
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def _reset():
    rate_limiter._hits.clear()
    yield


@pytest.fixture
def settings():
    return get_settings()


@pytest.fixture
def client():
    with TestClient(app) as c:
        c.get("/api/config")
        yield c


def upload(client, entries=SAMPLE, name="Demo"):
    return client.post("/api/projects", files={"archive": ("demo.zip", make_zip(entries), "application/zip")}, data={"name": name})


def analyse(client, project_id):
    assert client.post(f"/api/projects/{project_id}/analysis").status_code == 202
    for _ in range(300):
        state = client.get(f"/api/projects/{project_id}/analysis/status").json()
        if state["status"] != "running":
            return state
        time.sleep(0.05)
    raise AssertionError("analysis did not finish")


@pytest.fixture
def project(client):
    response = upload(client)
    assert response.status_code == 201, response.text
    project_id = response.json()["id"]
    analyse(client, project_id)
    return project_id
