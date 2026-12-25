"""
FastAPI app: a thin web layer over the existing agent.

Run from the project root:
    venv\\Scripts\\python -m uvicorn backend.api.main:app --reload --port 8000
"""

import logging
from contextlib import asynccontextmanager
from typing import Callable, Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.routes import chat, conversations
from backend.api.schemas.chat import HealthResponse
from backend.application.agent_manager import AgentManager
from config import settings

logger = logging.getLogger(__name__)


def create_app(manager_factory: Optional[Callable[[], AgentManager]] = None) -> FastAPI:
    factory = manager_factory or AgentManager.from_agent_stack

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.manager = None
        app.state.startup_error = None
        try:
            app.state.manager = factory()
        except Exception as error:
            # Keep serving so /api/health can explain what is wrong.
            logger.exception("Agent initialization failed")
            app.state.startup_error = f"Agent initialization failed: {type(error).__name__}: {error}"
        yield

    app = FastAPI(title="SQLite Agent API", version="1.0.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.FRONTEND_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, error: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})

    @app.get("/api/health", response_model=HealthResponse, tags=["health"])
    def health(request: Request):
        manager = request.app.state.manager
        if manager is None:
            return JSONResponse(
                status_code=503,
                content=HealthResponse(
                    status="unavailable", agent_ready=False, model=None,
                    detail=request.app.state.startup_error,
                ).model_dump(),
            )
        return HealthResponse(status="ok", agent_ready=True, model=manager.model_name)

    app.include_router(chat.router)
    app.include_router(conversations.router)
    return app


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
app = create_app()
