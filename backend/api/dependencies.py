from fastapi import HTTPException, Request, status

from backend.application.agent_manager import AgentManager


def get_manager(request: Request) -> AgentManager:
    manager = getattr(request.app.state, "manager", None)
    if manager is None:
        detail = getattr(request.app.state, "startup_error", None) or "Agent is not initialized."
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)
    return manager
