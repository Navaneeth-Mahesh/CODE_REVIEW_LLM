import asyncio
import contextlib
import logging
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, update

from app.api.routes import analysis, chat, explanations, projects, reports, system
from app.core.config import BACKEND_DIR, get_settings
from app.database.session import SessionLocal, init_db
from app.models.project import Project, utcnow

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("codeclarity")
FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist"


def purge_expired() -> int:
    hours = get_settings().retention_hours
    if hours <= 0:
        return 0
    with SessionLocal() as db:
        ids = list(db.scalars(select(Project.id).where(Project.created_at < utcnow() - timedelta(hours=hours), Project.status != "running")))
        for project_id in ids:
            projects.delete_project_data(db, project_id)
        db.commit()
    return len(ids)


def recover_interrupted() -> None:
    """Runs left 'running' by a restart can never finish, so mark them for retry."""
    with SessionLocal() as db:
        for project in db.scalars(select(Project).where(Project.status == "running")):
            progress = dict(project.progress)
            if progress.get("results_ready") and project.analysis:
                # Only the AI step was interrupted; the static results are complete.
                message = "The server restarted before AI insights finished. Generate them from the overview."
                analysis = dict(project.analysis)
                analysis["ai"] = {**analysis.get("ai", {}), "status": "failed", "message": message}
                analysis["warnings"] = [*analysis.get("warnings", []), message]
                progress["warnings"] = analysis["warnings"]
                for stage in progress.get("stages", []):
                    if stage["status"] == "running":
                        stage.update(status="failed", detail=message)
                        progress["completed"] = progress.get("completed", 0) + 1
                values = {"status": "completed_with_warnings", "progress": progress, "analysis": analysis}
            else:
                progress["error"] = "The server restarted during this analysis. Start it again."
                values = {"status": "failed", "progress": progress}
            db.execute(update(Project).where(Project.id == project.id).values(**values))
        db.commit()


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    recover_interrupted()
    purge_expired()

    async def cleaner():
        while True:
            await asyncio.sleep(1800)
            try:
                await asyncio.to_thread(purge_expired)
            except Exception:
                log.exception("Retention cleanup failed")

    task = asyncio.create_task(cleaner())
    yield
    task.cancel()


class BodyLimit:
    """Stops oversized requests while they are still arriving, with or without Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        upload = scope["path"].rstrip("/") == "/api/projects"
        limit = get_settings().max_upload_mb * 1024 * 1024 + 2 * 1024 * 1024 if upload else 1024 * 1024
        message = f"Upload is too large. The limit is {get_settings().max_upload_mb} MB." if upload else "Request is too large."
        too_large = JSONResponse({"detail": message}, status_code=413)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await too_large(scope, receive, send)
        seen = 0
        started = False
        rejected = False

        async def limited_receive():
            nonlocal seen, rejected
            event = await receive()
            if event["type"] == "http.request":
                seen += len(event.get("body", b""))
                if seen > limit:
                    rejected = True
                    return {"type": "http.disconnect"}
            return event

        async def tracked_send(event):
            nonlocal started
            if rejected:
                return
            started = True
            await send(event)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except Exception:
            if not rejected:
                raise
        if rejected and not started:
            await too_large(scope, receive, send)


def create_app() -> FastAPI:
    app = FastAPI(title="CodeClarity API", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")

    @app.middleware("http")
    async def security(request: Request, call_next):
        # Cross-site request protection: browsers always send Origin on cross-origin writes.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            same = origin and origin.split("://", 1)[-1] == request.headers.get("host")
            if origin and not same and origin.rstrip("/") not in get_settings().origins:
                return JSONResponse({"detail": "Request origin is not allowed."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.add_middleware(BodyLimit)

    @app.exception_handler(Exception)
    async def unexpected(_request: Request, exc: Exception):
        log.error("Unhandled error", exc_info=exc)
        return JSONResponse({"detail": "Something went wrong on the server."}, status_code=500)

    for module in (system, projects, analysis, explanations, chat, reports):
        app.include_router(module.router, prefix="/api")

    if FRONTEND_DIST.is_dir():
        root = FRONTEND_DIST.resolve()

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found."}, status_code=404)
            candidate = (root / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(root):
                return FileResponse(candidate)
            return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
