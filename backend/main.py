"""FastAPI application composition; run with uvicorn backend.main:app."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .core.lifespan import lifespan
from .evidence.routes import router as diagnostic_router
from .auth.routes import router as auth_router
from .core.errors import register_exception_handlers
from .investigations.routes import router as investigation_router

app = FastAPI(title="AiOps Backend", version="0.1.0", lifespan=lifespan)
register_exception_handlers(app)
app.include_router(diagnostic_router)
app.include_router(auth_router)
app.include_router(investigation_router)

frontend = Path(__file__).parent / "frontend"
app.mount("/ui", StaticFiles(directory=frontend), name="ui")


@app.get("/", include_in_schema=False)
def workspace():
    return FileResponse(frontend / "index.html", headers={
        "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
    })
