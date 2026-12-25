"""src.models.auth_attempt
로그인 시도 횟수. 키는 제한 이름 + 값의 해시.
"""
from datetime import datetime
from sqlalchemy import String, Integer, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from src.core.database import Base


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
