"""src.apis.player_router
플레이어 REST API
"""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.rate_limit import (
    enforce_pin_rate_limit,
    record_pin_failure,
    reset_pin_attempts,
)
from src.core.security import require_player, assert_self
from src.services import player_service
from src.services.word_pick_service import TOTAL_STAGES

router = APIRouter(prefix="/players", tags=["players"])


# ── 스키마 ────────────────────────────────────────────────────────

class NicknameCheckResponse(BaseModel):
    exists: bool
    nickname: str


class PlayerResponse(BaseModel):
    nickname: str
    best_score: int
    best_stage: int
    best_combo: int
    play_count: int
    tutorial_seen: bool
    is_stats_public: bool

    class Config:
        from_attributes = True


class SaveResultResponse(BaseModel):
    nickname: str
    best_score: int
    best_stage: int
    best_combo: int
    play_count: int
    tutorial_seen: bool
    is_new_champion: bool

    class Config:
        from_attributes = True


class CreatePlayerRequest(BaseModel):
    nickname: str = Field(..., min_length=1, max_length=50)
    pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$")


class VerifyPinRequest(BaseModel):
    nickname: str
    pin: str = Field(..., min_length=4, max_length=4, pattern=r"^\d{4}$")


class VerifyPinResponse(BaseModel):
    success: bool


class StatsVisibilityRequest(BaseModel):
    is_public: bool


# 게임 규칙에서 나오는 상한. 정상 플레이로는 넘을 수 없는 값만 거절한다.
MAX_NOTES_PER_STAGE = 200  # WordCreateRequest.input_length 상한
NOTE_SCORE = 100  # PERFECT
COMBO_NOTE_SCORE = 200  # PERFECT 5콤보부터
COMBO_BONUS_FROM = 5
SCORE_UNIT = 50  # GOOD 점수. 모든 점수는 이 값의 배수
MAX_STAGE = TOTAL_STAGES
MAX_COMBO = MAX_STAGE * MAX_NOTES_PER_STAGE
MAX_SCORE = MAX_COMBO * COMBO_NOTE_SCORE


def min_score_for_combo(combo: int) -> int:
    """연속 PERFECT combo번으로 이미 얻은 점수"""
    plain = min(combo, COMBO_BONUS_FROM - 1)
    return plain * NOTE_SCORE + (combo - plain) * COMBO_NOTE_SCORE


class StageResultItem(BaseModel):
    """단어 단위 stage raw 결과 (word_stats 집계 + session_word_results raw INSERT용)"""
    word_id: int = Field(..., ge=1)
    stage_index: int = Field(..., ge=1, le=MAX_STAGE)
    perfect_count: int = Field(..., ge=0)
    good_count: int = Field(..., ge=0)
    miss_count: int = Field(..., ge=0)
    stage_score: int = Field(..., ge=0, le=MAX_SCORE)


