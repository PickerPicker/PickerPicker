"""src.schemas.admin_player
관리자용 플레이어 요청/응답 스키마.
"""
from datetime import datetime

from pydantic import BaseModel, Field

from src.apis.player_router import MAX_COMBO, MAX_SCORE, MAX_STAGE
from src.models.player import Player

INT32_MAX = 2_147_483_647


class AdminPlayerResponse(BaseModel):
    """pin_hash는 노출하지 않고 설정 여부(has_pin)만 알려준다."""
    id: int
    nickname: str
    best_score: int
    best_stage: int
    best_combo: int
    play_count: int
    has_pin: bool
    is_active: bool
    deactivated_at: datetime | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def of(cls, player: Player) -> "AdminPlayerResponse":
        return cls(
            id=player.id,
            nickname=player.nickname,
            best_score=player.best_score,
            best_stage=player.best_stage,
            best_combo=player.best_combo,
            play_count=player.play_count,
            has_pin=player.pin_hash is not None,
            is_active=player.is_active,
            deactivated_at=player.deactivated_at,
            created_at=player.created_at,
            updated_at=player.updated_at,
        )


class AdminPlayerPage(BaseModel):
    total: int
    page: int
    size: int
    items: list[AdminPlayerResponse]


class PlayerRecordUpdateRequest(BaseModel):
    best_score: int = Field(ge=0, le=MAX_SCORE)
    best_stage: int = Field(ge=0, le=MAX_STAGE)
    best_combo: int = Field(ge=0, le=MAX_COMBO)
    play_count: int = Field(ge=0, le=INT32_MAX)


class ResetPinResponse(BaseModel):
    temporary_pin: str
