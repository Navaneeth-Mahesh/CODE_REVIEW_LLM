"""Manifest parsing, framework detection and optional OSV vulnerability lookup."""

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath

import httpx

from app.services.findings import make_finding

FRAMEWORKS: dict[str, dict[str, str]] = {
    "npm": {
        "react": "React", "next": "Next.js", "vue": "Vue", "nuxt": "Nuxt", "@angular/core": "Angular",
        "svelte": "Svelte", "express": "Express", "fastify": "Fastify", "koa": "Koa", "@nestjs/core": "NestJS",
        "vite": "Vite", "tailwindcss": "Tailwind CSS", "mongoose": "Mongoose", "@prisma/client": "Prisma",
        "prisma": "Prisma", "sequelize": "Sequelize", "typeorm": "TypeORM", "redux": "Redux",
        "@reduxjs/toolkit": "Redux Toolkit", "electron": "Electron", "react-native": "React Native",
        "jest": "Jest", "vitest": "Vitest", "framer-motion": "Framer Motion", "three": "Three.js",
        "socket.io": "Socket.IO", "drizzle-orm": "Drizzle", "react-router-dom": "React Router",
    },
    "PyPI": {
        "fastapi": "FastAPI", "flask": "Flask", "django": "Django", "djangorestframework": "Django REST Framework",
        "sqlalchemy": "SQLAlchemy", "pydantic": "Pydantic", "pytest": "pytest", "numpy": "NumPy",
        "pandas": "pandas", "torch": "PyTorch", "tensorflow": "TensorFlow", "scikit-learn": "scikit-learn",
        "streamlit": "Streamlit", "celery": "Celery", "sqlmodel": "SQLModel", "tornado": "Tornado",
    },
    "Maven": {"spring-boot": "Spring Boot", "spring-core": "Spring", "hibernate": "Hibernate", "junit": "JUnit"},
    "Go": {"github.com/gin-gonic/gin": "Gin", "github.com/labstack/echo": "Echo", "github.com/gofiber/fiber": "Fiber", "gorm.io/gorm": "GORM"},
    "crates.io": {"actix-web": "Actix Web", "axum": "Axum", "tokio": "Tokio", "rocket": "Rocket", "serde": "Serde"},
    "RubyGems": {"rails": "Ruby on Rails", "sinatra": "Sinatra", "rspec": "RSpec"},
    "Packagist": {"laravel/framework": "Laravel", "symfony/symfony": "Symfony", "symfony/framework-bundle": "Symfony"},
    "NuGet": {"Microsoft.AspNetCore": "ASP.NET Core", "Microsoft.EntityFrameworkCore": "Entity Framework Core"},
}
_PY_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*([<>=!~^].*)?$")


def _exact(spec: str) -> str:
    match = re.fullmatch(r"\s*(?:==\s*)?v?(\d+(?:\.\d+){1,3}(?:[-+.][0-9A-Za-z.]+)?)\s*", spec or "")
    return match.group(1) if match else ""


def parse_manifests(files: dict[str, str]) -> tuple[list[dict], list[str]]:
    deps: list[dict] = []
    problems: list[str] = []
    locked: dict[tuple[str, str], str] = {}

    def add(name, spec, ecosystem, manifest, dev=False):
        if name and len(name) < 200:
            deps.append({"name": name, "spec": str(spec or "").strip()[:80], "version": _exact(str(spec or "")),
                         "ecosystem": ecosystem, "manifest": manifest, "dev": dev})

    for path, content in files.items():
        name = PurePosixPath(path).name.lower()
        folder = str(PurePosixPath(path).parent)
        try:
            if name == "package-lock.json":
                for key, info in json.loads(content).get("packages", {}).items():
                    if key.startswith("node_modules/") and key.count("node_modules/") == 1:
                        locked[(folder, key.removeprefix("node_modules/"))] = info.get("version", "")
            elif name == "package.json":
                data = json.loads(content)
                for section, dev in (("dependencies", False), ("devDependencies", True), ("peerDependencies", False)):
                    for dep, spec in (data.get(section) or {}).items():
                        add(dep, spec, "npm", path, dev)
            elif re.match(r"^requirements[\w.-]*\.txt$", name):
                for line in content.split("\n"):
                    line = line.split("#")[0].split(";")[0].strip()
                    match = _PY_REQ.match(line)
                    if match and not line.startswith("-"):
                        add(match.group(1), match.group(2), "PyPI", path, "dev" in name)
            elif name == "pyproject.toml":
                data = tomllib.loads(content)
                items = list(data.get("project", {}).get("dependencies", []))
                for group in data.get("project", {}).get("optional-dependencies", {}).values():
                    items += group
                for item in items:
                    match = _PY_REQ.match(item.split(";")[0])
                    if match:
                        add(match.group(1), match.group(2), "PyPI", path)
                for dep, spec in data.get("tool", {}).get("poetry", {}).get("dependencies", {}).items():
                    if dep != "python":
                        add(dep, spec if isinstance(spec, str) else "", "PyPI", path)
            elif name == "pipfile":
                data = tomllib.loads(content)
                for section, dev in (("packages", False), ("dev-packages", True)):
                    for dep, spec in data.get(section, {}).items():
                        add(dep, spec if isinstance(spec, str) else "", "PyPI", path, dev)
            elif name == "go.mod":
                for match in re.finditer(r"(?m)^\s*(?:require\s+)?([\w.-]+\.[a-z]+/\S+)\s+v(\S+)", content):
                    add(match.group(1), match.group(2), "Go", path)
            elif name == "cargo.toml":
                data = tomllib.loads(content)
                for section, dev in (("dependencies", False), ("dev-dependencies", True)):
                    for dep, spec in data.get(section, {}).items():
                        add(dep, spec if isinstance(spec, str) else spec.get("version", ""), "crates.io", path, dev)
            elif name == "pom.xml":
                if "<!ENTITY" in content or "<!DOCTYPE" in content:
                    problems.append(f"{path}: skipped because it declares XML entities.")
                    continue
                for node in ET.fromstring(content).iter():
                    if node.tag.split("}")[-1] in ("dependency", "parent"):
                        parts = {c.tag.split("}")[-1]: (c.text or "").strip() for c in node}
                        if parts.get("artifactId"):
                            add(f"{parts.get('groupId', '')}:{parts['artifactId']}", parts.get("version", ""), "Maven", path)
            elif name in ("build.gradle", "build.gradle.kts"):
                for match in re.finditer(r"""(?:implementation|api|testImplementation)\s*\(?\s*["']([^:"']+:[^:"']+)(?::([^"']+))?["']""", content):
                    add(match.group(1), match.group(2), "Maven", path)
            elif name == "gemfile":
                for match in re.finditer(r"""(?m)^\s*gem\s+["']([\w-]+)["'](?:\s*,\s*["']([^"']+)["'])?""", content):
                    add(match.group(1), match.group(2), "RubyGems", path)
            elif name == "composer.json":
                data = json.loads(content)
                for section, dev in (("require", False), ("require-dev", True)):
                    for dep, spec in (data.get(section) or {}).items():
                        if "/" in dep:
                            add(dep, spec, "Packagist", path, dev)
            elif name.endswith(".csproj"):
                for match in re.finditer(r'<PackageReference\s+Include="([^"]+)"(?:\s+Version="([^"]+)")?', content):
                    add(match.group(1), match.group(2), "NuGet", path)
        except (ValueError, ET.ParseError, AttributeError, TypeError):
            problems.append(f"{path}: could not be parsed.")

    for dep in deps:
        if dep["ecosystem"] == "npm":
            version = locked.get((str(PurePosixPath(dep["manifest"]).parent), dep["name"]))
            if version:
                dep["version"] = version
    return deps, problems


