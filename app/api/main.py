"""FastAPI app factory.

Run with:  uvicorn app.api.main:create_app --factory --port 8000   (or `make dev`)
Tests call create_app(...) with a fixture database, a temp store and a scripted LLM.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import AppState
from app.api.routes import router
from app.approvals import ApprovalStore
from app.catalogue import load_catalogue
from app.config import Settings
from app.llm import make_llm
from app.llm.client import LLM

DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]  # Vite dev server


def create_app(
    settings: Settings | None = None,
    llm_factory: Callable[[], LLM] | None = None,
    store: ApprovalStore | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="kpi-analyst-deployed", version="0.1.0")
    app.state.kpi = AppState(
        settings=settings,
        catalogue=load_catalogue(),
        store=store or ApprovalStore(settings.app_db_path),
        llm_factory=llm_factory or (lambda: make_llm(settings)),
    )
    app.add_middleware(CORSMiddleware, allow_origins=DEV_ORIGINS, allow_methods=["*"],
                       allow_headers=["*"])
    app.include_router(router)
    return app
