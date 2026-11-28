"""Builds a file graph from relationships that are visible in the source code."""

import json
import posixpath
import re
from pathlib import PurePosixPath

from app.services.code_parser import ParsedFile

JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".json", ".css", ".scss")

ROUTE_PATTERNS = [
    # FastAPI / Flask decorators
    ({"Python"}, r"""@\s*\w+(?:\.\w+)*\.(get|post|put|patch|delete|websocket)\(\s*\n?\s*(?:path\s*=\s*)?["']([^"']*)["']""", "decorator"),
    ({"Python"}, r"""@\s*\w+(?:\.\w+)*\.route\(\s*["']([^"']*)["'](?:[^)]*methods\s*=\s*[\[(]([^\])]*))?""", "flask"),
    ({"Python"}, r"""(?<![\w.])(?:re_)?path\(\s*r?["']([^"']*)["']\s*,""", "django"),
    ({"JavaScript", "TypeScript"}, r"""\b(?:app|router|server|api|fastify|\w+Router)\.(get|post|put|patch|delete|all)\(\s*["'`](/[^"'`]*)["'`]""", "decorator"),
    ({"Java"}, r"""@(Get|Post|Put|Patch|Delete|Request)Mapping\(\s*(?:(?:value|path)\s*=\s*)?"([^"]*)\"""", "spring"),
    ({"Go"}, r"""\b\w+\.(GET|POST|PUT|PATCH|DELETE|HandleFunc|Handle)\(\s*"(/[^"]*)\"""", "decorator"),
]
CALL_PATTERN = re.compile(
    r"""(?:\bfetch|\baxios(?:\.(get|post|put|patch|delete))?|\b(?:api|client|http|\$http)\.(get|post|put|patch|delete)|\brequest(?:<[^>()]*>)?)\s*(?:<[^()]*?>)?\(\s*(["'`])((?:https?://[^/"'`]+)?/[^"'`\s]*)\3""")


def find_routes(path: str, language: str, content: str) -> list[dict]:
    routes = []
    prefix = ""
    match = re.search(r"""APIRouter\([^)]*prefix\s*=\s*["']([^"']+)["']""", content)
    if match:
        prefix = match.group(1)
    if language == "Java":
        match = re.search(r"""@RequestMapping\(\s*"([^"]*)"\s*\)\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:public\s+)?class""", content)
        if match:
            prefix = match.group(1)
    for languages, pattern, style in ROUTE_PATTERNS:
        if language not in languages:
            continue
        if style == "django" and PurePosixPath(path).name != "urls.py":
            continue
        for m in re.finditer(pattern, content):
            line = content.count("\n", 0, m.start()) + 1
            if style == "flask":
                methods = re.findall(r"\w+", m.group(2) or "") or ["GET"]
                method, route = ",".join(x.upper() for x in methods), m.group(1)
            elif style == "django":
                method, route = "ANY", "/" + m.group(1)
            elif style == "spring":
                if m.group(1) == "Request" and content[m.end():m.end() + 300].find("class ") != -1 and m.group(2) == prefix:
                    continue
                method = "ANY" if m.group(1) == "Request" else m.group(1).upper()
                route = m.group(2)
            else:
                method, route = m.group(1).upper(), m.group(2)
                if method in ("HANDLEFUNC", "HANDLE", "ALL"):
                    method = "ANY"
            full = posixpath.join("/", prefix.strip("/"), route.strip("/")) if prefix else (route or "/")
            routes.append({"method": method, "route": full, "path": path, "line": line})
    # Next.js file-system routes
    m = re.search(r"(?:^|/)(?:app/(api/.*?)/route|pages/(api/.*?))\.(?:ts|js|tsx|jsx)$", path)
    if m:
        route = "/" + (m.group(1) or m.group(2)).removesuffix("/index")
        methods = re.findall(r"export\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE)\b", content)
        for method in methods or ["ANY"]:
            routes.append({"method": method, "route": route, "path": path, "line": 1})
    return routes


def find_http_calls(path: str, language: str, content: str) -> list[dict]:
    if language not in ("JavaScript", "TypeScript", "Vue", "Svelte"):
        return []
    calls = []
    for m in CALL_PATTERN.finditer(content):
        # `router.get('/x', handler)` defines a route, it does not call one.
        before = content[max(0, m.start() - 8) : m.start()]
        after = content[m.end() : m.end() + 60]
        if re.match(r"\s*,\s*(async\s*)?(\(|function|\w+\s*=>|\w+\s*\))", after) and ("api." in m.group(0)) and "app" in before:
            continue
        url = re.sub(r"^https?://[^/]+", "", m.group(4)).split("?")[0]
        calls.append({"method": (m.group(1) or m.group(2) or "").upper(), "url": url, "path": path,
                      "line": content.count("\n", 0, m.start()) + 1})
    return calls


