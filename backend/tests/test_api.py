import json

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import SAMPLE, analyse, make_zip, upload


def test_health_and_config_never_leak_keys(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    config = client.get("/api/config").json()
    assert config["ai"]["configured"] is False
    assert "key" not in json.dumps(config).lower()


def test_upload_zip_metadata(client):
    body = upload(client).json()
    assert body["name"] == "Demo" and body["status"] == "idle"
    assert body["meta"]["files"] == 5 and body["meta"]["folders"] == 2
    assert [f["name"] for f in body["meta"]["frameworks"]] == ["FastAPI"]


def test_upload_individual_files_with_paths(client):
    response = client.post(
        "/api/projects",
        files=[("files", ("a.py", b"x = 1\n", "text/x-python")), ("files", (".env", b"A=1", "text/plain"))],
        data={"paths": json.dumps(["proj/src/a.py", "proj/.env"]), "client_excluded": json.dumps({"ignored directory": 4})},
    )
    assert response.status_code == 201, response.text
    meta = response.json()["meta"]
    assert response.json()["name"] == "proj"
    assert meta["files"] == 1 and meta["excluded_counts"]["ignored directory"] == 4


def test_upload_errors(client):
    traversal = client.post("/api/projects", files=[("files", ("a.py", b"x", "text/plain"))], data={"paths": json.dumps(["../a.py"])})
    assert traversal.status_code == 422
    assert client.post("/api/projects", files={"archive": ("a.tar", b"x", "application/zip")}).status_code == 415
    assert client.post("/api/projects", files={"archive": ("a.zip", b"junk", "application/zip")}).status_code == 422
    big = client.post("/api/projects", files={"archive": ("a.zip", b"0" * (8 * 1024 * 1024), "application/zip")})
    assert big.status_code == 413


def test_cross_origin_writes_blocked(client):
    response = client.post("/api/projects", headers={"Origin": "https://evil.test"}, files={"archive": ("a.zip", make_zip(SAMPLE), "application/zip")})
    assert response.status_code == 403


def test_analysis_results_are_real(client, project):
    state = client.get(f"/api/projects/{project}/analysis/status").json()
    assert state["progress"]["completed"] == state["progress"]["total"] == 10
    assert state["progress"]["stages"][-1]["status"] == "skipped"
    data = client.get(f"/api/projects/{project}/analysis").json()
    assert data["metrics"]["functions"] == 4
    assert data["metrics"]["files_analysed"] == 3
    assert data["ai"]["status"] == "not_configured" and data["ai"]["summary"] is None
    rules = {f["rule"] for f in data["findings"]}
    assert {"py-sql-injection", "py-unused-import", "secret-google-api-key"} <= rules
    assert "AIzaSyA1234567890" not in json.dumps(data)
    edges = {(e["source"], e["target"], e["type"]) for e in data["architecture"]["edges"]}
    assert ("app/main.py", "app/db.py", "import") in edges
    assert ("web/api.ts", "app/main.py", "http") in edges
    assert "Recursion" in [d["label"] for d in data["dsa"]]
    assert data["tools"]["semgrep"]["status"] == "unavailable"


def test_tree_and_file(client, project):
    tree = client.get(f"/api/projects/{project}/tree").json()
    assert "app/main.py" in [f["path"] for f in tree["files"]]
    assert ".env" not in [f["path"] for f in tree["files"]]
    content = client.get(f"/api/projects/{project}/file", params={"path": "app/db.py"}).json()["content"]
    assert content == SAMPLE["demo/app/db.py"]
    assert client.get(f"/api/projects/{project}/file", params={"path": "../x"}).status_code == 400
    assert client.get(f"/api/projects/{project}/file", params={"path": "nope.py"}).status_code == 404


def test_other_sessions_cannot_access(client, project):
    with TestClient(app) as stranger:
        for url in ("", "/tree", "/file?path=app/db.py", "/analysis", "/chat", "/report.pdf", "/docs/readme"):
            assert stranger.get(f"/api/projects/{project}{url}").status_code == 404, url
        assert stranger.delete(f"/api/projects/{project}").status_code == 404
        assert stranger.post(f"/api/projects/{project}/analysis").status_code == 404
        assert stranger.get("/api/projects").json() == []
    assert client.get(f"/api/projects/{project}").status_code == 200


def test_ai_endpoints_say_not_configured(client, project):
    for method, url, body in (
        ("post", "/explain", {"kind": "file", "path": "app/db.py"}),
        ("post", "/improve", {"path": "app/db.py", "start_line": 1, "end_line": 3}),
        ("post", "/chat", {"message": "What is this?"}),
        ("post", "/analysis/ai", None),
        ("get", "/docs/readme?ai=true", None),
    ):
        response = client.request(method, f"/api/projects/{project}{url}", json=body)
        assert response.status_code == 503, (url, response.text)
        assert "GEMINI_API_KEY" in response.json()["detail"]
    assert client.get(f"/api/projects/{project}/chat").json() == []
    assert client.post("/api/config/test-ai").json()["ok"] is False


def test_docs_and_pdf(client, project):
    for kind in ("readme", "functions", "classes", "api"):
        assert client.get(f"/api/projects/{project}/docs/{kind}").json()["markdown"].startswith("# Demo")
    assert "/api/items" in client.get(f"/api/projects/{project}/docs/api").json()["markdown"]
    pdf = client.get(f"/api/projects/{project}/report.pdf")
    assert pdf.content.startswith(b"%PDF") and "attachment" in pdf.headers["content-disposition"]


def test_requires_analysis_first_and_delete(client):
    project_id = upload(client).json()["id"]
    assert client.get(f"/api/projects/{project_id}/analysis").status_code == 409
    analyse(client, project_id)
    assert client.delete(f"/api/projects/{project_id}").status_code == 204
    assert client.get(f"/api/projects/{project_id}").status_code == 404
    from sqlalchemy import func, select

    from app.database.session import SessionLocal
    from app.models.project import ProjectFile

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ProjectFile).where(ProjectFile.project_id == project_id)) == 0


def test_analysis_failure_is_reported_and_retryable(client, monkeypatch):
    project_id = upload(client).json()["id"]
    from app.services import analysis_pipeline

    def boom(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(analysis_pipeline.project_scanner, "language_breakdown", boom)
    state = analyse(client, project_id)
    assert state["status"] == "failed" and "retry" in state["progress"]["error"]
    assert state["progress"]["stages"][1]["status"] == "failed"
    monkeypatch.undo()
    assert analyse(client, project_id)["status"].startswith("completed")


def test_retention_purge(client, project):
    from datetime import timedelta

    from app.database.session import SessionLocal
    from app.main import purge_expired
    from app.models.project import Project, utcnow

    with SessionLocal() as db:
        db.get(Project, project).created_at = utcnow() - timedelta(days=30)
        db.commit()
    assert purge_expired() >= 1
    assert client.get(f"/api/projects/{project}").status_code == 404
