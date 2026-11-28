"""Anonymous workspace sessions, ownership, request limits and secret redaction."""

import hashlib
import re
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, Response

from app.core.config import get_settings

COOKIE_NAME = "cc_session"
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{40,128}$")


def owner_id(request: Request, response: Response) -> str:
    """Return a stable owner id for this browser, issuing an HttpOnly cookie if needed.

    Only a hash of the token is stored, so a database leak does not grant access.
    """
    token = request.cookies.get(COOKIE_NAME, "")
    if not _TOKEN_RE.match(token):
        token = secrets.token_urlsafe(48)
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=60 * 60 * 24 * 90,
            httponly=True,
            samesite="lax",
            secure=get_settings().cookie_secure,
            path="/",
        )
    return hashlib.sha256(token.encode()).hexdigest()


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window:
                hits.popleft()
            if len(hits) >= limit:
                wait = int(window - (now - hits[0])) + 1
                raise HTTPException(
                    429,
                    f"Too many requests. Try again in {wait} seconds.",
                    headers={"Retry-After": str(wait)},
                )
            hits.append(now)


rate_limiter = RateLimiter()

# (rule id, title, pattern, group index that holds the secret)
SECRET_PATTERNS: list[tuple[str, str, re.Pattern, int]] = [
    ("aws-access-key", "AWS access key ID", re.compile(r"\b((?:AKIA|ASIA)[0-9A-Z]{16})\b"), 1),
    ("google-api-key", "Google API key", re.compile(r"\b(AIza[0-9A-Za-z_\-]{35})"), 1),
    ("github-token", "GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"), 1),
    ("slack-token", "Slack token", re.compile(r"\b(xox[abprs]-[A-Za-z0-9-]{10,})"), 1),
    ("stripe-key", "Stripe live secret key", re.compile(r"\b([sr]k_live_[0-9A-Za-z]{16,})"), 1),
    ("llm-api-key", "AI provider secret key", re.compile(r"\b(sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{24,})"), 1),
    ("private-key", "Private key material", re.compile(
        r"(-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----(?:[\s\S]*?-----END (?:[A-Z ]+ )?PRIVATE KEY-----)?)"), 1),
    ("connection-string", "Database URL with embedded password", re.compile(
        r"\b(?:postgres(?:ql)?(?:\+\w+)?|mysql(?:\+\w+)?|mongodb(?:\+srv)?|redis|amqp)://[^\s:/@'\"]+:([^\s@'\"]{3,})@"), 1),
    ("hardcoded-credential", "Hardcoded credential", re.compile(
        r"""(?i)\b[\w.-]*(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|private[_-]?key)[\w-]*["']?\s*(?::\s*[\w\[\]]+\s*)?(?:=|:|:=|=>)\s*["']([^"'\s]{6,})["']"""), 1),
]

_PLACEHOLDER = re.compile(
    r"(?i)^(?:x+|\*+|\.+|<.*>|\$\{.*\}|\{\{.*\}\}|%\(?.*|your[_-].*|.*(?:example|placeholder|changeme|change[_-]me|dummy|replace).*|none|null|undefined|password|secret|token|string)$"
)


def find_secrets(text: str):
    """Yield (rule_id, title, start, end) spans of likely secrets."""
    taken: list[tuple[int, int]] = []
    for rule_id, title, pattern, group in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            value = match.group(group)
            if rule_id in ("hardcoded-credential", "connection-string"):
                if _PLACEHOLDER.match(value) or value.startswith(("http://", "https://", "/")):
                    continue
                # "token_url": "token_url" style identifiers are labels, not secrets.
                if re.fullmatch(r"[a-z]+(?:[_\-.][a-z]+)+", value):
                    continue
            start, end = match.span(group)
            if any(start < e and end > s for s, e in taken):
                continue
            taken.append((start, end))
            yield rule_id, title, start, end


def redact(text: str) -> str:
    """Mask likely secrets while preserving line numbers."""
    spans = sorted(((s, e) for _, _, s, e in find_secrets(text)), reverse=True)
    for start, end in spans:
        newlines = "\n" * text.count("\n", start, end)
        text = text[:start] + "[REDACTED]" + newlines + text[end:]
    return text
