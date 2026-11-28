"""Optional Semgrep pass with bundled rules. Semgrep parses files; it never runs them."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.core.config import Settings
from app.services.file_filter import normalize_path
from app.services.findings import make_finding

RULES = Path(__file__).resolve().parents[1] / "rules" / "semgrep.yml"
EXTENSIONS = (".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".java", ".php", ".go")


def semgrep_binary(settings: Settings) -> str | None:
    candidate = settings.semgrep_path.strip() or "semgrep"
    return shutil.which(candidate)


def run_semgrep(files: dict[str, str], settings: Settings) -> tuple[list[dict], dict]:
    binary = semgrep_binary(settings)
    if not binary:
        return [], {"status": "unavailable", "detail": "Semgrep is not installed. Built-in rules were still applied."}
    targets = {p: c for p, c in files.items() if p.lower().endswith(EXTENSIONS)}
    if not targets:
        return [], {"status": "skipped", "detail": "No files in languages covered by the bundled Semgrep rules."}
    with tempfile.TemporaryDirectory(prefix="codeclarity-") as tmp:
        root = Path(tmp) / "src"
        mapping: dict[str, str] = {}
        for index, (path, content) in enumerate(targets.items()):
            # Flat generated names: uploaded paths never reach the filesystem.
            safe = f"f{index}{Path(normalize_path(path)).suffix.lower()}"
            root.mkdir(exist_ok=True)
            (root / safe).write_text(content, encoding="utf-8")
            mapping[safe] = path
        env = {
            "PATH": os.environ.get("PATH", ""), "HOME": tmp,
            "SEMGREP_SEND_METRICS": "off", "SEMGREP_ENABLE_VERSION_CHECK": "0",
        }
        if os.name == "nt":
            env.update({k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP")})
        command = [
            binary, "scan", "--config", str(RULES), "--json", "--metrics=off", "--disable-version-check",
            "--no-git-ignore", "--disable-nosem", "--timeout", "10", "--max-memory", "1500", str(root),
        ]
        try:
            done = subprocess.run(command, capture_output=True, timeout=settings.semgrep_timeout_seconds, env=env, cwd=tmp)
            report = json.loads(done.stdout)
        except subprocess.TimeoutExpired:
            return [], {"status": "failed", "detail": "Semgrep timed out."}
        except (OSError, json.JSONDecodeError):
            return [], {"status": "failed", "detail": "Semgrep could not complete the scan."}
        if done.returncode not in (0, 1):
            return [], {"status": "failed", "detail": f"Semgrep exited with code {done.returncode}."}

        findings = []
        for item in report.get("results", [])[:300]:
            path = mapping.get(Path(item.get("path", "")).name)
            if not path:
                continue
            extra = item.get("extra", {})
            meta = extra.get("metadata", {})
            line = item["start"]["line"]
            source = targets[path].split("\n")
            findings.append(
                make_finding(
                    rule=item["check_id"].split(".")[-1], title=meta.get("title", "Semgrep finding"),
                    severity="high" if extra.get("severity") == "ERROR" else "medium", path=path, line=line,
                    end_line=item["end"]["line"], category=meta.get("category", "security"), kind="security",
                    confidence="medium", engine="semgrep", description=extra.get("message", ""),
                    why="Untrusted data reaching this operation can be abused by an attacker.",
                    fix=meta.get("fix", "Validate or escape the input."),
                    snippet=source[line - 1].strip() if line <= len(source) else "",
                )
            )
        return findings, {"status": "completed", "detail": f"Scanned {len(targets)} files with bundled rules."}
