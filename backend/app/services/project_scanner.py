"""Facts that can be read directly from the file list: structure, languages, entry points."""

import re
from collections import Counter
from pathlib import PurePosixPath


def language_breakdown(files: list) -> list[dict]:
    stats: dict[str, Counter] = {}
    for f in files:
        if f.language:
            stats.setdefault(f.language, Counter()).update({"files": 1, "lines": f.lines, "bytes": f.size})
    total = sum(s["lines"] for s in stats.values()) or 1
    return sorted(
        ({"name": k, "files": v["files"], "lines": v["lines"], "percent": round(v["lines"] * 100 / total, 1)} for k, v in stats.items()),
        key=lambda x: -x["lines"],
    )


def folder_count(paths: list[str]) -> int:
    folders = set()
    for path in paths:
        parts = PurePosixPath(path).parts[:-1]
        folders.update("/".join(parts[: i + 1]) for i in range(len(parts)))
    return len(folders)


ENTRY_NAMES = {
    "main.py", "app.py", "__main__.py", "manage.py", "wsgi.py", "asgi.py", "index.js", "index.ts",
    "main.js", "main.ts", "main.tsx", "main.jsx", "index.tsx", "index.jsx", "server.js", "server.ts",
    "app.js", "app.ts", "main.go", "main.rs", "lib.rs", "main.c", "main.cpp", "index.php", "program.cs",
    "index.html",
}


def entry_points(files: list, imported: set[str]) -> list[dict]:
    """A file is an entry point when the code or a manifest shows it starts the program."""
    found: dict[str, tuple[int, str]] = {}

    def add(path, score, reason):
        if path not in found or score > found[path][0]:
            found[path] = (score, reason)

    paths = {f.path for f in files}
    for f in files:
        name = PurePosixPath(f.path).name.lower()
        c = f.content
        if f.language == "Python" and re.search(r"""if __name__\s*==\s*['"]__main__['"]""", c):
            add(f.path, 90, "has an if __name__ == '__main__' block")
        if f.language == "Python" and re.search(r"(?m)^\w+\s*=\s*(FastAPI|Flask)\(", c):
            add(f.path, 95, "creates the web application object")
        if f.language in ("JavaScript", "TypeScript") and re.search(r"createRoot\(|ReactDOM\.render\(", c):
            add(f.path, 95, "mounts the React application")
        if f.language in ("JavaScript", "TypeScript") and re.search(r"\b(app|server)\.listen\(", c):
            add(f.path, 95, "starts a server with listen()")
        if f.language == "Java" and "static void main(" in c:
            add(f.path, 90, "declares a main method")
        if f.language in ("C", "C++") and re.search(r"(?m)^\s*(int|void)\s+main\s*\(", c):
            add(f.path, 90, "declares main()")
        if f.language == "Go" and re.search(r"(?m)^package main", c) and "func main()" in c:
            add(f.path, 90, "declares package main and func main")
        if name == "manage.py":
            add(f.path, 85, "Django management script")
        if name == "package.json":
            base = str(PurePosixPath(f.path).parent)
            m = re.search(r'"main"\s*:\s*"([^"]+)"', c)
            if m:
                target = str(PurePosixPath(base) / m.group(1).removeprefix("./")) if base != "." else m.group(1).removeprefix("./")
                if target in paths:
                    add(target, 80, f"declared as 'main' in {f.path}")
        if name in ENTRY_NAMES and f.path not in imported and f.path.count("/") <= 2:
            add(f.path, 50, "conventional entry file name and not imported elsewhere")
    return [{"path": p, "reason": r} for p, (s, r) in sorted(found.items(), key=lambda i: (-i[1][0], i[0].count("/"), i[0]))][:12]
