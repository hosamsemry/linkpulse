import hashlib
import ipaddress
import logging
import secrets
import string
from datetime import UTC, datetime
from urllib.parse import urlsplit

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.metrics import CLICKS_RECORDED_TOTAL
from app.models import ClickEvent

logger = logging.getLogger(__name__)

BASE62_ALPHABET = string.ascii_letters + string.digits
BLOCKED_HOSTNAMES = frozenset({"localhost", "localhost.localdomain"})


def generate_short_code(length: int = 7) -> str:
    return "".join(secrets.choice(BASE62_ALPHABET) for _ in range(length))


def extract_client_ip(request: Request) -> str | None:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client:
        return request.client.host
    return None


def hash_ip(ip: str | None, salt: str) -> str | None:
    if not ip:
        return None
    return hashlib.sha256(f"{salt}:{ip}".encode()).hexdigest()


def is_expired(expires_at: datetime | None) -> bool:
    if expires_at is None:
        return False
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= datetime.now(UTC)


def validate_target_url(target_url: str, base_url: str, *, allow_private_urls: bool) -> None:
    """Prevent self-redirect loops and private/loopback target URLs."""
    target_host = (urlsplit(target_url).hostname or "").lower()
    base_host = (urlsplit(base_url).hostname or "").lower()

    if not target_host:
        raise ValueError("Target URL must include a valid hostname.")

    if base_host and target_host == base_host:
        raise ValueError("Target URL cannot point to this LinkPulse host (redirect loop).")

    if allow_private_urls:
        return

    if target_host in BLOCKED_HOSTNAMES or target_host.endswith(".local"):
        raise ValueError("Private or localhost target URLs are not allowed.")

    try:
        ip = ipaddress.ip_address(target_host)
    except ValueError:
        return

    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
        raise ValueError("Private or non-public IP target URLs are not allowed.")


async def record_click(
    session_factory: async_sessionmaker[AsyncSession],
    link_id: int,
    referrer: str | None,
    user_agent: str | None,
    ip_hash: str | None,
) -> None:
    try:
        async with session_factory() as session:
            session.add(
                ClickEvent(
                    link_id=link_id,
                    referrer=referrer[:512] if referrer else None,
                    user_agent=user_agent[:512] if user_agent else None,
                    ip_hash=ip_hash,
                )
            )
            await session.commit()
            CLICKS_RECORDED_TOTAL.labels(status="ok").inc()
    except Exception:
        CLICKS_RECORDED_TOTAL.labels(status="error").inc()
        logger.exception("Failed to record click event for link_id=%s", link_id)
