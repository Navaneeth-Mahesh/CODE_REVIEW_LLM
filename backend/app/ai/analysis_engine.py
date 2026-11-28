"""AI features: project insights, explanations, improvements, chat and README."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterator, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.ai.context_builder import ContextBuilder, chunk_file, estimate_tokens, numbered, project_profile, retrieve
from app.ai.prompts import chat as chat_prompt
from app.ai.prompts import code_explanation, code_review, project_summary, security_review
from app.ai.prompts.common import SYSTEM, untrusted
from app.ai.providers.base import LLMError, LLMProvider
from app.ai.providers.registry import build_providers
from app.ai.router import AIRouter
from app.core.config import get_settings
from app.core.security import redact
from app.models.project import AICacheEntry, Project
from app.schemas.ai import Explanation, Improvement, ProjectSummary, Readme, Review
from app.services.findings import make_finding

T = TypeVar("T", bound=BaseModel)
MAX_CHUNKS = 6
SUMMARY_TOKENS = 14_000
REVIEW_TOKENS = 20_000


def get_provider() -> LLMProvider | AIRouter:
    settings = get_settings()
    return AIRouter(build_providers(settings), settings.ai_hedge_seconds)


def get_router() -> AIRouter:
    provider = get_provider()
    return provider if isinstance(provider, AIRouter) else AIRouter([provider])


def _budget(provider: LLMProvider) -> int:
    return min(get_settings().ai_max_context_tokens, provider.context_tokens)


def _parse(raw: str, model: type[T]) -> T:
    """Accepts JSON wrapped in code fences, reasoning tags or surrounding sentences."""
    text = re.sub(r"(?s)^\s*<think>.*?</think>", "", raw).strip()
    if text.startswith("```"):
        text = re.sub(r"^```\w*\s*|\s*```$", "", text)
    try:
        data = json.loads(text, strict=False)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            raise
        data = json.JSONDecoder(strict=False).raw_decode(text, start)[0]
    # Some models wrap the object in a single key such as {"explanation": {...}}.
    if isinstance(data, dict) and len(data) == 1:
        inner = next(iter(data.values()))
        if isinstance(inner, dict) and not set(data) & set(model.model_fields):
            data = inner
    return model.model_validate(data)


def structured(provider: LLMProvider, prompt: str, model: type[T]) -> T:
    schema = model.model_json_schema()
    last: Exception | None = None
    raw = ""
    for attempt in range(2):
        extra = "" if attempt == 0 else "\n\nYour previous reply was not valid. Return only a JSON object that matches the schema."
        try:
            raw = provider.generate_json(SYSTEM, prompt + extra, schema)
            return _parse(raw, model)
        except (json.JSONDecodeError, ValidationError) as exc:
            last = exc
    # An explanation written as ordinary prose is still useful; show it and say so.
    prose = re.sub(r"(?s)<think>.*?</think>", "", raw).strip()
    if model is Explanation and len(prose) > 80 and not prose.startswith(("{", "[", "```")):
        return Explanation(what=prose[:12000], caveats=["The model answered in plain text, so this is not split into sections."])
    raise LLMError("bad_response", "The AI returned an answer in an unexpected format. Please retry.") from last


def cached(db: Session, project_id: str, signature: list, parts: list, produce) -> tuple[dict, bool]:
    """`parts` must be stable inputs; random markers in prompts are deliberately left out."""
    key = hashlib.sha256(json.dumps([project_id, signature, parts], sort_keys=True).encode()).hexdigest()
    entry = db.get(AICacheEntry, key)
    if entry:
        return entry.value, True
    value = produce()
    db.merge(AICacheEntry(key=key, project_id=project_id, value=value))
    db.commit()
    return value, False


# ------------------------------------------------------------------ project insights

def _review_context(analysis: dict, contents: dict[str, str], budget: int) -> tuple[ContextBuilder, list[str]]:
    builder = ContextBuilder(budget)
    order = [e["path"] for e in analysis["entry_points"]] + analysis["important_files"]
    order += sorted(contents, key=len, reverse=True)
    included = []
    for path in dict.fromkeys(order):
        if path not in contents or path.lower().endswith((".json", ".lock", ".md", ".css", ".yaml", ".yml", ".sum", ".txt")):
            continue
        if builder.add(path, numbered(contents[path]), {"path": path}):
            included.append(path)
        if len(included) >= 25 or builder.remaining < 500:
            break
    return builder, included


def _summary_task(analysis: dict, contents: dict[str, str]) -> Callable[[LLMProvider], tuple[dict, list[str]]]:
    def task(provider: LLMProvider):
        context = ContextBuilder(min(_budget(provider), SUMMARY_TOKENS))
        context.add("project facts from static analysis", project_profile(analysis, contents)[: int(context.budget * 1.8)], clip=True)
        for path in sorted(contents, key=len):
            if path.lower() in ("readme.md", "readme", "readme.rst"):
                context.add(path, redact(contents[path])[: int(context.budget)], {"path": path}, clip=True)
        for path in dict.fromkeys([e["path"] for e in analysis["entry_points"]] + analysis["important_files"]):
            if path in contents:
                if not context.add(path, numbered(contents[path], 1, 220), {"path": path}):
                    context.add(path, numbered(contents[path], 1, 60), {"path": path})
        included = list(dict.fromkeys(r["path"] for r in context.references))
        coverage = (f"{len(included)} of {len(contents)} files are shown (some only partly), plus an index of the project. "
                    "Excluded and unshown files were not read.")
        summary = structured(provider, project_summary.build(context.text(), coverage), ProjectSummary).model_dump()
        for component in summary["components"]:
            component["files"] = [f for f in component["files"] if f in contents]
        return summary, included

    return task


def _review_task(module, kind: str, analysis: dict, contents: dict[str, str]) -> Callable[[LLMProvider], tuple[Review, list[str]]]:
    def task(provider: LLMProvider):
        context, files = _review_context(analysis, contents, min(_budget(provider), REVIEW_TOKENS))
        if not files:
            return Review(), []
        known = "\n".join(f"- {f['path']}:{f['line']} {f['title']}" for f in analysis["findings"]
                          if f["kind"] == kind and f["path"] in files)[:3000]
        return structured(provider, module.build(context.text(), redact(known)), Review), files

    return task


def generate_insights(db: Session, project: Project, analysis: dict, contents: dict[str, str],
                      on_update: Callable[[dict], None] | None = None) -> dict:
    """Summary and both reviews run at the same time, spread over the configured providers.

    `on_update` receives the partial result after each part, on the calling thread.
    """
    router = get_router()
    tasks = {
        "summary": _summary_task(analysis, contents),
        "quality": _review_task(code_review, "quality", analysis, contents),
        "security": _review_task(security_review, "security", analysis, contents),
    }
    result = {
        "status": "running", "message": "", "model": "", "summary": None, "review": None,
        "coverage": {"summary_files": [], "total_files": len(contents), "review_files": []},
    }
    suggestions, improvements, reviewed, errors, models = [], [], set(), {}, []

    with ThreadPoolExecutor(max_workers=len(tasks), thread_name_prefix="insights") as pool:
        futures = {pool.submit(router.run, task): name for name, task in tasks.items()}
        for future in as_completed(futures):
            name = futures[future]
            try:
                (value, files), provider = future.result()
            except LLMError as exc:
                errors[name] = exc
                continue
            if files and provider.model not in models:
                models.append(provider.model)
            if name == "summary":
                result["summary"] = value
                result["coverage"]["summary_files"] = files
            else:
                reviewed.update(files)
                improvements += value.improvements
                for s in value.suggestions:
                    # Discard anything that does not point at a real line the model was shown.
                    if s.path not in files or not 1 <= s.line <= contents[s.path].count("\n") + 1:
                        continue
                    source = redact(contents[s.path]).split("\n")
                    suggestions.append(make_finding(
                        rule="ai-review", title=s.title, severity=s.severity, path=s.path, line=s.line,
                        description=s.description, why=s.why, fix=s.fix, category=s.category.lower()[:30], kind=name,
                        confidence="low", source="ai", engine=provider.model, snippet=source[s.line - 1].strip(),
                    ))
                result["review"] = {"suggestions": list(suggestions), "improvements": improvements[:10]}
                result["coverage"]["review_files"] = sorted(reviewed)
            result["model"] = ", ".join(models)
            if on_update:
                on_update(json.loads(json.dumps(result)))

    if errors and result["summary"] is None and result["review"] is None:
        raise errors.get("summary") or next(iter(errors.values()))
    result["status"] = "partial" if errors else "completed"
    if errors:
        failed = "summary" if "summary" in errors else "review"
        prefix = "The AI review finished, but the summary failed: " if failed == "summary" else "Part of the AI review failed: "
        result["message"] = prefix + (errors.get("summary") or next(iter(errors.values()))).message
    return result


# ------------------------------------------------------------------ explanations

def _find_symbols(analysis: dict, names: set[str], exclude_path: str, start: int, end: int) -> list[dict]:
    found = []
    for s in analysis.get("symbols", []):
        if s["name"] in names and not (s["path"] == exclude_path and s["start_line"] >= start and s["end_line"] <= end):
            found.append(s)
    return found


def code_context(analysis: dict, contents: dict[str, str], path: str, start: int, end: int, budget: int) -> ContextBuilder:
    """Target lines, surrounding code, called definitions, callers and file relationships."""
    content = contents[path]
    total = content.count("\n") + 1
    builder = ContextBuilder(budget)
    ref = {"path": path, "start_line": start, "end_line": end}
    if not builder.add(f"TARGET {path} lines {start}-{end}", numbered(content, start, end), ref):
        raise LLMError("too_large", "That selection is too large for one request. Select fewer lines.", 413)
    if start > 1 or end < total:
        builder.add(f"surrounding code before target in {path}", numbered(content, max(1, start - 40), start - 1) if start > 1 else "")
        if end < total:
            builder.add(f"surrounding code after target in {path}", numbered(content, end + 1, end + 40))
        if start > 41:
            builder.add(f"top of {path} (imports)", numbered(content, 1, min(25, start - 41)))
    edges = analysis.get("architecture", {}).get("edges", [])
    relations = [f"{e['source']} -> {e['target']} ({e['detail']})" for e in edges if path in (e["source"], e["target"])][:30]
    profile = (
        "Frameworks: " + ", ".join(f["name"] for f in analysis.get("frameworks", []))
        + "\nRelationships of this file:\n" + ("\n".join(relations) or "none found")
    )
    builder.add("project context", redact(profile), clip=True)

    own = [s for s in analysis.get("symbols", []) if s["path"] == path and s["end_line"] >= start and s["start_line"] <= end]
    target_text = "\n".join(content.split("\n")[start - 1 : end])
    called = set(re.findall(r"\b([A-Za-z_]\w{2,})\s*\(", target_text))
    related_paths = {e["target"] for e in edges if e["source"] == path}
    definitions = _find_symbols(analysis, called, path, start, end)
    definitions.sort(key=lambda s: (s["path"] != path, s["path"] not in related_paths))
    for s in definitions[:8]:
        if s["path"] in contents:
            builder.add(f"definition of {s['name']} in {s['path']}", numbered(contents[s["path"]], s["start_line"], min(s["end_line"], s["start_line"] + 60)),
                        {"path": s["path"], "start_line": s["start_line"], "end_line": s["end_line"]})
    names = {s["name"] for s in own}
    callers = [s for s in analysis.get("symbols", []) if s["path"] != path and any(c.split(".")[-1] in names for c in s["calls"])
               and (path in {e["target"] for e in edges if e["source"] == s["path"]} or s["path"] == path)]
    for s in callers[:3]:
        if s["path"] in contents:
            builder.add(f"caller {s['name']} in {s['path']}", numbered(contents[s["path"]], s["start_line"], min(s["end_line"], s["start_line"] + 40)),
                        {"path": s["path"], "start_line": s["start_line"], "end_line": s["end_line"]})
    return builder


def explain(db: Session, project: Project, contents: dict[str, str], *, kind: str, path: str,
            start: int, end: int, symbol: str, beginner: bool) -> dict:
    router = get_router()
    analysis = project.analysis or {}
    content = contents[path]
    total = content.count("\n") + (0 if content.endswith("\n") else 1)
    largest = max(_budget(p) for p in router.providers)
    target = f"{path} lines {start}-{end}" + (f" ({symbol})" if symbol else "")
    parts = ["explain-v2", kind, path, start, end, beginner, hashlib.sha256(content.encode()).hexdigest()]
    size = estimate_tokens(numbered(content, start, end))

    def produce() -> dict:
        whole = start <= 1 and end >= total
        if whole and size > largest * 0.7:
            value = _explain_chunked(router, analysis, path, content, kind, beginner, largest)
        else:
            def task(provider: LLMProvider):
                context = code_context(analysis, contents, path, start, end, _budget(provider))
                answer = structured(provider, code_explanation.build(kind, target, context.text(), beginner), Explanation)
                return answer.model_dump(), context.references

            (result, references), provider = router.run(task, need=size, hedge=True)
            value = {"explanation": result, "references": references, "coverage": "", "model": provider.model}
        explanation = value["explanation"]
        for item in explanation["related"]:
            if item["path"] not in contents:
                item["path"] = ""
        # Only keep problems that point inside the code that was asked about.
        explanation["problems"] = [p for p in explanation["problems"] if start <= p["line"] <= end]
        return value

    value, hit = cached(db, project.id, router.signature, parts, produce)
    return {**value, "cached": hit}


def _explain_chunked(router: AIRouter, analysis, path, content, kind, beginner, budget) -> dict:
    spans = chunk_file(path, content, analysis.get("symbols", []), 120)
    groups: list[list[int]] = []
    limit = int(budget * 0.5)
    for start, end, _ in spans:
        cost = estimate_tokens(numbered(content, start, end))
        if groups and estimate_tokens(numbered(content, groups[-1][0], end)) <= limit:
            groups[-1][1] = end
        elif cost <= limit:
            groups.append([start, end])
        else:
            groups.append([start, min(end, start + max(50, int((end - start) * limit / cost)))])
    selected = groups[:MAX_CHUNKS]

    def section(span: list[int]):
        start, end = span
        body = numbered(content, start, end)

        def task(provider: LLMProvider):
            if estimate_tokens(body) > _budget(provider) * 0.9:
                raise LLMError("too_large", f"This section is too large for {provider.label or provider.name}.", 413)
            context = ContextBuilder(_budget(provider))
            context.add(f"{path} lines {start}-{end}", body, clip=True)
            return structured(provider, code_explanation.build(kind, f"{path} lines {start}-{end}", context.text(), beginner), Explanation)

        return router.run(task, need=estimate_tokens(body))[0]

    with ThreadPoolExecutor(max_workers=min(len(selected), max(2, len(router.providers))), thread_name_prefix="chunk") as pool:
        sections = list(pool.map(section, selected))
    problems = [p.model_dump() for s in sections for p in s.problems]
    parts = [untrusted(f"explanation of lines {a}-{b}", s.model_dump_json(exclude={"problems"})) for (a, b), s in zip(selected, sections)]
    joined = "\n\n".join(parts)
    combined, provider = router.run(lambda p: structured(p, code_explanation.combine(path, joined), Explanation),
                                    need=estimate_tokens(joined))
    result = combined.model_dump()
    result["problems"] = problems
    total = content.count("\n") + (0 if content.endswith("\n") else 1)
    covered = min(total, sum(e - s + 1 for s, e in selected))
    coverage = f"Large file explained in {len(selected)} sections covering {covered} of {total} lines."
    if covered < total:
        coverage += " The remaining lines were not analysed."
        result["caveats"].append(coverage)
    return {"explanation": result, "references": [{"path": path, "start_line": s, "end_line": e} for s, e in selected],
            "coverage": coverage, "model": provider.model}


def improve(db: Session, project: Project, contents: dict[str, str], *, path: str, start: int, end: int, goal: str) -> dict:
    router = get_router()
    content = contents[path]
    analysis = project.analysis or {}
    parts = ["improve-v2", path, start, end, goal, hashlib.sha256(content.encode()).hexdigest()]

    def produce() -> dict:
        def task(provider: LLMProvider):
            context = code_context(analysis, contents, path, start, end, _budget(provider))
            prompt = code_explanation.improve(f"{path} lines {start}-{end}", redact(goal), context.text())
            return structured(provider, prompt, Improvement).model_dump(), context.references

        (result, references), provider = router.run(task, need=estimate_tokens(numbered(content, start, end)) * 2, hedge=True)
        return {"improvement": result, "references": references, "model": provider.model}

    value, hit = cached(db, project.id, router.signature, parts, produce)
    original = "\n".join(content.split("\n")[start - 1 : end])
    return {**value, "original_code": original, "cached": hit}


# ------------------------------------------------------------------ chat and docs

def prepare_chat(analysis: dict, contents: dict[str, str], history: list[dict], question: str, focus: str, budget: int):
    """Returns (messages, references, coverage note) sized for one provider."""
    builder = ContextBuilder(int(budget * 0.8))
    builder.add("project facts from static analysis", project_profile(analysis, contents, 200)[: min(14000, int(budget * 1.2))], clip=True)
    summary = (analysis.get("ai") or {}).get("summary")
    if summary:
        builder.add("earlier AI summary", summary["summary"] + "\n" + summary["how_it_works"])
    dsa_words = re.search(r"(?i)\b(dsa|data structure|algorithm)", question)
    if dsa_words and analysis.get("dsa"):
        listing = "\n".join(f"{d['label']}: " + "; ".join(f"{o['path']}:{o['line']} ({o['evidence']})" for o in d["occurrences"][:6]) for d in analysis["dsa"])
        builder.add("detected data structure and algorithm evidence", listing, clip=True)
    if re.search(r"(?i)\b(improve|bug|issue|security|vulnerab|quality)", question):
        listing = "\n".join(f"[{f['severity']}] {f['path']}:{f['line']} {f['title']}" for f in analysis.get("findings", [])[:40])
        if listing:
            builder.add("static analysis findings", redact(listing), clip=True)
    # Include the previous question so that follow-ups like "explain that in detail" still retrieve code.
    previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    query = f"{question} {previous}" if len(question.split()) < 6 else question
    hits = retrieve(query, contents, analysis, focus)
    if not hits:
        hits = [(0, p, 1, 80, "") for p in analysis.get("important_files", [])[:6] if p in contents]
    count = 0
    for _, path, start, end, _name in hits:
        if count >= 14:
            break
        if builder.add(f"{path} lines {start}-{end}", numbered(contents[path], start, end), {"path": path, "start_line": start, "end_line": end}):
            count += 1
    files = {r["path"] for r in builder.references}
    coverage = f"It covers excerpts from {len(files)} of {len(contents)} files."
    messages = []
    used = 0
    for m in reversed(history[-10:]):
        cost = estimate_tokens(m["content"])
        if used + cost > budget * 0.15:
            break
        used += cost
        messages.insert(0, {"role": m["role"], "content": redact(m["content"])})
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    messages.append({"role": "user", "content": chat_prompt.question(builder.text(), question, coverage)})
    return messages, builder.references, coverage


def stream_chat(router: AIRouter, analysis: dict, contents: dict[str, str], history: list[dict], question: str, focus: str):
    """Returns (provider, references, coverage, text chunks) from the first provider that answers."""
    prepared: dict[str, tuple] = {}

    def request(provider: LLMProvider) -> Iterator[str]:
        messages, references, coverage = prepare_chat(analysis, contents, history, question, focus, _budget(provider))
        prepared[provider.name] = (references, coverage)
        return provider.stream(SYSTEM, messages)

    provider, chunks = router.open_stream(request)
    return provider, *prepared[provider.name], chunks


def generate_readme(db: Session, project: Project, contents: dict[str, str]) -> str:
    router = get_router()
    analysis = project.analysis or {}

    def produce() -> dict:
        def task(provider: LLMProvider):
            context = ContextBuilder(_budget(provider))
            context.add("project facts", project_profile(analysis, contents)[: int(context.budget * 1.8)], clip=True)
            manifests = [p for p in contents if p.rsplit("/", 1)[-1] in ("package.json", "requirements.txt", "pyproject.toml", "go.mod", "Cargo.toml", "pom.xml", ".env.example", "Dockerfile")]
            for path in manifests[:8] + [e["path"] for e in analysis.get("entry_points", [])]:
                if path in contents:
                    context.add(path, redact(contents[path])[:8000])
            return structured(provider, chat_prompt.readme(context.text()), Readme).markdown

        return {"markdown": router.run(task, hedge=True)[0]}

    value, _ = cached(db, project.id, router.signature, ["readme-v1", analysis.get("generated_at")], produce)
    return value["markdown"]
