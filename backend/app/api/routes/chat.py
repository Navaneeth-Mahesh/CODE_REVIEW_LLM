import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai import analysis_engine
from app.ai.providers.base import LLMError
from app.api.deps import ai_limit, analysed_project, load_contents
from app.database.session import SessionLocal, get_db
from app.models.project import ChatMessage, Project
from app.schemas.api import ChatRequest

router = APIRouter(prefix="/projects/{project_id}/chat", tags=["chat"])
log = logging.getLogger("codeclarity.chat")


def _history(db: Session, project_id: str) -> list[ChatMessage]:
    return list(db.scalars(select(ChatMessage).where(ChatMessage.project_id == project_id).order_by(ChatMessage.id)))


@router.get("")
def history(project: Project = Depends(analysed_project), db: Session = Depends(get_db)):
    return [{"id": m.id, "role": m.role, "content": m.content, "references": m.references} for m in _history(db, project.id)]


@router.delete("", status_code=204)
def clear(project: Project = Depends(analysed_project), db: Session = Depends(get_db)):
    db.execute(delete(ChatMessage).where(ChatMessage.project_id == project.id))
    db.commit()


@router.post("", dependencies=[Depends(ai_limit)])
def ask(body: ChatRequest, project: Project = Depends(analysed_project), db: Session = Depends(get_db)):
    """Server-sent events: refs, delta*, then done or error. Only completed exchanges are saved."""
    question = body.message.strip()
    if not question:
        raise HTTPException(422, "Type a question first.")
    try:
        ai_router = analysis_engine.get_router()
    except LLMError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    contents = load_contents(db, project.id)
    previous = [{"role": m.role, "content": m.content} for m in _history(db, project.id)]
    analysis = project.analysis or {}
    project_id = project.id

    def event(name: str, data) -> str:
        return f"event: {name}\ndata: {json.dumps(data)}\n\n"

    def generate():
        answer: list[str] = []
        try:
            provider, references, coverage, chunks = analysis_engine.stream_chat(
                ai_router, analysis, contents, previous, question, body.focus_path)
            yield event("refs", {"references": references, "coverage": coverage, "model": provider.model})
            for chunk in chunks:
                answer.append(chunk)
                yield event("delta", {"text": chunk})
        except LLMError as exc:
            yield event("error", {"message": exc.message})
            return
        except Exception:
            log.exception("Chat stream failed")
            yield event("error", {"message": "The answer could not be completed."})
            return
        with SessionLocal() as session:
            if session.get(Project, project_id) is None:
                return
            session.add(ChatMessage(project_id=project_id, role="user", content=question))
            session.add(ChatMessage(project_id=project_id, role="assistant", content="".join(answer), references=references))
            session.commit()
        yield event("done", {})

    return StreamingResponse(generate(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