def find_db_models(path: str, language: str, content: str, parsed: ParsedFile) -> list[dict]:
    models = []
    lines = content.split("\n")
    for s in parsed.symbols:
        if s.kind != "class":
            continue
        head = s.signature
        body = "\n".join(lines[s.start_line - 1 : min(s.end_line, s.start_line + 60)])
        above = "\n".join(lines[max(0, s.start_line - 5) : s.start_line])
        orm = ""
        if language == "Python":
            if re.search(r"__tablename__|\bmapped_column\(|=\s*(db\.)?Column\(", body):
                orm = "SQLAlchemy"
            elif re.search(r"\(\s*models\.Model\b", head):
                orm = "Django"
            elif re.search(r"SQLModel.*table\s*=\s*True", head):
                orm = "SQLModel"
        elif language == "Java" and "@Entity" in above + body.split("{")[0]:
            orm = "JPA"
        elif language == "TypeScript" and re.search(r"@Entity\(", above + body.split("{")[0]):
            orm = "TypeORM"
        if orm:
            models.append({"name": s.name, "orm": orm, "path": path, "line": s.start_line})
    if path.endswith(".prisma"):
        for m in re.finditer(r"(?m)^model\s+(\w+)\s*\{", content):
            models.append({"name": m.group(1), "orm": "Prisma", "path": path, "line": content.count("\n", 0, m.start()) + 1})
    if language in ("JavaScript", "TypeScript"):
        for m in re.finditer(r"""(?:mongoose\.model|\bmodel)(?:<[^>]*>)?\(\s*["'](\w+)["']\s*,""", content):
            if "mongoose" in content:
                models.append({"name": m.group(1), "orm": "Mongoose", "path": path, "line": content.count("\n", 0, m.start()) + 1})
        for m in re.finditer(r"""sequelize\.define\(\s*["'](\w+)["']""", content):
            models.append({"name": m.group(1), "orm": "Sequelize", "path": path, "line": content.count("\n", 0, m.start()) + 1})
    return models


class Resolver:
    """Maps an import statement to a file in the project, or None."""

    def __init__(self, files: dict[str, str]):
        self.paths = set(files)
        self.aliases: list[tuple[str, str, str]] = []  # (scope dir, alias prefix, target dir)
        self.go_modules: list[tuple[str, str]] = []
        for path, content in files.items():
            name = PurePosixPath(path).name
            base = posixpath.dirname(path)
            if re.fullmatch(r"(tsconfig|jsconfig)([\w.]*)\.json", name):
                try:
                    cleaned = re.sub(r"(?m)^\s*//.*$|/\*(?:(?!\*/)[\s\S])*\*/(?=\s*[\n,}\]])", "", content)
                    options = json.loads(re.sub(r",(\s*[}\]])", r"\1", cleaned)).get("compilerOptions", {})
                    for alias, targets in (options.get("paths") or {}).items():
                        target = posixpath.normpath(posixpath.join(base, options.get("baseUrl", "."), targets[0].rstrip("*")))
                        self.aliases.append((base, alias.rstrip("*"), "" if target == "." else target))
                except (ValueError, IndexError, AttributeError, TypeError):
                    pass
            if name == "go.mod":
                m = re.search(r"(?m)^module\s+(\S+)", content)
                if m:
                    self.go_modules.append((m.group(1), base))

    def _first(self, candidates) -> str | None:
        for c in candidates:
            c = posixpath.normpath(c)
            if c in self.paths:
                return c
        return None

    def _js(self, base: str) -> str | None:
        stem = re.sub(r"\.(js|jsx|mjs|cjs)$", "", base)
        return self._first([base] + [base + e for e in JS_EXT] + [stem + e for e in JS_EXT]
                           + [f"{base}/index{e}" for e in JS_EXT])

    def _suffix(self, suffix: str, near: str) -> str | None:
        matches = [p for p in self.paths if p == suffix or p.endswith("/" + suffix)]
        if not matches:
            return None
        return max(matches, key=lambda p: (len(posixpath.commonpath([p, near])) if near else 0, -len(p)))

    def resolve(self, source: str, language: str, imp: dict) -> list[str]:
        module, names = imp["module"], imp["names"]
        folder = posixpath.dirname(source)
        out: list[str | None] = []
        if language == "Python":
            level = len(module) - len(module.lstrip("."))
            parts = module.lstrip(".").replace(".", "/")
            roots = []
            if level:
                base = folder
                for _ in range(level - 1):
                    base = posixpath.dirname(base)
                roots = [posixpath.join(base, parts) if parts else base]
            else:
                current = folder
                while True:
                    roots.append(posixpath.join(current, parts))
                    if not current:
                        break
                    current = posixpath.dirname(current)
                roots.append(posixpath.join("src", parts))
            for root in roots:
                submodules = [self._first([f"{root}/{n}.py" if root else f"{n}.py", f"{root}/{n}/__init__.py"]) for n in names]
                module_file = self._first([f"{root}.py", f"{root}/__init__.py"])
                found = [s for s in submodules if s]
                if found:
                    out = found
                    if module_file and len(found) < len(names):
                        out.append(module_file)
                    break
                if module_file:
                    out = [module_file]
                    break
        elif language in ("JavaScript", "TypeScript", "Vue", "Svelte"):
            if module.startswith("."):
                out = [self._js(posixpath.normpath(posixpath.join(folder, module)))]
            else:
                for scope, alias, target in self.aliases:
                    if alias and module.startswith(alias) and source.startswith(scope):
                        out = [self._js(posixpath.join(target, module[len(alias):]))]
                        break
        elif language in ("Java", "Kotlin"):
            if not module.endswith("*"):
                out = [self._suffix(module.replace(".", "/") + ".java", folder)]
        elif language in ("C", "C++"):
            if not module.startswith("<"):
                out = [self._first([posixpath.join(folder, module), module]) or self._suffix(module, folder)]
        elif language == "Go":
            for name, base in self.go_modules:
                if module == name or module.startswith(name + "/"):
                    target = posixpath.normpath(posixpath.join(base, module[len(name):].lstrip("/")))
                    out = sorted(p for p in self.paths if p.endswith(".go") and (posixpath.dirname(p) or ".") == target and not p.endswith("_test.go"))[:8]
        elif language == "Rust":
            if module.startswith("mod:"):
                name = module[4:]
                stem = PurePosixPath(source).stem
                base = folder if stem in ("main", "lib", "mod") else posixpath.join(folder, stem)
                out = [self._first([posixpath.join(base, name + ".rs"), posixpath.join(base, name, "mod.rs")])]
        elif language in ("Ruby", "PHP"):
            if module.startswith("rel:"):
                target = module[4:].lstrip("/")
                ext = ".rb" if language == "Ruby" else ".php"
                out = [self._first([posixpath.join(folder, target), posixpath.join(folder, target + ext), target])]
        return [p for p in dict.fromkeys(out) if p and p != source]


