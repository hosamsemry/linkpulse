import hmac

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, Counter, generate_latest
from prometheus_fastapi_instrumentator import Instrumentator

from app.config import Settings

LINKS_CREATED_TOTAL = Counter(
    "linkpulse_links_created_total",
    "Total short links created",
    ["type"],
)
LINKS_DELETED_TOTAL = Counter(
    "linkpulse_links_deleted_total",
    "Total short links deleted",
)
REDIRECTS_TOTAL = Counter(
    "linkpulse_redirects_total",
    "Total redirect requests handled",
    ["outcome"],
)
CACHE_LOOKUPS_TOTAL = Counter(
    "linkpulse_cache_lookups_total",
    "Total redirect cache lookups",
    ["backend", "result"],
)
CLICKS_RECORDED_TOTAL = Counter(
    "linkpulse_clicks_recorded_total",
    "Total background click events persisted",
    ["status"],
)
RATE_LIMITED_TOTAL = Counter(
    "linkpulse_rate_limited_total",
    "Total requests rejected by rate limiting",
    ["action"],
)
AUTH_EVENTS_TOTAL = Counter(
    "linkpulse_auth_events_total",
    "Total authentication attempts",
    ["action", "outcome"],
)

metrics_router = APIRouter(include_in_schema=False)


@metrics_router.get("/metrics")
async def metrics_endpoint(request: Request) -> Response:
    settings: Settings = request.app.state.settings
    if settings.metrics_token:
        auth_header = request.headers.get("authorization", "")
        expected = f"Bearer {settings.metrics_token}"
        if not hmac.compare_digest(auth_header, expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing metrics bearer token.",
            )
    return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)


def setup_metrics(app: FastAPI) -> None:
    """Attach Prometheus HTTP instrumentation and expose /metrics."""
    Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=False,
        excluded_handlers=["/metrics", "/health"],
    ).instrument(app)
    app.include_router(metrics_router)
