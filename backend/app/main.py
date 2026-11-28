"""OMNIS X application entry point.

Run:  uvicorn app.main:app --port 8000   (from backend/)
Docs: http://localhost:8000/api/docs
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api.admin_routes import router as admin_router
from .api.auth_routes import router as auth_router
from .api.citizen_routes import router as citizen_router
from .api.ops_routes import router as ops_router
from .api.routes import router
from .api.security import SecurityMiddleware
from .db import ensure_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_db()
    yield


app = FastAPI(title="OMNIS X API", version=config.APP_VERSION, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None, lifespan=lifespan,
              description="Omnis Intelligence & Investigation System — evidence-first intelligence that challenges its own conclusions.")
app.add_middleware(SecurityMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Content-Type", "Authorization", "X-OMNIS-Client"])
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(citizen_router)
app.include_router(ops_router)
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    msgs = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
    return JSONResponse({"detail": "; ".join(msgs) or "Invalid request"}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception) -> JSONResponse:  # never leak stack traces to clients
    import logging
    logging.getLogger("omnis").exception("Unhandled error")
    return JSONResponse({"detail": f"Internal error ({type(exc).__name__}). The action was not completed."}, status_code=500)


if config.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (config.FRONTEND_DIST / full_path).resolve()
        if full_path and config.FRONTEND_DIST.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(config.FRONTEND_DIST / "index.html")