def _route_regex(route: str) -> re.Pattern:
    parts = []
    for segment in route.strip("/").split("/"):
        if re.fullmatch(r"\{[^}]+\}|:\w+\??|<[^>]+>|\[[^\]]+\]", segment):
            parts.append(r"[^/]+")
        else:
            parts.append(re.escape(segment))
    return re.compile("^/" + "/".join(parts) + "/?$")


def match_calls(calls: list[dict], routes: list[dict]) -> list[dict]:
    edges = []
    # A route made only of parameters (such as a catch-all) matches anything, so it proves nothing.
    routes = [r for r in routes if any(s and s[0] not in "{:<[*" for s in r["route"].split("/"))]
    for call in calls:
        url = re.sub(r"\$\{[^}]*\}", "PARAM", call["url"])
        if url.strip("/") in ("", "PARAM"):
            continue
        matches = []
        for r in routes:
            if r["path"] == call["path"] or (call["method"] and r["method"] != "ANY" and call["method"] not in r["method"].split(",")):
                continue
            if _route_regex(r["route"]).match(url):
                matches.append((r, "exact"))
        if not matches:
            # Routers are often mounted under a prefix such as /api; accept a suffix match of 2+ segments.
            for r in routes:
                segments = r["route"].strip("/").split("/")
                if len(segments) >= 2 and r["path"] != call["path"] and re.search(_route_regex(r["route"]).pattern[1:], url):
                    if not call["method"] or r["method"] == "ANY" or call["method"] in r["method"].split(","):
                        matches.append((r, "suffix"))
        if len({m[0]["path"] for m in matches}) == 1:
            route, how = matches[0]
            edges.append({"source": call["path"], "target": route["path"], "type": "http",
                          "detail": f"{call['method'] or 'request'} {call['url']} matches {route['method']} {route['route']}",
                          "certainty": "path match" if how == "exact" else "partial path match", "line": call["line"]})
    return edges


def classify_layer(path: str, language: str, category: str, content: str, has_routes: bool, has_models: bool) -> str:
    p = "/" + path.lower()
    name = PurePosixPath(p).name
    if category in ("config", "lockfile"):
        return "config"
    if category == "docs":
        return "docs"
    if re.search(r"/(tests?|__tests__|spec)/|[._-](test|spec)\.\w+$|/test_[^/]+$", p):
        return "test"
    if has_models:
        return "model"
    if has_routes:
        return "api"
    if re.search(r"/(services?|usecases?|repositor(y|ies)|providers?)/|service\.\w+$", p):
        return "service"
    if re.search(r"/(models?|entities|database|db|migrations)/", p) or language in ("SQL", "Prisma"):
        return "model"
    frontendish = language in ("HTML", "CSS", "SCSS", "Sass", "Less", "Vue", "Svelte") or name.endswith((".tsx", ".jsx"))
    if re.search(r"/components?/", p) and (frontendish or language in ("JavaScript", "TypeScript")):
        return "component"
    if frontendish or re.search(r"/(frontend|client|web|ui|pages|views|hooks|public)/", p):
        return "frontend"
    if re.search(r"/(backend|server|api|app|core|controllers?|routes?|middleware)/", p) or language in ("Python", "Java", "Go", "Rust", "PHP", "Ruby", "C#"):
        return "backend"
    return "other"
