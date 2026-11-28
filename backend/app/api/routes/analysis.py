from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.ai import analysis_engine
from app.ai.providers.base import LLMError
from app.api.deps import ai_limit, analysed_project, load_contents, owned_project
from app.database.session import get_db
from app.models.project import Project
from app.services.analysis_pipeline import initial_progress, start_analysis

router = APIRouter(prefix="/projects/{project_id}/analysis", tags=["analysis"])


@router.post("", status_code=202)
def start(project: Project = Depends(owned_project), db: Session = Depends(get_db)):
    # Atomic claim so that two clicks cannot start two runs.
    claimed = db.execute(update(Project).where(Project.id == project.id, Project.status != "running")
                         .values(status="running", progress=initial_progress())).rowcount
    db.commit()
    if not claimed:
        raise HTTPException(409, "Analysis is already running.")
    start_analysis(project.id)
    return {"status": "running"}


@router.get("/status")
def status(project: Project = Depends(owned_project)):
    return {"status": project.status, "progress": project.progress, "has_analysis": project.analysis is not None}


@router.get("")
def results(project: Project = Depends(analysed_project)):
    return project.analysis


@router.post("/ai", dependencies=[Depends(ai_limit)])
def regenerate_ai(project: Project = Depends(analysed_project), db: Session = Depends(get_db)):
    """Retry only the AI stage, keeping the static results."""
    if project.status == "running":
        raise HTTPException(409, "Analysis is already running.")
    analysis = dict(project.analysis)
    contents = load_contents(db, project.id)
    try:
        ai = analysis_engine.generate_insights(db, project, analysis, contents)
    except LLMError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    previous = (analysis.get("ai") or {}).get("message")
    analysis["ai"] = ai
    analysis["warnings"] = [w for w in analysis["warnings"] if w != previous]
    if ai["message"]:
        analysis["warnings"].append(ai["message"])
    new_status = "completed_with_warnings" if analysis["warnings"] else "completed"
    db.execute(update(Project).where(Project.id == project.id).values(analysis=analysis, status=new_status))
    db.commit()
    return ai
