import io
import stat
import zipfile

import pytest

from app.services.file_filter import UnsafePathError, exclusion_reason, normalize_path
from app.services.project_ingestion import IngestionError, ingest_zip_bytes
from tests.conftest import SAMPLE, make_zip


@pytest.mark.parametrize("path", ["../etc/passwd", "a/../../b.py", "/etc/passwd", "C:\\win\\a.py", "..\\a.py", "a\x00.py", ""])
def test_unsafe_paths_are_rejected(path):
    with pytest.raises(UnsafePathError):
        normalize_path(path)


@pytest.mark.parametrize("path", [".env", "app/.env.production", "id_rsa", "certs/server.pem", "config/credentials.json",
                                  "secrets.yaml", "my-service-account.json", ".npmrc", "node_modules/a.js", ".git/config",
                                  "dist/app.js", "logo.png", "app.min.js"])
def test_sensitive_and_generated_files_are_excluded(path):
    assert exclusion_reason(path)


@pytest.mark.parametrize("path", ["src/secrets.py", ".env.example", "src/auth.ts", "Dockerfile", "requirements.txt"])
def test_normal_files_are_kept(path):
    assert exclusion_reason(path) is None


@pytest.mark.parametrize("bad", ["../evil.py", "/abs.py", "ok/../../evil.py"])
def test_zip_traversal_rejects_whole_archive(settings, bad):
    with pytest.raises(IngestionError, match="Unsafe archive"):
        ingest_zip_bytes(make_zip({"fine.py": "x = 1\n", bad: "x"}), settings)


def test_zip_symlink_rejected(settings):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("link.py")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "/etc/passwd")
    with pytest.raises(IngestionError, match="symbolic link"):
        ingest_zip_bytes(buffer.getvalue(), settings)


def test_zip_bomb_rejected(settings):
    with pytest.raises(IngestionError, match="compression"):
        ingest_zip_bytes(make_zip({"big.txt": "0" * (20 * 1024 * 1024)}), settings)


def test_filtering_binaries_and_common_root(settings):
    result = ingest_zip_bytes(make_zip({**SAMPLE, "demo/fake.py": b"\x89PNG\r\n\x1a\n\x00"}), settings)
    assert set(result.files) == {"README.md", "requirements.txt", "app/main.py", "app/db.py", "web/api.ts"}
    reasons = {e["path"]: e["reason"] for e in result.excluded}
    assert "sensitive" in reasons[".env"]
    assert "binary" in reasons["fake.py"]


def test_file_count_limit(settings):
    limited = settings.model_copy(update={"max_files": 2})
    with pytest.raises(IngestionError, match="Too many files"):
        ingest_zip_bytes(make_zip({f"f{i}.py": "x=1\n" for i in range(3)}), limited)


def test_not_a_zip_and_empty(settings):
    with pytest.raises(IngestionError, match="not a valid ZIP"):
        ingest_zip_bytes(b"hello", settings)
    with pytest.raises(IngestionError, match="No analysable"):
        ingest_zip_bytes(make_zip({"a.png": "x"}), settings)
