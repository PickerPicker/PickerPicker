"""관리자 플레이어 관리 테스트."""
from datetime import timedelta
from urllib.parse import quote

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select

from src.apis.admin_router import delete_player_endpoint
from src.core.exceptions import ConflictError, NotFoundError
from src.core.pin import hash_pin
from src.core.security import resolve_token
from src.core.timeutil import utcnow
from src.models.admin import Admin
from src.models.game_session import GameSession
from src.models.hall_of_fame import HallOfFame
from src.models.player import Player
from src.models.player_session import PlayerSession
from src.models.player_stats_daily import PlayerStatsDaily
from src.schemas.admin_player import AdminPlayerResponse, PlayerRecordUpdateRequest
from src.services import admin_player_service, auth_service, player_service, stats_service

ADMIN = Admin(id=1, username="root", password_hash="x")


async def _player(db, nickname: str, score: int = 0, **kwargs) -> Player:
    player = Player(nickname=nickname, best_score=score, pin_hash=hash_pin("1234"), **kwargs)
    db.add(player)
    await db.commit()
    await db.refresh(player)
    return player


async def _token(db, nickname: str) -> str:
    token = f"token-{nickname}"
    db.add(PlayerSession(token=token, nickname=nickname, expires_at=utcnow() + timedelta(days=1)))
    await db.commit()
    return token


# ── 목록 ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_search_filter_sort_and_page(db_session):
    await _player(db_session, "Alpha", 300)
    await _player(db_session, "alphabet", 100)
    await _player(db_session, "beta", 200, is_active=False)

    players, total = await admin_player_service.list_players(db_session)
    assert [p.nickname for p in players] == ["Alpha", "beta", "alphabet"]
    assert total == 3

    players, total = await admin_player_service.list_players(db_session, search="ALPHA", sort="best_score")
    assert [p.nickname for p in players] == ["alphabet", "Alpha"]
    assert total == 2

    players, _ = await admin_player_service.list_players(db_session, active=False)
    assert [p.nickname for p in players] == ["beta"]

    players, total = await admin_player_service.list_players(db_session, page=2, size=2)
    assert [p.nickname for p in players] == ["alphabet"]
    assert total == 3, "전체 수는 페이지 크기와 무관하다"


@pytest.mark.asyncio
async def test_search_treats_wildcards_as_text(db_session):
    await _player(db_session, "a_b")
    await _player(db_session, "axb")
    players, _ = await admin_player_service.list_players(db_session, search="a_b")
    assert [p.nickname for p in players] == ["a_b"]


@pytest.mark.asyncio
async def test_response_hides_pin_hash(db_session):
    data = AdminPlayerResponse.of(await _player(db_session, "p")).model_dump()
    assert data["has_pin"] is True
    assert "pin_hash" not in data


# ── 기록 수정 ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_update_record_fixes_cheated_score(db_session):
    player = await _player(db_session, "cheater", 2_147_483_647, best_combo=2_147_483_647)
    updated = await admin_player_service.update_record(db_session, player.id, 0, 1, 0, 2)
    assert (updated.best_score, updated.best_stage, updated.best_combo, updated.play_count) == (0, 1, 0, 2)


def test_update_rejects_values_beyond_game_rules():
    ok = {"best_score": 0, "best_stage": 0, "best_combo": 0, "play_count": 0}
    PlayerRecordUpdateRequest(**ok)
    for field in ("best_score", "best_stage", "best_combo"):
        with pytest.raises(ValidationError):
            PlayerRecordUpdateRequest(**{**ok, field: 2_147_483_647})
    for field in ok:
        with pytest.raises(ValidationError):
            PlayerRecordUpdateRequest(**{**ok, field: -1})


@pytest.mark.asyncio
async def test_missing_player_is_404(db_session):
    with pytest.raises(NotFoundError):
        await admin_player_service.get_player(db_session, 999)


