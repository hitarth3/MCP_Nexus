from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from app.core.config import get_settings

_configured = False


def configure_telemetry() -> None:
    global _configured
    if _configured:
        return
    settings = get_settings()
    resource = Resource.create({"service.name": settings.otel_service_name, "deployment.environment": settings.app_env})
    provider = TracerProvider(resource=resource)
    trace.set_tracer_provider(provider)
    _configured = True


def instrument_fastapi_app(app: FastAPI) -> None:
    configure_telemetry()
    if not getattr(app.state, "otel_instrumented", False):
        FastAPIInstrumentor.instrument_app(app, excluded_urls="/health,/ready,/metrics")
        app.state.otel_instrumented = True


tracer = trace.get_tracer("mcp_nexus")
