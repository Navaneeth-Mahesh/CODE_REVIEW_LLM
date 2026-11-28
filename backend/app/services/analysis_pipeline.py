"""The ten analysis stages. Progress is written to the database as work actually happens."""

import logging
import posixpath
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select, update

from app.ai import analysis_engine
from app.ai.providers.base import LLMError
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.project import Project, ProjectFile, utcnow
from app.services import architecture_analyzer as arch
from app.services import code_parser, dependency_analyzer, dsa_detector, project_scanner, static_analysis
from app.services.findings import SEVERITY_ORDER
from app.services.secret_scan import scan_secrets
from app.services.semgrep_runner import run_semgrep

log = logging.getLogger("codeclarity.pipeline")
executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="analysis")

STAGES = [
    ("structure", "Reading project structure"),
    ("languages", "Detecting programming languages"),
    ("dependencies", "Identifying frameworks and dependencies"),
    ("parsing", "Parsing source files"),
    ("symbols", "Extracting functions and classes"),
    ("quality", "Analysing code quality"),
    ("bugs", "Detecting potential bugs"),
    ("security", "Checking security issues"),
    ("architecture", "Understanding project architecture"),
    ("ai", "Generating AI insights"),
]
MAX_FINDINGS = 2000
BUG_CATEGORIES = {"syntax", "logic", "runtime"}


def initial_progress() -> dict:
    return {
        "stages": [{"key": k, "label": l, "status": "pending", "detail": "", "done": 0, "total": 0} for k, l in STAGES],
        "completed": 0, "total": len(STAGES), "error": None, "warnings": [], "started_at": utcnow().isoformat(), "finished_at": None,
    }


class Cancelled(Exception):
    pass


class Tracker:
    def __init__(self, db, project: Project):
        self.db, self.project = db, project
        self.state = initial_progress()
        self.current = 0
        self._last = 0.0

    def save(self):
        result = self.db.execute(
            update(Project).where(Project.id == self.project.id).values(progress={**self.state, "stages": [dict(s) for s in self.state["stages"]]})
        )
        self.db.commit()
        if result.rowcount == 0:
            raise Cancelled  # project was deleted while being analysed

    def start(self, key: str, total: int = 0):
        self.current = next(i for i, (k, _) in enumerate(STAGES) if k == key)
        self.state["stages"][self.current].update(status="running", total=total, done=0)
        self.save()

    def tick(self, done: int):
        self.state["stages"][self.current]["done"] = done
        if time.monotonic() - self._last > 0.25:
            self._last = time.monotonic()
            self.save()

    def finish(self, detail: str, status: str = "done"):
        stage = self.state["stages"][self.current]
        stage.update(status=status, detail=detail, done=stage["total"])
        self.state["completed"] += 1
        self.save()


def start_analysis(project_id: str) -> None:
    executor.submit(run_analysis, project_id)


def run_analysis(project_id: str) -> None:
    db = SessionLocal()
    tracker = None
    try:
        project = db.get(Project, project_id)
        if project is None:
            return
        tracker = Tracker(db, project)
        analysis, status = _analyse(db, project, tracker)
        tracker.state["finished_at"] = utcnow().isoformat()
        tracker.save()
        db.execute(update(Project).where(Project.id == project_id).values(analysis=analysis, status=status))
        db.commit()
    except Cancelled:
        db.rollback()
    except Exception:
        log.exception("Analysis failed for project %s", project_id)
        db.rollback()
        if tracker:
            stage = tracker.state["stages"][tracker.current]
            stage["status"] = "failed"
            tracker.state["error"] = f"Analysis stopped during “{stage['label']}”. You can retry. Details are in the server log."
            tracker.state["finished_at"] = utcnow().isoformat()
            db.execute(update(Project).where(Project.id == project_id).values(status="failed", progress=tracker.state))
            db.commit()
    finally:
        db.close()


