"""src.commands.set_admin_password
관리자 비밀번호 변경: 표준 입력 한 줄 > 규칙 확인 > 교체 + 그 계정의 로그인 해제
사용: docker exec -i pickerpicker-back python -m src.commands.set_admin_password <관리자 아이디>
"""
import asyncio
import sys

from src.core.admin_password import admin_password_problem
from src.core.database import AsyncSessionLocal, engine
from src.services import admin_auth_service


async def run(username: str, password: str) -> int:
    reason = admin_password_problem(password)
    if reason:
        print(f"바꾸지 않았습니다: {reason}")
        return 1
    try:
        async with AsyncSessionLocal() as db:
            is_changed = await admin_auth_service.change_password(db, username, password)
    finally:
        await engine.dispose()
    print("바꿨습니다. 이 계정은 다시 로그인해야 합니다" if is_changed else "바꾸지 않았습니다: 없는 관리자입니다")
    return 0 if is_changed else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("사용: python -m src.commands.set_admin_password <관리자 아이디>  (새 비밀번호는 표준 입력)")
    # 인자로 받으면 프로세스 목록과 셸 기록에 남는다
    sys.exit(asyncio.run(run(sys.argv[1], sys.stdin.readline().rstrip("\r\n"))))
