from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import BaseRoute, Match
from starlette.types import Receive, Scope, Send

from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.exceptions import (
    AppError,
    app_error_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.logging import configure_logging, get_logger
from app.core.middleware import SecurityAndCorrelationMiddleware
from app.db.indexes import ensure_indexes
from app.db.session import close_mongo_clients, get_database
from app.mcp.downstream_gateway import create_gateway_asgi
from app.observability.metrics import render_prometheus_metrics
from app.observability.realtime import realtime_bus
from app.observability.telemetry import instrument_fastapi_app

logger = get_logger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    gateway_manager, gateway_asgi = create_gateway_asgi()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        try:
            await ensure_indexes(get_database())
        except Exception as exc:
            logger.warning("mongodb_index_init_deferred", reason=str(exc))
        await realtime_bus.start()
        async with gateway_manager.run():
            try:
                yield
            finally:
                await realtime_bus.stop()
                await close_mongo_clients()

    app = FastAPI(
        title=settings.app_name,
        version="0.3.0",
        description="MCP Nexus — Enterprise MCP Host, Gateway, Governance, and Orchestration API",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url=f"{settings.api_v1_prefix}/docs",
        lifespan=lifespan,
    )

    app.add_middleware(SecurityAndCorrelationMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Correlation-ID",
            "X-Workspace-ID",
            "X-Client-ID",
            "X-Client-Secret",
            "Mcp-Session-Id",
            "MCP-Protocol-Version",
        ],
    )

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    instrument_fastapi_app(app)

    if settings.enable_prometheus_metrics:

        @app.get("/metrics", include_in_schema=False)
        async def prometheus_metrics() -> object:
            return render_prometheus_metrics()

    # Serve downstream /mcp directly without Starlette Mount's 307 trailing-slash redirect
    class _ExactMCPGatewayRoute(BaseRoute):
        def matches(self, scope: Scope) -> tuple[Match, Scope]:
            if scope["type"] == "http" and scope.get("path") in {"/mcp", "/mcp/"}:
                return Match.FULL, scope
            return Match.NONE, {}

        async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
            await gateway_asgi(scope, receive, send)

    app.router.routes.append(_ExactMCPGatewayRoute())
    return app


app = create_app()
