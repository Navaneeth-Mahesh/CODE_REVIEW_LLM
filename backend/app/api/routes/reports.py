import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.ai import analysis_engine
from app.ai.providers.base import LLMError
from app.api.deps import ai_limit, analysed_project, load_contents
from app.core.security import owner_id
from app.database.session import get_db
from app.models.project import Project
from app.services import doc_generator

log = logging.getLogger("codeclarity.reports")
router = APIRouter(prefix="/projects/{project_id}", tags=["reports"])


def _filename(name: str, suffix: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")[:60] or "project"
    return f"{slug}-{suffix}"


@router.get("/docs/{kind}")
def documentation(kind: Literal["readme", "functions", "classes", "api"], ai: bool = False,
                  project: Project = Depends(analysed_project), owner: str = Depends(owner_id), db: Session = Depends(get_db)):
    analysis = project.analysis
    if ai:
        if kind != "readme":
            raise HTTPException(422, "AI generation is available for the README only.")
        ai_limit(owner)
        try:
            markdown = analysis_engine.generate_readme(db, project, load_contents(db, project.id))
        except LLMError as exc:
            raise HTTPException(exc.status, exc.message) from exc
    elif kind == "readme":
        markdown = doc_generator.readme(project.name, analysis, list(load_contents(db, project.id)))
    else:
        markdown = getattr(doc_generator, kind)(project.name, analysis)
    filename = "README.md" if kind == "readme" else _filename(project.name, f"{kind}.md")
    return {"kind": kind, "filename": filename, "markdown": markdown, "ai": ai}


@router.get("/report.pdf")
def report(project: Project = Depends(analysed_project)):
    try:
        # Imported on demand: ReportLab loads native modules (Pillow) that a system policy may block.
        from app.services.report_pdf import build_pdf
    except (ImportError, OSError) as exc:
        log.warning("PDF export is unavailable: %s", exc)
        raise HTTPException(503, "PDF export is unavailable because a required library could not be loaded on this computer. "
                                 "The server log shows which one. Documentation can still be downloaded as Markdown.") from exc
    data = build_pdf(project.name, project.analysis)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{_filename(project.name, "report.pdf")}"'})
