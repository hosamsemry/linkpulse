from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "LinkPulse"
    app_env: str = "development"
    app_version: str = "dev"
    base_url: str = "http://localhost:8000"
    database_url: str = "postgresql+asyncpg://linkpulse:linkpulse@localhost:5432/linkpulse"
    redis_url: str | None = None
    cache_ttl_seconds: int = 300
    cache_max_size: int = 2048
    ip_hash_salt: str = "linkpulse-dev-salt"
    log_level: str = "INFO"
    log_format: str = "json"
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.2
    metrics_token: str | None = None
    enable_debug_endpoints: bool = False
    rate_limit_enabled: bool = True
    rate_limit_write_max: int = 30
    rate_limit_auth_max: int = 10
    rate_limit_window_seconds: int = 60
    allow_private_urls: bool = False
    jwt_secret_key: str = "linkpulse-dev-jwt-secret-change-in-production"
    jwt_expire_minutes: int = 60 * 24 * 7
    auth_cookie_name: str = "linkpulse_session"

    @property
    def async_database_url(self) -> str:
        """Normalize postgres:// or postgresql:// URLs (e.g., from Neon/Render) for asyncpg."""
        url = self.database_url
        if url.startswith("postgres://"):
            url = "postgresql+asyncpg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]

        if url.startswith("postgresql+asyncpg://"):
            parts = urlsplit(url)
            query_items = []
            for key, value in parse_qsl(parts.query, keep_blank_values=True):
                if key == "sslmode":
                    query_items.append(("ssl", value))
                elif key == "channel_binding":
                    # asyncpg does not accept libpq's channel_binding query parameter
                    continue
                else:
                    query_items.append((key, value))
            url = urlunsplit(parts._replace(query=urlencode(query_items)))

        return url
