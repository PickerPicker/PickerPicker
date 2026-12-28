"""플레이어 비활성화 컬럼 추가

Revision ID: 0008_player_is_active
Revises: 0007_auth_attempts
Create Date: 2026-12-29
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0008_player_is_active"
down_revision: Union[str, None] = "0007_auth_attempts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 기존 플레이어는 전원 활성(TRUE)으로 시작한다.
    op.execute(
        "ALTER TABLE players ADD COLUMN IF NOT EXISTS is_active "
        "BOOLEAN NOT NULL DEFAULT TRUE"
    )
    op.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS deactivated_at TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE players DROP COLUMN IF EXISTS deactivated_at")
    op.execute("ALTER TABLE players DROP COLUMN IF EXISTS is_active")
