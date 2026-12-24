"""Ecosite API entry point: ``uvicorn app.main:app``."""
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from .config import settings
from .db import session_for
from .engine.ahp import AHPError
from .engine.grid import EngineError
from .routers import admin, ahp, analysis, auth, criteria, datasets, reports, workspaces
from .services.runner import work_forever

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop = threading.Event()
    if settings.embedded_worker and not settings.inline_jobs:
        threading.Thread(target=work_forever, args=(stop,), daemon=True, name="worker").start()
    yield
    stop.set()


app = FastAPI(title="Ecosite API", version="1.0.0", lifespan=lifespan, root_path=settings.root_path,
              description="GIS and AHP decision support for municipal solid-waste disposal site assessment. "
                          "Results are preliminary planning outputs, not regulatory approval.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type"], expose_headers=["Content-Disposition"])
for r in (auth, workspaces, datasets, criteria, ahp, analysis, reports, admin):
    app.include_router(r.router)


@app.exception_handler(AHPError)
@app.exception_handler(EngineError)
def engine_error(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(OperationalError)
def database_error(_: Request, exc: OperationalError):
    logging.getLogger("ecosite").error("Database error: %s", exc)
    return JSONResponse({"detail": "The database is unavailable. Try again shortly."}, 503)


@app.get("/health", tags=["System"])
def health():
    with session_for(None) as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok"}
