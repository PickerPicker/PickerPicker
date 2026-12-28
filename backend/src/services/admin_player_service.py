"""src.services.admin_player_service
관리자용 플레이어 관리 — 조회·기록 수정·비활성화·PIN 초기화·영구 삭제.
"""
import logging
import secrets
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import NotFoundError
from src.core.pin import hash_pin
from src.models.game_session import GameSession
from src.models.hall_of_fame import HallOfFame
from src.models.player import Player
from src.models.player_session import PlayerSession
from src.models.player_stats_daily import PlayerStatsDaily

logger = logging.getLogger(__name__)

SORT_COLUMNS = {
    "nickname": Player.nickname,
    "best_score": Player.best_score,
    "best_stage": Player.best_stage,
    "best_combo": Player.best_combo,
    "play_count": Player.play_count,
    "created_at": Player.created_at,
}


async def list_players(
    db: AsyncSession,
    search: str | None = None,
    active: bool | None = None,
    sort: str = "-best_score",
    page: int = 1,
    size: int = 50,
) -> tuple[list[Player], int]:
    """(플레이어 목록, 조건에 맞는 전체 수). sort 앞에 '-'가 붙으면 내림차순."""
    conditions = []
    if search:
        # autoescape — 닉네임에 든 %, _ 를 와일드카드가 아닌 글자로 찾는다
        conditions.append(Player.nickname.icontains(search, autoescape=True))
    if active is not None:
        conditions.append(Player.is_active.is_(active))

    column = SORT_COLUMNS[sort.removeprefix("-")]
    order = column.desc() if sort.startswith("-") else column.asc()

    total = await db.scalar(select(func.count()).select_from(Player).where(*conditions)) or 0
    result = await db.execute(
        select(Player)
        .where(*conditions)
        .order_by(order, Player.id)
        .limit(size)
        .offset((page - 1) * size)
    )
    return list(result.scalars().all()), total


async def get_player(db: AsyncSession, player_id: int) -> Player:
    """id로 조회. 비활성 플레이어도 나온다. 없으면 NotFoundError."""
    player = await db.get(Player, player_id)
    if player is None:
        raise NotFoundError("player_not_found")
    return player


async def update_record(
    db: AsyncSession,
    player_id: int,
    best_score: int,
    best_stage: int,
    best_combo: int,
    play_count: int,
) -> Player:
    player = await get_player(db, player_id)
    player.best_score = best_score
    player.best_stage = best_stage
    player.best_combo = best_combo
    player.play_count = play_count
    return await _save(db, player)


async def deactivate(db: AsyncSession, player_id: int) -> Player:
    """소프트 삭제. 이미 로그인된 기기도 바로 막히도록 세션을 함께 지운다."""
    player = await get_player(db, player_id)
    if player.is_active:
        player.is_active = False
        player.deactivated_at = datetime.now(UTC)
    await _revoke_sessions(db, player.nickname)
    return await _save(db, player)


async def reactivate(db: AsyncSession, player_id: int) -> Player:
    player = await get_player(db, player_id)
    player.is_active = True
    player.deactivated_at = None
    return await _save(db, player)


async def reset_pin(db: AsyncSession, player_id: int) -> str:
    """임시 PIN으로 바꾸고 원문을 한 번만 돌려준다.

    pin_hash를 NULL로 비우기만 하면 로그인이 영구히 막힌다. PIN 없는 계정을 아무나
    선점하지 못하도록 player_service.verify_pin이 NULL을 인증 실패로 처리하기 때문이다.
    """
    player = await get_player(db, player_id)
    pin = f"{secrets.randbelow(10_000):04d}"
    player.pin_hash = hash_pin(pin)
    await _revoke_sessions(db, player.nickname)
    await _save(db, player)
    return pin


async def hard_delete(db: AsyncSession, player: Player) -> None:
    """영구 삭제. 닉네임으로 연결된 기록도 지운다.

    남겨두면 같은 닉네임으로 새로 가입한 사람이 이전 기록과 로그인 토큰을 물려받는다.
    session_word_results와 word_stats는 외래키 CASCADE로 함께 지워진다.
    """
    nickname = player.nickname
    for model in (PlayerSession, GameSession, PlayerStatsDaily, HallOfFame):
        await db.execute(delete(model).where(model.nickname == nickname))
    await db.execute(delete(Player).where(Player.id == player.id))
    await db.commit()


async def _revoke_sessions(db: AsyncSession, nickname: str) -> None:
    await db.execute(delete(PlayerSession).where(PlayerSession.nickname == nickname))


async def _save(db: AsyncSession, player: Player) -> Player:
    await db.commit()
    await db.refresh(player)
    return player