# ── 비활성화 ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_deactivated_player_disappears_from_public_api(db_session):
    top = await _player(db_session, "top", 900)
    await _player(db_session, "second", 500)
    db_session.add(HallOfFame(nickname="top", score=900, started_at=utcnow()))
    token = await _token(db_session, "top")

    player = await admin_player_service.deactivate(db_session, top.id)
    assert player.is_active is False
    assert player.deactivated_at is not None

    assert [p.nickname for p in await player_service.get_ranking(db_session)] == ["second"]
    with pytest.raises(NotFoundError):
        await player_service.get_player(db_session, "top")
    assert await player_service.is_stats_public(db_session, "top") is None
    assert await stats_service.get_public_stats(db_session, "top") is None
    assert await player_service.get_hall_of_fame(db_session) == []
    assert await resolve_token(db_session, token) is None, "이미 로그인된 기기도 막힌다"
    assert await auth_service.login(db_session, "top", "1234") is None
    with pytest.raises(NotFoundError):
        await player_service.save_game_result(db_session, "top", 1000, 1, 1)
    with pytest.raises(ConflictError):
        await player_service.create_player(db_session, "top", "1234")


@pytest.mark.asyncio
async def test_reactivate_restores_player(db_session):
    top = await _player(db_session, "top", 900)
    db_session.add(HallOfFame(nickname="top", score=900, started_at=utcnow()))
    await db_session.commit()
    await admin_player_service.deactivate(db_session, top.id)

    player = await admin_player_service.reactivate(db_session, top.id)
    assert player.is_active is True
    assert player.deactivated_at is None
    assert [p.nickname for p in await player_service.get_ranking(db_session)] == ["top"]
    assert len(await player_service.get_hall_of_fame(db_session)) == 1
    assert await auth_service.login(db_session, "top", "1234") is not None


@pytest.mark.asyncio
async def test_inactive_score_does_not_block_new_champion(db_session):
    cheater = await _player(db_session, "cheater", 2_147_483_647)
    db_session.add(HallOfFame(nickname="cheater", score=2_147_483_647, started_at=utcnow()))
    await _player(db_session, "honest", 0)
    await admin_player_service.deactivate(db_session, cheater.id)

    outcome = await player_service.save_game_result(db_session, "honest", 500, 1, 2)
    assert outcome.is_new_champion is True
    entries = await player_service.get_hall_of_fame(db_session)
    assert [(e.nickname, e.ended_at) for e in entries] == [("honest", None)]


# ── PIN 초기화 ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_reset_pin_issues_working_temporary_pin(db_session):
    player = await _player(db_session, "forgot")
    token = await _token(db_session, "forgot")

    pin = await admin_player_service.reset_pin(db_session, player.id)

    assert len(pin) == 4 and pin.isdigit()
    assert await auth_service.login(db_session, "forgot", pin) is not None
    assert await resolve_token(db_session, token) is None, "이전 로그인은 풀린다"
    other = "0000" if pin != "0000" else "0001"
    assert await auth_service.login(db_session, "forgot", other) is None


# ── 영구 삭제 ────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("header", ["", "다른이름", quote("다른이름")])
async def test_delete_requires_matching_nickname(db_session, header):
    player = await _player(db_session, "김피커")
    with pytest.raises(HTTPException) as error:
        await delete_player_endpoint(player.id, header, ADMIN, db_session)
    assert error.value.status_code == 400
    assert await player_service.check_nickname(db_session, "김피커")


@pytest.mark.asyncio
async def test_delete_removes_player_and_records(db_session):
    player = await _player(db_session, "김피커")
    await _player(db_session, "남는사람")
    await player_service.save_game_result(db_session, "김피커", 500, 1, 2)
    await player_service.save_game_result(db_session, "남는사람", 100, 1, 1)
    await _token(db_session, "김피커")

    await delete_player_endpoint(player.id, quote("김피커"), ADMIN, db_session)

    for model in (Player, PlayerSession, GameSession, PlayerStatsDaily, HallOfFame):
        left = await db_session.scalar(
            select(func.count()).select_from(model).where(model.nickname == "김피커")
        )
        assert left == 0, model.__tablename__
    assert await player_service.check_nickname(db_session, "남는사람")
    assert await db_session.scalar(select(func.count()).select_from(GameSession)) == 1
