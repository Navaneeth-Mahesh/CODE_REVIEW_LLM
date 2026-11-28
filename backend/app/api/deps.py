from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import owner_id, rate_limiter
from app.database.session import get_db
from app.models.project import Project, ProjectFile


def owned_project(project_id: str, owner: str = Depends(owner_id), db: Session = Depends(get_db)) -> Project:
    project = db.get(Project, project_id)
    # The same answer for "missing" and "not yours" so ids cannot be probed.
    if project is None or project.owner_id != owner:
        raise HTTPException(404, "Project not found.")
    return project


def analysed_project(project: Project = Depends(owned_project)) -> Project:
    if project.analysis is None:
        raise HTTPException(409, "Run the analysis for this project first.")
    return project


def ai_limit(owner: str = Depends(owner_id)) -> None:
    rate_limiter.check(f"ai:{owner}", get_settings().ai_requests_per_minute)


def load_contents(db: Session, project_id: str) -> dict[str, str]:
    rows = db.execute(select(ProjectFile.path, ProjectFile.content).where(ProjectFile.project_id == project_id).order_by(ProjectFile.path))
    return {path: content for path, content in rows}
