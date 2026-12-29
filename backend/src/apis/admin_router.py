"""src.apis.admin_router — admin 전용 API."""
import logging
from datetime import datetime
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Header, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.admin_password import admin_password_problem
from src.core.database import get_db
from src.core.rate_limit import accept_admin_attempt, reserve_admin_attempt
from src.dependencies.admin_auth import get_current_admin
from src.models.admin import Admin
from src.models.player import Player
from src.models.game_session import GameSession
from src.models.word import Word
from src.models.word_stats import WordStats
from src.schemas.admin_player import (
    AdminPlayerPage,
    AdminPlayerResponse,
    PlayerRecordUpdateRequest,
    ResetPinResponse,
)
from src.services import admin_auth_service, admin_player_service, word_service
from src.services.word_service import WordAlreadyExists, FixedStageTaken
from src.schemas.word import WordCreateRequest, WordUpdateRequest, WordResponse

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)


# ===== auth =====
class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class AdminLoginResponse(BaseModel):
    token: str
    expires_at: datetime


@router.post("/auth/login", response_model=AdminLoginResponse)
async def admin_login(body: AdminLoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    await reserve_admin_attempt(db, request, body.username)
    result = await admin_auth_service.login(db, body.username, body.password)
    if result is None:
        raise HTTPException(401, "invalid_credentials")
    await accept_admin_attempt(db, request, body.username)
    token, exp = result
    return AdminLoginResponse(token=token, expires_at=exp)


@router.post("/auth/logout", status_code=204)
async def admin_logout(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    if authorization and authorization.lower().startswith("bearer "):
        await admin_auth_service.logout(db, authorization[7:].strip())


# ===== admin user mgmt =====
class AdminCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str  # 규칙은 admin_password_problem이 정한다


class AdminResponse(BaseModel):
    id: int
    username: str
    created_at: datetime
    created_by: int | None
    model_config = {"from_attributes": True}


@router.post("/admins", response_model=AdminResponse, status_code=201)
async def create_admin_endpoint(
    body: AdminCreateRequest,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    problem = admin_password_problem(body.password)
    if problem:
        raise HTTPException(422, f"비밀번호는 {problem}")
    try:
        admin = await admin_auth_service.create_admin(db, body.username, body.password, current.id)
    except IntegrityError:
        raise HTTPException(409, "admin_username_exists")
    return admin


@router.get("/admins", response_model=list[AdminResponse])
async def list_admins(
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Admin).order_by(Admin.id))
    return list(result.scalars().all())


# ===== words =====
@router.get("/words", response_model=list[WordResponse])
async def list_words_endpoint(
    difficulty: int | None = None,
    is_active: bool | None = None,
    limit: int = 100,
    offset: int = 0,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    return await word_service.list_words(db, difficulty, is_active, limit, offset)


@router.get("/words/{word_id}", response_model=WordResponse)
async def get_word_endpoint(
    word_id: int,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    word = await word_service.get_word(db, word_id)
    if word is None:
        raise HTTPException(404, "word_not_found")
    return word


@router.post("/words", response_model=WordResponse, status_code=201)
async def create_word_endpoint(
    body: WordCreateRequest,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await word_service.create_word(db, body)
    except WordAlreadyExists as e:
        raise HTTPException(409, f"word_exists:{e.word}")
    except FixedStageTaken as e:
        raise HTTPException(409, f"fixed_stage_taken:{e.stage}")


@router.put("/words/{word_id}", response_model=WordResponse)
async def update_word_endpoint(
    word_id: int,
    body: WordUpdateRequest,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        word = await word_service.update_word(db, word_id, body)
    except WordAlreadyExists as e:
        raise HTTPException(409, f"word_exists:{e.word}")
    except FixedStageTaken as e:
        raise HTTPException(409, f"fixed_stage_taken:{e.stage}")
    if word is None:
        raise HTTPException(404, "word_not_found")
    return word


@router.delete("/words/{word_id}", status_code=204)
async def delete_word_endpoint(
    word_id: int,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    ok = await word_service.soft_delete_word(db, word_id)
    if not ok:
        raise HTTPException(404, "word_not_found")


# ===== players =====
PlayerSort = Literal[
    "nickname", "-nickname",
    "best_score", "-best_score",
    "best_stage", "-best_stage",
    "best_combo", "-best_combo",
    "play_count", "-play_count",
    "created_at", "-created_at",
]


@router.get("/players", response_model=AdminPlayerPage)
async def list_players_endpoint(
    search: str | None = Query(default=None, max_length=50),
    active: bool | None = None,
    sort: PlayerSort = "-best_score",
    page: int = Query(default=1, ge=1, le=1_000_000),
    size: int = Query(default=50, ge=1, le=200),
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """플레이어 목록. active를 빼면 비활성까지 모두 나온다."""
    players, total = await admin_player_service.list_players(db, search, active, sort, page, size)
    return AdminPlayerPage(
        total=total, page=page, size=size, items=[AdminPlayerResponse.of(p) for p in players]
    )


@router.get("/players/{player_id}", response_model=AdminPlayerResponse)
async def get_player_endpoint(
    player_id: int,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    return AdminPlayerResponse.of(await admin_player_service.get_player(db, player_id))


@router.put("/players/{player_id}", response_model=AdminPlayerResponse)
async def update_player_endpoint(
    player_id: int,
    body: PlayerRecordUpdateRequest,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """기록 수정 (score / stage / combo / play_count)"""
    player = await admin_player_service.update_record(db, player_id, **body.model_dump())
    logger.info(f"[admin:{current.username}] 플레이어 기록 수정: id={player_id} {body.model_dump()}")
    return AdminPlayerResponse.of(player)


@router.post("/players/{player_id}/deactivate", response_model=AdminPlayerResponse)
async def deactivate_player_endpoint(
    player_id: int,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    player = await admin_player_service.deactivate(db, player_id)
    logger.info(f"[admin:{current.username}] 플레이어 비활성화: id={player_id}")
    return AdminPlayerResponse.of(player)


@router.post("/players/{player_id}/reactivate", response_model=AdminPlayerResponse)
async def reactivate_player_endpoint(
    player_id: int,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    player = await admin_player_service.reactivate(db, player_id)
    logger.info(f"[admin:{current.username}] 플레이어 활성화: id={player_id}")
    return AdminPlayerResponse.of(player)


@router.post("/players/{player_id}/reset-pin", response_model=ResetPinResponse)
async def reset_player_pin_endpoint(
    player_id: int,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """임시 PIN 발급. 원문은 이 응답에서만 볼 수 있다."""
    pin = await admin_player_service.reset_pin(db, player_id)
    logger.info(f"[admin:{current.username}] 플레이어 PIN 초기화: id={player_id}")
    return ResetPinResponse(temporary_pin=pin)


@router.delete("/players/{player_id}", status_code=204)
async def delete_player_endpoint(
    player_id: int,
    x_confirm_nickname: str = Header(default=""),
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """영구 삭제. X-Confirm-Nickname 헤더에 닉네임(URL 인코딩)을 그대로 보내야 한다."""
    player = await admin_player_service.get_player(db, player_id)
    if unquote(x_confirm_nickname) != player.nickname:
        raise HTTPException(400, "confirm_nickname_mismatch")
    await admin_player_service.hard_delete(db, player)
    logger.warning(f"[admin:{current.username}] 플레이어 영구 삭제: id={player_id}")


# ===== stats =====
class WordGlobalStat(BaseModel):
    word_id: int
    word: str
    difficulty_level: int
    total_exposure: int
    accuracy: float
    is_active: bool


@router.get("/stats/words", response_model=list[WordGlobalStat])
async def admin_stats_words(
    sort: str = "exposure_desc",
    limit: int = 50,
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    perfect_sum = func.coalesce(func.sum(WordStats.perfect_count), 0)
    good_sum = func.coalesce(func.sum(WordStats.good_count), 0)
    miss_sum = func.coalesce(func.sum(WordStats.miss_count), 0)
    total_judgments = perfect_sum + good_sum + miss_sum
    accuracy_expr = func.coalesce(
        (perfect_sum + good_sum * 0.5) / func.nullif(total_judgments, 0), 0.0
    )
    exposure_sum_expr = func.coalesce(func.sum(WordStats.exposure_count), 0)

    stmt = (
        select(
            Word.id.label("word_id"),
            Word.word.label("word"),
            Word.difficulty_level,
            exposure_sum_expr.label("total_exposure"),
            accuracy_expr.label("accuracy"),
            Word.is_active,
        )
        .outerjoin(WordStats, WordStats.word_id == Word.id)
        .group_by(Word.id)
    )
    if sort == "exposure_desc":
        stmt = stmt.order_by(exposure_sum_expr.desc())
    elif sort == "accuracy_asc":
        stmt = stmt.order_by(accuracy_expr.asc())
    elif sort == "accuracy_desc":
        stmt = stmt.order_by(accuracy_expr.desc())
    stmt = stmt.limit(limit)

    result = await db.execute(stmt)
    return [
        WordGlobalStat(
            word_id=r.word_id,
            word=r.word,
            difficulty_level=r.difficulty_level,
            total_exposure=int(r.total_exposure or 0),
            accuracy=float(r.accuracy or 0),
            is_active=r.is_active,
        )
        for r in result.all()
    ]


class AdminOverview(BaseModel):
    total_players: int
    total_sessions: int
    active_word_count: int
    avg_score: float


@router.get("/stats/overview", response_model=AdminOverview)
async def admin_stats_overview(
    current: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    total_players = await db.scalar(select(func.count()).select_from(Player)) or 0
    total_sessions = await db.scalar(select(func.count()).select_from(GameSession)) or 0
    active_word_count = await db.scalar(
        select(func.count()).select_from(Word).where(Word.is_active == True)
    ) or 0
    avg_score = await db.scalar(select(func.avg(GameSession.score))) or 0

    return AdminOverview(
        total_players=total_players,
        total_sessions=total_sessions,
        active_word_count=active_word_count,
        avg_score=float(avg_score),
    )
