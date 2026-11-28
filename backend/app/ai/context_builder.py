"""Token-aware selection of the project material sent to the model.

Everything is redacted for secrets before it is wrapped as untrusted data.
"""

import math
import re
from collections import Counter

from app.ai.prompts.common import untrusted
from app.core.security import redact

CHARS_PER_TOKEN = 3.5


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def numbered(content: str, start: int = 1, end: int | None = None) -> str:
    lines = redact(content).split("\n")
    end = len(lines) if end is None else min(end, len(lines))
    return "\n".join(f"{n:>5}| {lines[n - 1][:500]}" for n in range(max(1, start), end + 1))


class ContextBuilder:
    def __init__(self, budget_tokens: int):
        self.budget = budget_tokens
        self.used = 0
        self.blocks: list[str] = []
        self.references: list[dict] = []

    @property
    def remaining(self) -> int:
        return self.budget - self.used

    def add(self, label: str, body: str, reference: dict | None = None, clip: bool = False) -> bool:
        block = untrusted(label, body)
        cost = estimate_tokens(block)
        if cost > self.remaining:
            if not clip or self.remaining < 200:
                return False
            keep = int((self.remaining - 80) * CHARS_PER_TOKEN)
            block = untrusted(label + " (truncated)", body[:keep])
            cost = estimate_tokens(block)
        self.blocks.append(block)
        self.used += cost
        if reference and reference not in self.references:
            self.references.append(reference)
        return True

    def text(self) -> str:
        return "\n\n".join(self.blocks)


def project_profile(analysis: dict, contents: dict[str, str], max_paths: int = 300) -> str:
    m = analysis.get("metrics", {})
    arch = analysis.get("architecture", {})
    paths = sorted(contents)
    lines = [
        "Languages: " + ", ".join(f"{l['name']} ({l['percent']}%)" for l in analysis.get("languages", [])),
        "Frameworks: " + ", ".join(f"{f['name']} [{f['evidence']}]" for f in analysis.get("frameworks", [])),
        "Entry points: " + "; ".join(f"{e['path']} ({e['reason']})" for e in analysis.get("entry_points", [])),
        f"Counts: {m.get('files_total', len(paths))} files, {m.get('functions', 0)} functions, {m.get('classes', 0)} classes",
        "Dependencies: " + ", ".join(sorted({d["name"] for d in analysis.get("dependencies", [])})[:80]),
        "API routes: " + "; ".join(f"{r['method']} {r['route']} -> {r['path']}:{r['line']}" for r in arch.get("routes", [])[:60]),
        "Data models: " + "; ".join(f"{x['name']} ({x['orm']}) in {x['path']}" for x in arch.get("models", [])[:40]),
        "Files:\n" + "\n".join(paths[:max_paths]) + (f"\n... and {len(paths) - max_paths} more" if len(paths) > max_paths else ""),
    ]
    return redact("\n".join(lines))


_WORD = re.compile(r"[A-Za-z][a-z]+|[A-Z]+(?![a-z])|\d+")
_STOP = set("the a an is are of to in on and or how what which where does do this that it its i my me can explain "
            "project code file files function used use using with for from be like show tell about work works".split())
SYNONYMS = {
    "authentication": ["auth", "login", "token", "password", "session", "jwt"],
    "auth": ["login", "token", "password", "session"],
    "database": ["db", "sql", "engine", "session", "model", "connect", "connection", "mongo", "prisma"],
    "api": ["route", "router", "endpoint", "request", "fetch", "controller", "axios"],
    "frontend": ["fetch", "axios", "api", "component", "client"],
    "backend": ["server", "route", "service", "api"],
    "dsa": ["sort", "search", "map", "queue", "stack", "tree", "graph"],
    "test": ["spec", "assert"],
}


def terms(text: str) -> list[str]:
    out = []
    for word in _WORD.findall(text):
        w = word.lower()
        if len(w) > 1 and w not in _STOP:
            out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def chunk_file(path: str, content: str, symbols: list[dict], size: int = 90) -> list[tuple[int, int, str]]:
    """Split on top-level symbols, falling back to fixed windows. Returns (start, end, name)."""
    total = content.count("\n") + 1
    if total <= size:
        return [(1, total, "")]
    spans = sorted(
        (s["start_line"], s["end_line"], s["name"]) for s in symbols if s["path"] == path and s["end_line"] - s["start_line"] <= size * 2
    )
    chunks: list[tuple[int, int, str]] = []
    cursor = 1
    for start, end, name in spans:
        if start < cursor:
            continue
        while start - cursor > 0:
            stop = min(start - 1, cursor + size - 1)
            chunks.append((cursor, stop, ""))
            cursor = stop + 1
        chunks.append((start, end, name))
        cursor = end + 1
    while cursor <= total:
        stop = min(total, cursor + size - 1)
        chunks.append((cursor, stop, ""))
        cursor = stop + 1
    return chunks


def retrieve(question: str, contents: dict[str, str], analysis: dict, focus: str = "", limit: int = 40):
    """Rank chunks by BM25-style overlap with the question, plus path and structure signals."""
    query = terms(question)
    for t in list(query):
        query.extend(SYNONYMS.get(t, []))
    query_set = set(query)
    symbols = analysis.get("symbols", [])
    by_path: dict[str, list[dict]] = {}
    for s in symbols:
        by_path.setdefault(s["path"], []).append(s)

    chunks = []
    for path, content in contents.items():
        if path.lower().endswith((".lock", "-lock.json", "-lock.yaml", ".sum")):
            continue
        lines = content.split("\n")
        for start, end, name in chunk_file(path, content, by_path.get(path, [])):
            body = "\n".join(lines[start - 1 : end])
            chunks.append((path, start, end, name, Counter(terms(body)), set(terms(path + " " + name))))
    if not chunks:
        return []
    frequency = Counter(t for c in chunks for t in query_set if t in c[4])
    average = sum(sum(c[4].values()) for c in chunks) / len(chunks) or 1
    entries = {e["path"] for e in analysis.get("entry_points", [])}
    important = analysis.get("important_files", [])[:8]
    mentioned = {p for p in contents if p in question or p.rsplit("/", 1)[-1].lower() in question.lower()}

    scored = []
    for path, start, end, name, bag, head in chunks:
        length = sum(bag.values())
        score = 0.0
        for t in query_set:
            tf = bag.get(t, 0)
            if tf:
                idf = math.log(1 + (len(chunks) - frequency[t] + 0.5) / (frequency[t] + 0.5))
                score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / average))
            if t in head:
                score += 2.5
        if name and name.lower() in question.lower() and len(name) > 2:
            score += 12
        if path in mentioned:
            score += 10
        if path == focus:
            score += 15
        if path in entries and start == 1:
            score += 1.5
        if path in important and start == 1:
            score += 0.75
        if path.lower().startswith("readme") and start == 1:
            score += 1.0
        if score > 0:
            scored.append((score, path, start, end, name))
    scored.sort(key=lambda x: (-x[0], x[1], x[2]))
    return scored[:limit]
