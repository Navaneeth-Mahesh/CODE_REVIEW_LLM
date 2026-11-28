from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends

from app.ai import analysis_engine
from app.ai.providers.base import LLMError
from app.api.deps import ai_limit
from app.core.config import get_settings
from app.core.security import owner_id
from app.database.session import engine
from app.services.code_parser import parser_status
from app.services.semgrep_runner import semgrep_binary

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/config")
def config(_owner: str = Depends(owner_id)):
    """Non-secret settings the interface needs. Issues the session cookie on first visit."""
    s = get_settings()
    providers = []
    if s.ai_configured:
        try:
            providers = analysis_engine.get_router().status()
        except LLMError:
            providers = []
    return {
        "ai": {
            "configured": s.ai_configured,
            "provider": ", ".join(p["label"] for p in providers) or "Google Gemini",
            "model": (providers[0]["model"] if len(providers) == 1 else f"{len(providers)} AI providers") if providers else s.gemini_model,
            "providers": providers,
        },
        "fallback_parsers": sorted(parser_status()),
        "limits": {"max_upload_mb": s.max_upload_mb, "max_files": s.max_files, "max_file_kb": s.max_file_kb},
        "retention_hours": s.retention_hours,
        "database": engine.dialect.name,
        "semgrep_available": semgrep_binary(s) is not None,
        "osv_enabled": s.enable_osv,
    }


@router.post("/config/test-ai", dependencies=[Depends(ai_limit)])
def test_ai():
    """Check every configured provider at once."""
    try:
        providers = analysis_engine.get_router().providers
    except LLMError as exc:
        return {"ok": False, "message": exc.message, "results": []}

    def check(provider):
        try:
            provider.ping()
        except LLMError as exc:
            ok, message = False, exc.message
        else:
            ok, message = True, f"Connected. Model {provider.model} is available."
        return {"id": provider.name, "label": provider.label or provider.name, "model": provider.model, "ok": ok, "message": message}

    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        results = list(pool.map(check, providers))
    working = sum(r["ok"] for r in results)
    message = results[0]["message"] if len(results) == 1 else f"{working} of {len(results)} providers are working."
    return {"ok": working > 0, "message": message, "results": results}
