from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import text

from app.db import SessionDep
from app.routes import capture, cron, hooks, requests

WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'self' https://lovjyotsingh.github.io"
)
# Swagger UI loads its bundle from jsDelivr and boots with an inline script.
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; object-src 'none'; frame-ancestors 'none'"
)

app = FastAPI(
    title="Hooklens",
    summary="Catch, inspect, verify and replay webhooks.",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    docs = request.url.path == "/api/docs"
    response.headers["Content-Security-Policy"] = DOCS_CSP if docs else CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


app.include_router(hooks.router)
app.include_router(requests.router)
app.include_router(cron.router)
app.include_router(capture.router)


@app.get("/api/health", tags=["meta"])
async def health(session: SessionDep) -> dict[str, bool]:
    try:
        await session.execute(text("SELECT 1"))
        database = True
    except Exception:  # noqa: BLE001 - health must answer even when the DB is down
        database = False
    return {"ok": True, "database": database}


if WEB_DIST.is_dir():

    @app.get("/d/{hook_id}", include_in_schema=False)
    async def dashboard_page(hook_id: str) -> FileResponse:
        return FileResponse(WEB_DIST / "index.html")

    app.frontend("/", directory=WEB_DIST, fallback=None)
