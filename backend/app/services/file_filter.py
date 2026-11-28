"""Decides which uploaded files may be stored. Nothing here touches the filesystem."""

import re
from pathlib import PurePosixPath

IGNORED_DIRS = {
    "node_modules", ".git", ".hg", ".svn", "dist", "build", "out", "target", ".next", ".nuxt",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache", "coverage", ".venv",
    "venv", "env", "vendor", ".idea", ".vscode", ".gradle", ".terraform", "bin", "obj", "Pods",
    ".turbo", ".parcel-cache", "__MACOSX", ".ssh", ".aws", ".gnupg", "site-packages",
}

LANGUAGES = {
    ".py": "Python", ".pyi": "Python", ".js": "JavaScript", ".mjs": "JavaScript",
    ".cjs": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".mts": "TypeScript", ".cts": "TypeScript", ".java": "Java", ".c": "C", ".h": "C",
    ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++", ".hh": "C++", ".cs": "C#",
    ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
    ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala", ".dart": "Dart", ".lua": "Lua",
    ".r": "R", ".sh": "Shell", ".bash": "Shell", ".ps1": "PowerShell", ".sql": "SQL",
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "SCSS", ".sass": "Sass",
    ".less": "Less", ".vue": "Vue", ".svelte": "Svelte", ".prisma": "Prisma",
    ".graphql": "GraphQL", ".gql": "GraphQL", ".proto": "Protocol Buffers",
}
DOC_EXT = {".md", ".mdx", ".rst", ".txt", ".adoc"}
CONFIG_EXT = {
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".xml", ".properties",
    ".gradle", ".csproj", ".sln", ".mod", ".sum", ".lock", ".editorconfig", ".csv",
}
SPECIAL_NAMES = {
    "dockerfile": "config", "makefile": "config", "procfile": "config", "gemfile": "config",
    "rakefile": "config", "pipfile": "config", "license": "docs", "readme": "docs",
    ".gitignore": "config", ".dockerignore": "config", ".babelrc": "config",
    ".eslintrc": "config", ".prettierrc": "config", ".env.example": "config",
    ".env.sample": "config", ".env.template": "config",
}
LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "pipfile.lock",
    "cargo.lock", "composer.lock", "gemfile.lock", "go.sum", "bun.lock",
}

_SECRET_NAMES = re.compile(
    r"""(?ix)^(
        \.env(\..+)? | .+\.env | \.envrc |
        .+\.(pem|key|p12|pfx|jks|keystore|ppk|der|crt|cer|asc|gpg|kdbx|tfstate|tfvars) |
        id_(rsa|dsa|ecdsa|ed25519)(\.pub)? |
        \.npmrc | \.pypirc | \.netrc | \.htpasswd | \.pgpass | \.git-credentials |
        (credentials?|secrets?)(\.(json|ya?ml|toml|ini|txt|xml|cfg|conf|properties))? |
        .*service[-_]?account.*\.json | client_secret.*\.json | firebase-adminsdk.*\.json
    )$"""
)
_SAFE_ENV = {".env.example", ".env.sample", ".env.template"}


class UnsafePathError(ValueError):
    pass


def normalize_path(raw: str) -> str:
    """Return a safe, relative POSIX path or raise UnsafePathError."""
    if not raw or "\x00" in raw or any(ord(c) < 32 for c in raw):
        raise UnsafePathError("File path is empty or contains control characters.")
    path = raw.replace("\\", "/")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise UnsafePathError(f"Absolute paths are not allowed: {raw!r}")
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise UnsafePathError(f"Path traversal is not allowed: {raw!r}")
    clean = "/".join(parts)
    if len(clean) > 600 or len(parts) > 40:
        raise UnsafePathError("File path is too long or too deeply nested.")
    return clean


def exclusion_reason(path: str) -> str | None:
    """Why a normalized path must be skipped, judged by its name alone."""
    parts = PurePosixPath(path).parts
    for part in parts[:-1]:
        if part in IGNORED_DIRS or part.endswith(".egg-info"):
            return f"ignored directory ({part})"
    name = parts[-1].lower()
    if name not in _SAFE_ENV and _SECRET_NAMES.match(name):
        return "sensitive file (secrets or credentials)"
    if name.endswith((".min.js", ".min.css", ".map")):
        return "generated or minified file"
    if classify(path) is None:
        return "unsupported or binary file type"
    return None


def classify(path: str) -> tuple[str, str] | None:
    """Return (category, language) for an allowed text file, else None."""
    name = PurePosixPath(path).name.lower()
    suffix = PurePosixPath(path).suffix.lower()
    if name in LOCKFILES:
        return "lockfile", ""
    if name in SPECIAL_NAMES:
        return SPECIAL_NAMES[name], ""
    if name.startswith("dockerfile.") or (name.startswith(".") and name.endswith("rc")):
        return "config", ""
    if re.match(r"^requirements[\w.-]*\.txt$", name):
        return "config", ""
    if suffix in LANGUAGES:
        return "source", LANGUAGES[suffix]
    if suffix in DOC_EXT:
        return "docs", ""
    if suffix in CONFIG_EXT:
        return "config", ""
    return None


_BINARY_MAGIC = (
    b"\x7fELF", b"MZ\x90\x00", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff", b"GIF8",
    b"%PDF", b"\x1f\x8b", b"\xca\xfe\xba\xbe", b"SQLite format 3", b"\x00asm",
)


def decode_text(data: bytes) -> str | None:
    """Content sniffing: reject binaries regardless of their extension."""
    if data.startswith(_BINARY_MAGIC) or b"\x00" in data:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    controls = sum(1 for c in text[:4000] if ord(c) < 32 and c not in "\t\n\r\f\x1b")
    if controls > 8:
        return None
    return text.replace("\r\n", "\n").replace("\r", "\n")
