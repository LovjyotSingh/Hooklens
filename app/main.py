from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.routes import capture, hooks, requests

WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"

app = FastAPI(
    title="Hooklens",
    summary="Catch, inspect, verify and replay webhooks.",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
app.include_router(hooks.router)
app.include_router(requests.router)
app.include_router(capture.router)


@app.get("/api/health", tags=["meta"])
async def health() -> dict[str, bool]:
    return {"ok": True}


if WEB_DIST.is_dir():

    @app.get("/d/{hook_id}", include_in_schema=False)
    async def dashboard_page(hook_id: str) -> FileResponse:
        return FileResponse(WEB_DIST / "index.html")

    app.frontend("/", directory=WEB_DIST, fallback=None)
