import json
from collections import Counter
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.api.deps import owned_project
from app.core.config import get_settings
from app.core.security import owner_id, rate_limiter
from app.database.session import get_db
from app.models.project import AICacheEntry, ChatMessage, Project, ProjectFile
from app.services import dependency_analyzer, project_scanner
from app.services.analysis_pipeline import initial_progress
from app.services.file_filter import UnsafePathError, normalize_path
from app.services.project_ingestion import IngestionError, IngestionResult, Ingestor

router = APIRouter(prefix="/projects", tags=["projects"])
MAX_PROJECTS_PER_OWNER = 25


def _aware(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def summary(project: Project) -> dict:
    hours = get_settings().retention_hours
    return {
        "id": project.id, "name": project.name, "created_at": _aware(project.created_at).isoformat(),
        "expires_at": (_aware(project.created_at) + timedelta(hours=hours)).isoformat() if hours > 0 else None,
        "status": project.status, "has_analysis": project.analysis is not None, "meta": project.meta,
    }


def _ingest(parts: list[tuple[str, UploadFile]], archive: UploadFile | None) -> IngestionResult:
    ingestor = Ingestor(get_settings())
    if archive is not None:
        ingestor.add_zip(archive.file)
    else:
        for path, upload in parts:
            upload.file.seek(0)
            ingestor.add(path, upload.size or 0, upload.file.read)
    return ingestor.finish()


def _store(db: Session, owner: str, name: str, result: IngestionResult, client_excluded: dict, source: str) -> Project:
    files = list(result.files.values())
    contents = {f.path: f.content for f in files}
    deps, _ = dependency_analyzer.parse_manifests(contents)
    counts = Counter(result.excluded_counts)
    counts.update(client_excluded)
    meta = {
        "source": source, "files": len(files), "folders": project_scanner.folder_count(list(contents)),
        "size": result.total_bytes, "lines": sum(f.lines for f in files if f.language),
        "languages": project_scanner.language_breakdown(files),
        "frameworks": dependency_analyzer.detect_frameworks(deps, contents),
        "excluded": result.excluded, "excluded_counts": dict(counts),
    }
    project = Project(owner_id=owner, name=name, meta=meta, progress=initial_progress())
    db.add(project)
    db.flush()
    db.add_all(ProjectFile(project_id=project.id, path=f.path, language=f.language, category=f.category,
                           size=f.size, lines=f.lines, content=f.content) for f in files)
    db.commit()
    return project


@router.post("", status_code=201)
async def create_project(request: Request, owner: str = Depends(owner_id), db: Session = Depends(get_db)):
    """multipart/form-data with either `archive` (a ZIP) or repeated `files` plus a JSON `paths` list."""
    settings = get_settings()
    rate_limiter.check(f"upload:{owner}", 12)
    if db.scalar(select(func.count()).select_from(Project).where(Project.owner_id == owner)) >= MAX_PROJECTS_PER_OWNER:
        raise HTTPException(409, f"You have {MAX_PROJECTS_PER_OWNER} projects. Delete one before uploading another.")
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(415, "Upload must be multipart/form-data.")
    form = await request.form(max_files=settings.max_files + 5, max_fields=20, max_part_size=4 * 1024 * 1024)
    try:
        archive = form.get("archive")
        uploads = [f for f in form.getlist("files") if isinstance(f, UploadFile)]
        parts: list[tuple[str, UploadFile]] = []
        if isinstance(archive, UploadFile):
            if uploads:
                raise HTTPException(400, "Send either a ZIP archive or files, not both.")
            if not (archive.filename or "").lower().endswith(".zip"):
                raise HTTPException(415, "The archive must be a .zip file.")
            if (archive.content_type or "") not in ("application/zip", "application/x-zip-compressed", "application/octet-stream", "multipart/x-zip", ""):
                raise HTTPException(415, "The archive has an unexpected content type.")
            source = "zip"
        else:
            archive = None
            if not uploads:
                raise HTTPException(400, "No files were uploaded.")
            try:
                paths = json.loads(str(form.get("paths") or "[]"))
            except ValueError as exc:
                raise HTTPException(400, "The paths field is not valid JSON.") from exc
            if not isinstance(paths, list) or len(paths) != len(uploads) or not all(isinstance(p, str) for p in paths):
                raise HTTPException(400, "The paths field must list one path per file.")
            parts = list(zip(paths, uploads))
            source = "files"
        try:
            raw = json.loads(str(form.get("client_excluded") or "{}"))
            client_excluded = {str(k)[:80]: min(int(v), 10**7) for k, v in list(raw.items())[:20] if int(v) > 0}
        except (ValueError, TypeError, AttributeError):
            client_excluded = {}
        name = " ".join(str(form.get("name") or "").split())[:120]
        if not name:
            first = archive.filename if archive else (parts[0][0].split("/")[0] if "/" in parts[0][0] else "Untitled project")
            name = (first or "Untitled project").removesuffix(".zip")[:120]
        try:
            result = await run_in_threadpool(_ingest, parts, archive)
        except (IngestionError, UnsafePathError) as exc:
            raise HTTPException(422, str(exc)) from exc
        project = await run_in_threadpool(_store, db, owner, name, result, client_excluded, source)
    finally:
        await form.close()
    return summary(project)


@router.get("")
def list_projects(owner: str = Depends(owner_id), db: Session = Depends(get_db)):
    rows = db.scalars(select(Project).where(Project.owner_id == owner).order_by(Project.created_at.desc()))
    return [{k: v for k, v in summary(p).items() if k != "meta"} | {"files": p.meta.get("files", 0)} for p in rows]


@router.get("/{project_id}")
def get_project(project: Project = Depends(owned_project)):
    return summary(project)


def delete_project_data(db: Session, project_id: str) -> None:
    for model in (ProjectFile, ChatMessage, AICacheEntry):
        db.execute(delete(model).where(model.project_id == project_id))
    db.execute(delete(Project).where(Project.id == project_id))


@router.delete("/{project_id}", status_code=204)
def delete_project(project: Project = Depends(owned_project), db: Session = Depends(get_db)):
    delete_project_data(db, project.id)
    db.commit()


@router.get("/{project_id}/tree")
def tree(project: Project = Depends(owned_project), db: Session = Depends(get_db)):
    rows = db.execute(select(ProjectFile.path, ProjectFile.language, ProjectFile.category, ProjectFile.size, ProjectFile.lines)
                      .where(ProjectFile.project_id == project.id).order_by(ProjectFile.path))
    return {"files": [dict(r._mapping) for r in rows], "excluded": project.meta.get("excluded", []),
            "excluded_counts": project.meta.get("excluded_counts", {})}


@router.get("/{project_id}/file")
def file_content(path: str, project: Project = Depends(owned_project), db: Session = Depends(get_db)):
    try:
        clean = normalize_path(path)
    except UnsafePathError as exc:
        raise HTTPException(400, "Invalid path.") from exc
    row = db.scalar(select(ProjectFile).where(ProjectFile.project_id == project.id, ProjectFile.path == clean))
    if row is None:
        raise HTTPException(404, "File not found in this project.")
    return {"path": row.path, "language": row.language, "category": row.category, "size": row.size,
            "lines": row.lines, "content": row.content}
