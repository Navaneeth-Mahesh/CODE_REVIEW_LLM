from app.core.security import find_secrets
from app.services.findings import make_finding


SAMPLE_PASSWORDS = {"tiger", "pass", "passwd", "pwd", "root", "admin", "postgres", "mysql", "test", "user", "secret", "foo", "bar", "xyz"}
SAMPLE_HOSTS = ("localhost", "127.0.0.1", "hostname", "host/", "host:", "example.")


def scan_secrets(path: str, content: str, limit: int = 20) -> list[dict]:
    results = []
    lines = content.split("\n")
    lowered = path.lower()
    likely_fixture = any(p in lowered for p in ("test", "example", "sample", "fixture", "mock")) or lowered.endswith((".md", ".rst"))
    for rule_id, title, start, end in find_secrets(content):
        line = content.count("\n", 0, start) + 1
        column = start - (content.rfind("\n", 0, start) + 1)
        text = lines[line - 1]
        masked = (text[:column] + "[REDACTED]" + text[column + (end - start):]).strip()
        generic = rule_id == "hardcoded-credential"
        severity = "low" if likely_fixture else ("high" if generic else "critical")
        example = False
        if rule_id == "connection-string":
            password = content[start:end].lower()
            host = content[end + 1 : end + 40].lower()
            example = password in SAMPLE_PASSWORDS or host.startswith(SAMPLE_HOSTS)
            if example:
                severity = "low"
        results.append(
            make_finding(
                rule=f"secret-{rule_id}", title=f"{title} in source", severity=severity, path=path, line=line,
                category="secrets", kind="security",
                confidence="low" if likely_fixture or example else ("medium" if generic else "high"),
                description="A value that looks like a secret is written directly in this file."
                + (" The path suggests it may be test or example data." if likely_fixture else "")
                + (" The password or host suggests a local or documentation example." if example else ""),
                why="Anyone with access to the repository can read and misuse it.",
                fix="Move it to an environment variable or secret manager, and rotate it if it was ever real.",
                snippet=masked,
            )
        )
        if len(results) >= limit:
            break
    return results