def _analyse(db, project: Project, t: Tracker) -> tuple[dict, str]:
    settings = get_settings()

    t.start("structure")
    files = list(db.scalars(select(ProjectFile).where(ProjectFile.project_id == project.id).order_by(ProjectFile.path)))
    contents = {f.path: f.content for f in files}
    folders = project_scanner.folder_count(list(contents))
    t.finish(f"{len(files)} files in {folders} folders")

    t.start("languages")
    languages = project_scanner.language_breakdown(files)
    t.finish(", ".join(l["name"] for l in languages[:5]) or "No programming languages detected")

    t.start("dependencies")
    deps, manifest_problems = dependency_analyzer.parse_manifests(contents)
    frameworks = dependency_analyzer.detect_frameworks(deps, contents)
    t.finish(f"{len(deps)} dependencies, {len(frameworks)} frameworks")

    source = [f for f in files if code_parser.grammar_for(f.path, f.language)]
    t.start("parsing", len(source))
    parsed: dict[str, code_parser.ParsedFile] = {}
    failed: list[str] = []
    for index, f in enumerate(source, 1):
        try:
            parsed[f.path] = code_parser.parse_file(f.path, f.language, f.content)
        except Exception:
            log.warning("Could not parse a file", exc_info=True)
            failed.append(f.path)
        t.tick(index)
    unsupported = sorted(f.path for f in files if f.category == "source" and not code_parser.grammar_for(f.path, f.language))
    # Files read by the pure-Python parser because a native Tree-sitter module did not load.
    fallback: Counter = Counter(f.language for f in source if f.path in parsed and parsed[f.path].engine == "fallback")
    t.finish(f"{len(parsed)} of {len(source)} files parsed" + (f", {len(unsupported)} without a parser" if unsupported else "")
             + (f", {sum(fallback.values())} with the fallback parser" if fallback else ""))

    t.start("symbols", len(parsed))
    symbols: list[dict] = []
    for index, (path, p) in enumerate(parsed.items(), 1):
        symbols.extend(s.as_dict() for s in p.symbols)
        t.tick(index)
    functions = sum(s["kind"] in ("function", "method") for s in symbols)
    classes = sum(s["kind"] in ("class", "struct") for s in symbols)
    t.finish(f"{functions} functions, {classes} classes")

    code_files = [f for f in files if f.language]
    t.start("quality", len(code_files))
    findings: list[dict] = []
    dsa_hits: list[dict] = []
    check_failures: list[str] = []
    empty = code_parser.ParsedFile()
    for index, f in enumerate(code_files, 1):
        p = parsed.get(f.path, empty)
        try:
            findings.extend(static_analysis.analyze_file(f.path, f.language, f.content, p))
            dsa_hits.extend(dsa_detector.detect(f.path, f.language, f.content, p))
        except Exception:
            log.warning("Rule evaluation failed for a file", exc_info=True)
            check_failures.append(f.path)
        t.tick(index)
    findings.extend(static_analysis.find_duplicates({f.path: (f.language, f.content) for f in code_files}))
    t.finish(f"{len(code_files) - len(check_failures)} files checked against built-in rules")

    t.start("bugs")
    bugs = sum(f["category"] in BUG_CATEGORIES for f in findings)
    t.finish(f"{bugs} potential syntax, logic or runtime problems")

    t.start("security", len(files))
    for index, f in enumerate(files, 1):
        if f.category != "lockfile":
            findings.extend(scan_secrets(f.path, f.content))
        t.tick(index)
    semgrep_findings, semgrep_status = run_semgrep({f.path: f.content for f in code_files}, settings)
    # Do not report the same problem twice when both engines find it.
    existing = {(f["path"], f["line"], f["category"]) for f in findings}
    findings.extend(f for f in semgrep_findings if (f["path"], f["line"], f["category"]) not in existing)
    vulns, osv_status = dependency_analyzer.check_vulnerabilities(deps, settings.enable_osv)
    findings.extend(vulns)
    security_count = sum(f["kind"] == "security" for f in findings)
    t.finish(f"{security_count} security findings")

    t.start("architecture", len(files))
    resolver = arch.Resolver(contents)
    edges: dict[tuple[str, str, str], dict] = {}
    routes, calls, models = [], [], []
    external: Counter = Counter()
    for index, f in enumerate(files, 1):
        p = parsed.get(f.path, empty)
        for imp in p.imports:
            targets = resolver.resolve(f.path, f.language, imp)
            for target in targets:
                edges.setdefault((f.path, target, "import"), {
                    "source": f.path, "target": target, "type": "import", "detail": f"imports {imp['module']}",
                    "certainty": "resolved import", "line": imp["line"]})
            if not targets and not imp["module"].startswith((".", "rel:", "mod:")):
                external[imp["module"]] += 1
        if f.language == "HTML":
            for m in re.finditer(r"""<(?:script|link)\b[^>]*?(?:src|href)=["']([^"':?#]+\.(?:js|ts|tsx|jsx|mjs|css))["']""", f.content):
                ref = m.group(1)
                base = posixpath.dirname(f.path)
                target = posixpath.normpath(posixpath.join(base, ref.lstrip("/")))
                if target in contents:
                    edges[(f.path, target, "import")] = {
                        "source": f.path, "target": target, "type": "import", "detail": f"loads {ref}",
                        "certainty": "resolved reference", "line": f.content.count("\n", 0, m.start()) + 1}
        if f.category == "source":
            routes.extend(arch.find_routes(f.path, f.language, f.content))
            calls.extend(arch.find_http_calls(f.path, f.language, f.content))
            models.extend(arch.find_db_models(f.path, f.language, f.content, p))
        t.tick(index)
    for edge in arch.match_calls(calls, routes):
        edges.setdefault((edge["source"], edge["target"], "http"), edge)

    imported = {e["target"] for e in edges.values() if e["type"] == "import"}
    entries = project_scanner.entry_points(files, imported)
    entry_set = {e["path"] for e in entries}
    route_files, model_files = Counter(r["path"] for r in routes), Counter(m["path"] for m in models)
    degree: Counter = Counter()
    for e in edges.values():
        degree[e["source"]] += 1
        degree[e["target"]] += 2
    symbol_map: dict[str, list[str]] = defaultdict(list)
    for s in symbols:
        symbol_map[s["path"]].append(s["name"])
    issue_count = Counter(f["path"] for f in findings)
    nodes = []
    for f in files:
        if f.category in ("lockfile", "docs") or (f.category == "config" and not degree[f.path]):
            continue
        importance = degree[f.path] + 12 * (f.path in entry_set) + 3 * route_files[f.path] + 2 * model_files[f.path] + min(len(symbol_map[f.path]), 10) * 0.5
        nodes.append({
            "id": f.path, "label": f.path.rsplit("/", 1)[-1], "language": f.language, "lines": f.lines,
            "layer": arch.classify_layer(f.path, f.language, f.category, f.content, f.path in route_files, f.path in model_files),
            "entry": f.path in entry_set, "importance": round(importance, 1), "symbols": symbol_map[f.path][:30],
            "routes": [r for r in routes if r["path"] == f.path][:30], "models": [m["name"] for m in models if m["path"] == f.path],
            "issues": issue_count[f.path],
        })
    nodes.sort(key=lambda n: -n["importance"])
    important = [n["id"] for n in nodes if n["importance"] > 0][:20]
    t.finish(f"{len(edges)} verified relationships, {len(routes)} API routes, {len(models)} data models")

    unique = list({f["id"]: f for f in findings}.values())
    unique.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["path"], f["line"]))
    truncated = max(0, len(unique) - MAX_FINDINGS)

    warnings = list(manifest_problems)
    if fallback:
        listing = ", ".join(f"{name} ({count} file{'s' if count != 1 else ''})" for name, count in sorted(fallback.items()))
        warnings.append(f"The built-in fallback parser was used for {listing} because the Tree-sitter parser could not run. "
                        "Functions, classes and imports are still listed, but may be less precise.")
    if failed:
        warnings.append(f"{len(failed)} file(s) could not be parsed.")
    if check_failures:
        warnings.append(f"{len(check_failures)} file(s) could not be checked.")
    if truncated:
        warnings.append(f"Only the {MAX_FINDINGS} most severe findings are kept ({truncated} omitted).")

    analysis = {
        "generated_at": utcnow().isoformat(),
        "metrics": {},
        "languages": languages, "frameworks": frameworks, "dependencies": deps[:500],
        "entry_points": entries, "important_files": important, "symbols": symbols[:6000],
        "findings": unique[:MAX_FINDINGS],
        "architecture": {
            "nodes": nodes[:600], "edges": list(edges.values())[:2000], "routes": routes[:300], "models": models[:200],
            "external": [{"name": n, "count": c} for n, c in external.most_common(30)],
        },
        "dsa": dsa_detector.summarize(dsa_hits),
        "tools": {"semgrep": semgrep_status, "osv": osv_status},
        "coverage": {
            "stored_files": len(files), "parsed_files": len(parsed), "unsupported_files": unsupported[:100],
            "failed_files": (failed + check_failures)[:100], "excluded": project.meta.get("excluded_counts", {}),
            "fallback_parsed": dict(fallback),
        },
        "ai": {"status": "pending", "message": "", "summary": None, "review": None},
        "warnings": warnings,
    }
    analysis["metrics"] = {
        "files_analysed": len(parsed), "files_total": len(files), "lines": sum(f.lines for f in code_files),
        "functions": functions, "classes": classes,
        "issues": sum(f["kind"] == "quality" for f in unique), "security": sum(f["kind"] == "security" for f in unique),
    }

    t.start("ai")

    def publish(ai: dict) -> None:
        """Make the results readable now; AI insights are filled in as they arrive."""
        analysis["ai"] = ai
        t.state["results_ready"] = True
        t.save()
        db.execute(update(Project).where(Project.id == project.id).values(analysis={**analysis, "ai": ai}))
        db.commit()

    if not settings.ai_configured:
        message = "AI insights were not generated: no AI provider key (such as GEMINI_API_KEY) is configured on the server."
        analysis["ai"] = {"status": "not_configured", "message": message, "summary": None, "review": None}
        t.finish(message, "skipped")
        warnings.append(message)
    else:
        publish({"status": "running", "message": "", "summary": None, "review": None})
        try:
            analysis["ai"] = analysis_engine.generate_insights(db, project, dict(analysis), contents, publish)
            if analysis["ai"]["status"] == "completed":
                t.finish("Project summary and review generated")
            else:
                t.finish(analysis["ai"]["message"], "failed")
                warnings.append(analysis["ai"]["message"])
        except Cancelled:
            raise
        except LLMError as exc:
            analysis["ai"] = {"status": "failed", "message": exc.message, "summary": None, "review": None}
            t.finish(exc.message, "failed")
            warnings.append(exc.message)
        except Exception:
            log.exception("AI stage failed")
            message = "AI insights failed unexpectedly. Static results are complete."
            analysis["ai"] = {"status": "failed", "message": message, "summary": None, "review": None}
            t.finish(message, "failed")
            warnings.append(message)
    t.state["warnings"] = warnings
    t.save()
    return analysis, "completed_with_warnings" if warnings else "completed"
