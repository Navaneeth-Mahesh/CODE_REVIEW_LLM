import hashlib

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def make_finding(
    *,
    rule: str,
    title: str,
    severity: str,
    path: str,
    line: int,
    description: str,
    why: str,
    fix: str,
    category: str,
    kind: str = "quality",
    confidence: str = "medium",
    source: str = "static",
    engine: str = "codeclarity",
    snippet: str = "",
    end_line: int | None = None,
) -> dict:
    """kind: 'quality' or 'security'. source: 'static' or 'ai'.

    confidence 'high' means the pattern is definitely present, not that it is
    necessarily exploitable or a bug.
    """
    uid = hashlib.sha1(f"{source}|{rule}|{path}|{line}|{title}".encode(), usedforsecurity=False).hexdigest()[:16]
    return {
        "id": uid, "rule": rule, "title": title, "severity": severity, "path": path,
        "line": line, "end_line": end_line or line, "description": description, "why": why,
        "fix": fix, "category": category, "kind": kind, "confidence": confidence,
        "source": source, "engine": engine, "snippet": snippet[:300],
    }
