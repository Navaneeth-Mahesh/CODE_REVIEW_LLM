from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai import analysis_engine
from app.ai.providers.base import LLMError
from app.api.deps import ai_limit, analysed_project, load_contents
from app.database.session import get_db
from app.models.project import Project
from app.schemas.api import ExplainRequest, ImproveRequest

router = APIRouter(prefix="/projects/{project_id}", tags=["explanations"], dependencies=[Depends(ai_limit)])


def _range(contents: dict[str, str], path: str, start: int | None, end: int | None) -> tuple[int, int]:
    if path not in contents:
        raise HTTPException(404, "File not found in this project.")
    lines = contents[path].split("\n")
    total = len(lines) - 1 if len(lines) > 1 and lines[-1] == "" else len(lines)
    if not contents[path].strip():
        raise HTTPException(422, "This file is empty.")
    start, end = start or 1, end or total
    if start > end or start > total:
        raise HTTPException(422, "The selected line range is not valid for this file.")
    return start, min(end, total)


@router.post("/explain")
def explain(body: ExplainRequest, project: Project = Depends(analysed_project), db: Session = Depends(get_db)):
    contents = load_contents(db, project.id)
    start, end = _range(contents, body.path, body.start_line, body.end_line)
    if body.kind != "file" and body.kind in ("selection", "function", "class") and body.start_line is None:
        raise HTTPException(422, "A line range is required for this explanation.")
    # The server reads code from its own copy; selected_text is checked so stale selections are rejected.
    if body.selected_text:
        window = "\n".join(contents[body.path].split("\n")[start - 1 : end])
        if body.selected_text.replace("\r\n", "\n").strip() not in window:
            raise HTTPException(409, "The selection no longer matches the stored file. Reload the file and select again.")
    try:
        result = analysis_engine.explain(db, project, contents, kind=body.kind, path=body.path, start=start, end=end,
                                         symbol=body.symbol, beginner=body.beginner)
    except LLMError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    return {**result, "path": body.path, "start_line": start, "end_line": end, "kind": body.kind}


@router.post("/improve")
def improve(body: ImproveRequest, project: Project = Depends(analysed_project), db: Session = Depends(get_db)):
    contents = load_contents(db, project.id)
    start, end = _range(contents, body.path, body.start_line, body.end_line)
    try:
        result = analysis_engine.improve(db, project, contents, path=body.path, start=start, end=end, goal=body.goal)
    except LLMError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    return {**result, "path": body.path, "start_line": start, "end_line": end}
