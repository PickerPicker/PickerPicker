FROM python:3.13-slim

WORKDIR /app

RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

# uv 설치
RUN pip install --no-cache-dir uv

# 의존성 먼저 복사 (캐시 레이어 활용)
COPY pyproject.toml ./

# 의존성 설치 — pyproject.toml을 단일 진실 소스로 사용한다.
# 이미지의 시스템 Python에 설치하므로 기동 스크립트는 `uv run` 없이 명령을 직접 실행한다.
# (기존: 패키지명 하드코딩 → pyproject에 bcrypt 추가돼도 누락되던 문제 해결)
RUN uv pip install --system --no-cache -r pyproject.toml

COPY src/ ./src/
COPY alembic.ini ./alembic.ini
COPY alembic/ ./alembic/
COPY scripts/run_migrations.sh /run_migrations.sh
RUN chmod +x /run_migrations.sh

ENV TZ=Asia/Seoul
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV ENVIRONMENT=prod

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

ENTRYPOINT ["/bin/sh", "-c", "/run_migrations.sh && exec uvicorn src.main:app --host 0.0.0.0 --port 8000"]
