"""src.core.rate_limit
로그인 시도 제한.

시도를 확인 전에 먼저 DB에 센다. 세는 일과 읽는 일이 한 문장이라
요청이 동시에 와도 제한이 그대로 지켜진다. 잠금은 창(window)이 지나면 풀린다.
"""
import hashlib
import ipaddress
from dataclasses import dataclass
from datetime import timedelta

from fastapi import HTTPException, Request
from sqlalchemy import case, delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.timeutil import utcnow
from src.models.auth_attempt import AuthAttempt


@dataclass(frozen=True)
class Limit:
    name: str
    max_attempts: int
    window_seconds: int = 300


PIN_BY_IP = Limit("pin-ip", 30)
PIN_BY_NICKNAME = Limit("pin-nickname", 10)
ADMIN_BY_IP = Limit("admin-ip", 30)
ADMIN_BY_IP_AND_NAME = Limit("admin-ip-name", 10)
# 이름만으로 세는 제한은 느슨하게: 다른 주소의 시도가 관리자를 바로 막지 않는다
ADMIN_BY_NAME = Limit("admin-name", 100)


def _trusted_networks(configured: str) -> list:
    return [ipaddress.ip_network(item.strip()) for item in configured.split(",") if item.strip()]


TRUSTED_NETWORKS = _trusted_networks(settings.TRUSTED_PROXIES)


def _address(text: str):
    try:
        address = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def _is_trusted(address) -> bool:
    return any(address in network for network in TRUSTED_NETWORKS)


def client_ip(request: Request) -> str:
    """접속한 주소. 신뢰하는 프록시를 거친 연결만 X-Forwarded-For를 읽는다.

    헤더는 오른쪽(프록시가 붙인 값)부터 읽어 신뢰 목록에 없는 첫 주소를 쓴다.
    """
    peer = request.client.host if request.client else "unknown"
    address = _address(peer)
    if address is None or not _is_trusted(address):
        return peer
    for item in reversed(request.headers.get("x-forwarded-for", "").split(",")):
        forwarded = _address(item)
        if forwarded is None:
            break
        if not _is_trusted(forwarded):
            return str(forwarded)
    return peer


def _key(limit: Limit, value: str) -> str:
    return f"{limit.name}:{hashlib.sha256(value.encode()).hexdigest()}"


async def take_attempt(db: AsyncSession, limit: Limit, value: str) -> int:
    """시도 1회를 센다. 허용이면 0, 넘었으면 다시 시도할 수 있을 때까지의 초."""
    now = utcnow()
    window = timedelta(seconds=limit.window_seconds)
    is_expired = AuthAttempt.window_start <= now - window
    statement = (
        insert(AuthAttempt)
        .values(key=_key(limit, value), attempts=1, window_start=now)
        .on_conflict_do_update(
            index_elements=[AuthAttempt.key],
            set_={
                "attempts": case((is_expired, 1), else_=AuthAttempt.attempts + 1),
                "window_start": case((is_expired, now), else_=AuthAttempt.window_start),
            },
        )
        .returning(AuthAttempt.attempts, AuthAttempt.window_start)
    )
    attempts, window_start = (await db.execute(statement)).one()
    await db.commit()
    if attempts <= limit.max_attempts:
        return 0
    return max(1, int((window_start + window - now).total_seconds()) + 1)


async def refund_attempt(db: AsyncSession, limit: Limit, value: str) -> None:
    """성공한 시도는 세지 않는다."""
    await db.execute(
        update(AuthAttempt)
        .where(AuthAttempt.key == _key(limit, value), AuthAttempt.attempts > 0)
        .values(attempts=AuthAttempt.attempts - 1)
    )
    await db.commit()


async def clear_attempts(db: AsyncSession, limit: Limit, value: str) -> None:
    await db.execute(delete(AuthAttempt).where(AuthAttempt.key == _key(limit, value)))
    await db.commit()


async def take_attempts(db: AsyncSession, attempts: list[tuple[Limit, str]], detail: str) -> None:
    """순서대로 세고, 하나라도 넘으면 429. 넘은 뒤의 항목은 세지 않는다."""
    for limit, value in attempts:
        wait = await take_attempt(db, limit, value)
        if wait:
            raise HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(wait)})


async def reserve_pin_attempt(db: AsyncSession, request: Request, nickname: str) -> None:
    """PIN 확인 전에 호출."""
    await take_attempts(
        db,
        [(PIN_BY_IP, client_ip(request)), (PIN_BY_NICKNAME, nickname)],
        "PIN 입력 시도가 너무 많습니다. 잠시 후 다시 시도해주세요",
    )


async def accept_pin_attempt(db: AsyncSession, request: Request, nickname: str) -> None:
    """PIN이 맞았을 때 호출."""
    await clear_attempts(db, PIN_BY_NICKNAME, nickname)
    await refund_attempt(db, PIN_BY_IP, client_ip(request))


def _admin_limits(request: Request, username: str) -> list[tuple[Limit, str]]:
    address = client_ip(request)
    return [(ADMIN_BY_IP, address), (ADMIN_BY_IP_AND_NAME, f"{address} {username}"), (ADMIN_BY_NAME, username)]


async def reserve_admin_attempt(db: AsyncSession, request: Request, username: str) -> None:
    """관리자 비밀번호 확인 전에 호출."""
    await take_attempts(db, _admin_limits(request, username), "too_many_attempts")


async def accept_admin_attempt(db: AsyncSession, request: Request, username: str) -> None:
    """관리자 로그인에 성공했을 때 호출."""
    by_address, by_address_and_name, by_name = _admin_limits(request, username)
    await clear_attempts(db, *by_address_and_name)
    await clear_attempts(db, *by_name)
    await refund_attempt(db, *by_address)
