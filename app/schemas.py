from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator

RESERVED_CODES = frozenset(
    {
        "api",
        "docs",
        "favicon.ico",
        "favicon.svg",
        "health",
        "logo.svg",
        "metrics",
        "openapi.json",
        "ready",
        "redoc",
        "static",
    }
)


class AuthCredentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: int
    email: str
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserResponse
    access_token: str
    token_type: str = "bearer"


class LinkCreate(BaseModel):
    url: HttpUrl
    custom_code: str | None = Field(
        default=None,
        min_length=3,
        max_length=32,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )
    expires_in_hours: int | None = Field(default=None, ge=1, le=24 * 365)

    @field_validator("custom_code")
    @classmethod
    def reject_reserved_code(cls, value: str | None) -> str | None:
        if value is not None and value.lower() in RESERVED_CODES:
            raise ValueError(f"'{value}' is a reserved path and cannot be used as a short code.")
        return value


class LinkResponse(BaseModel):
    code: str
    short_url: str
    target_url: str
    created_at: datetime
    expires_at: datetime | None
    is_active: bool
    is_personal: bool = False
    total_clicks: int = 0


class ReferrerStat(BaseModel):
    referrer: str
    count: int


class ClickEventResponse(BaseModel):
    clicked_at: datetime
    referrer: str | None
    user_agent: str | None


class LinkStatsResponse(BaseModel):
    link: LinkResponse
    total_clicks: int
    clicks_last_24h: int
    top_referrers: list[ReferrerStat]
    recent_clicks: list[ClickEventResponse]