def detect_frameworks(deps: list[dict], files: dict[str, str]) -> list[dict]:
    found: dict[str, dict] = {}
    for dep in deps:
        table = FRAMEWORKS.get(dep["ecosystem"], {})
        label = table.get(dep["name"]) or table.get(dep["name"].lower())
        if not label and dep["ecosystem"] in ("Maven", "NuGet", "Go"):
            label = next((v for k, v in table.items() if k in dep["name"]), None)
        if label:
            found.setdefault(label, {"name": label, "evidence": f"{dep['name']} declared in {dep['manifest']}"})
    # Import statements are evidence too, for projects without a manifest.
    imports = [
        ("FastAPI", r"(?m)^\s*(from fastapi[\s.]|import fastapi\b)"),
        ("Flask", r"(?m)^\s*(from flask[\s.]|import flask\b)"),
        ("Django", r"(?m)^\s*(from django[\s.]|import django\b)"),
        ("React", r"""(?m)^\s*import .*from ['"]react['"]"""),
        ("Express", r"""require\(['"]express['"]\)|from ['"]express['"]"""),
        ("Spring Boot", r"(?m)^import org\.springframework\.boot"),
    ]
    for path, content in files.items():
        if not path.endswith((".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".mjs", ".cjs")):
            continue
        for label, pattern in imports:
            if label not in found and re.search(pattern, content):
                found[label] = {"name": label, "evidence": f"imported in {path}"}
    return sorted(found.values(), key=lambda f: f["name"])


def check_vulnerabilities(deps: list[dict], enabled: bool, client: httpx.Client | None = None) -> tuple[list[dict], dict]:
    if not enabled:
        return [], {"status": "disabled", "detail": "Dependency vulnerability lookup is turned off (ENABLE_OSV=false)."}
    pinned = [d for d in deps if d["version"]]
    unpinned = len(deps) - len(pinned)
    if not pinned:
        return [], {"status": "skipped", "detail": "No exactly pinned dependency versions to check. Add a lockfile or pin versions."}
    pinned = pinned[:300]
    own = client is None
    client = client or httpx.Client(timeout=15)
    try:
        response = client.post(
            "https://api.osv.dev/v1/querybatch",
            json={"queries": [{"package": {"name": d["name"], "ecosystem": d["ecosystem"]}, "version": d["version"]} for d in pinned]},
        )
        response.raise_for_status()
        results = response.json()["results"]
    except (httpx.HTTPError, ValueError, KeyError):
        return [], {"status": "unavailable", "detail": "The OSV vulnerability database could not be reached. Dependencies were NOT checked."}
    finally:
        if own:
            client.close()
    findings = []
    for dep, result in zip(pinned, results):
        ids = [v["id"] for v in result.get("vulns", [])]
        if not ids:
            continue
        findings.append(
            make_finding(
                rule="vulnerable-dependency", title=f"Known vulnerabilities in {dep['name']} {dep['version']}",
                severity="high", path=dep["manifest"], line=1, category="dependency", kind="security",
                confidence="high", engine="osv",
                description=f"OSV lists {len(ids)} advisory(ies): {', '.join(ids[:6])}.",
                why="Published vulnerabilities may be exploitable depending on how the package is used.",
                fix="Upgrade to a fixed version listed on https://osv.dev.",
            )
        )
    detail = f"Checked {len(pinned)} pinned dependencies against OSV."
    if unpinned:
        detail += f" {unpinned} without an exact version were not checked."
    return findings, {"status": "completed", "detail": detail}
