import sentry_sdk
from fastapi import APIRouter
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration

from app.config import Settings


def init_sentry(settings: Settings) -> bool:
    """Initialize Sentry error tracking and performance tracing when SENTRY_DSN is set."""
    if not settings.sentry_dsn:
        return False

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
        release=f"linkpulse@{settings.app_version}",
        traces_sample_rate=settings.sentry_traces_sample_rate,
        send_default_pii=False,
        integrations=[
            FastApiIntegration(),
            SqlalchemyIntegration(),
        ],
    )
    return True


debug_router = APIRouter(prefix="/api/debug", tags=["debug"], include_in_schema=False)


@debug_router.post("/error")
async def trigger_test_error() -> None:
    """Controlled 500 error endpoint (only mounted when ENABLE_DEBUG_ENDPOINTS=true)."""
    raise RuntimeError("Simulated LinkPulse incident error for observability testing")