class SaveResultRequest(BaseModel):
    nickname: str
    score: int = Field(..., ge=0, le=MAX_SCORE)
    stage: int = Field(..., ge=1, le=MAX_STAGE)
    combo: int = Field(..., ge=0, le=MAX_COMBO)
    # 스테이지별 점수: {"1": 1200, "2": 950, ...}. 누락 시 빈 dict.
    stage_scores: dict[str, int] | None = None
    # 단어/stage별 raw 결과. 누락 시 빈 리스트 (기존 호출 호환).
    stage_results: list[StageResultItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_game_rules(self):
        notes = self.stage * MAX_NOTES_PER_STAGE
        if self.score % SCORE_UNIT:
            raise ValueError(f"score must be a multiple of {SCORE_UNIT}")
        if self.combo > notes:
            raise ValueError("combo is more than the notes up to this stage")
        if self.score > notes * COMBO_NOTE_SCORE:
            raise ValueError("score is more than the notes up to this stage can give")
        if self.score < min_score_for_combo(self.combo):
            raise ValueError("score is less than this combo alone gives")
        return self


# ── 엔드포인트 ───────────────────────────────────────────────────

@router.get("/check/{nickname}", response_model=NicknameCheckResponse)
async def check_nickname(nickname: str, db: AsyncSession = Depends(get_db)):
    """닉네임 존재 여부 확인 (기존/신규 플레이어 구분)"""
    exists = await player_service.check_nickname(db, nickname)
    return NicknameCheckResponse(exists=exists, nickname=nickname)


@router.post("", response_model=PlayerResponse, status_code=201)
async def create_player(body: CreatePlayerRequest, db: AsyncSession = Depends(get_db)):
    """신규 플레이어 등록 (PIN 포함)"""
    player = await player_service.create_player(db, body.nickname, body.pin)
    return PlayerResponse.model_validate(player)


@router.post("/verify-pin", response_model=VerifyPinResponse)
async def verify_pin(
    body: VerifyPinRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """PIN 검증만 수행 (토큰 미발급). 시도 과다 시 429.

    로그인은 토큰까지 발급하는 `/auth/login`을 쓴다. 이 엔드포인트는 하위호환용이다.
    """
    enforce_pin_rate_limit(request, body.nickname)
    success = await player_service.verify_pin(db, body.nickname, body.pin)
    if success:
        reset_pin_attempts(request, body.nickname)
    else:
        record_pin_failure(request, body.nickname)
    return VerifyPinResponse(success=success)


@router.get("/{nickname}", response_model=PlayerResponse)
async def get_player(nickname: str, db: AsyncSession = Depends(get_db)):
    """닉네임으로 플레이어 조회 (역대 최고 기록 포함)"""
    player = await player_service.get_player(db, nickname)
    return PlayerResponse.model_validate(player)


@router.patch("/{nickname}/stats-visibility", response_model=PlayerResponse)
async def set_stats_visibility(
    nickname: str,
    body: StatsVisibilityRequest,
    me: str = Depends(require_player),
    db: AsyncSession = Depends(get_db),
):
    """통계 공개/비공개 전환 — 본인만 가능.

    프라이버시 설정이므로 제3자가 남의 통계를 공개로 되돌릴 수 없어야 한다.
    """
    assert_self(nickname, me)
    player = await player_service.set_stats_visibility(db, nickname, body.is_public)
    return PlayerResponse.model_validate(player)


@router.patch("/{nickname}/tutorial-seen", response_model=PlayerResponse)
async def mark_tutorial_seen(
    nickname: str,
    me: str = Depends(require_player),
    db: AsyncSession = Depends(get_db),
):
    """튜토리얼 시청 완료 표시 — 본인만 가능"""
    assert_self(nickname, me)
    player = await player_service.mark_tutorial_seen(db, nickname)
    return PlayerResponse.model_validate(player)


@router.post("/result", response_model=SaveResultResponse)
async def save_result(
    body: SaveResultRequest,
    me: str = Depends(require_player),
    db: AsyncSession = Depends(get_db),
):
    """게임 결과 저장 — 최고 기록 갱신 + 세션 스냅샷 + 일별 집계 UPSERT + 챔피언 교체.

    인증 필수 — 남의 명의로 점수를 저장해 랭킹을 조작할 수 없어야 한다.
    """
    assert_self(body.nickname, me)

    # stage_scores 검증: 키는 "1"~str(MAX_STAGE), 값은 0~MAX_SCORE
    validated_stage_scores: dict[str, int] = {}
    if body.stage_scores:
        for k, v in body.stage_scores.items():
            try:
                stage_num = int(k)
            except (TypeError, ValueError):
                continue
            if not (1 <= stage_num <= MAX_STAGE):
                continue
            if not isinstance(v, int) or not (0 <= v <= MAX_SCORE):
                continue
            validated_stage_scores[str(stage_num)] = v

    outcome = await player_service.save_game_result(
        db, body.nickname, body.score, body.stage, body.combo, validated_stage_scores,
        stage_results=body.stage_results,
    )
    player = outcome.player
    return SaveResultResponse(
        nickname=player.nickname,
        best_score=player.best_score,
        best_stage=player.best_stage,
        best_combo=player.best_combo,
        play_count=player.play_count,
        tutorial_seen=player.tutorial_seen,
        is_new_champion=outcome.is_new_champion,
    )
