import hashlib
import logging
import secrets
import string
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import ClickEvent

logger = logging.getLogger(__name__)

BASE62_ALPHABET = string.ascii_letters + string.digits


def generate_short_code(length: int = 7) -> str:
    return "".join(secrets.choice(BASE62_ALPHABET) for _ in range(length))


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
    except Exception:
        logger.exception("Failed to record click event for link_id=%s", link_id)
