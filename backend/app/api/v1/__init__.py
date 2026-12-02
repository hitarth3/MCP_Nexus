from fastapi import APIRouter

from app.api.v1 import (
    auth,
    catalog,
    events,
    executions,
    governance,
    health,
    orchestration,
    servers,
    users_workspaces,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users_workspaces.router)
api_router.include_router(servers.router)
api_router.include_router(catalog.router)
api_router.include_router(executions.router)
api_router.include_router(governance.router)
api_router.include_router(orchestration.router)
api_router.include_router(events.router)
