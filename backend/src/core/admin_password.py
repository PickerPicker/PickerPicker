"""src.core.admin_password
관리자 비밀번호 규칙과 해시.
"""
import bcrypt

MIN_LENGTH = 12
# bcrypt가 읽는 최대 바이트 (넘는 부분은 무시되거나 오류)
MAX_BYTES = 72


def admin_password_problem(password: str) -> str | None:
    """쓸 수 없는 이유. 써도 되면 None."""
    if len(password) < MIN_LENGTH:
        return f"{MIN_LENGTH}자 이상이어야 합니다"
    try:
        size = len(password.encode())
    except UnicodeEncodeError:
        return "저장할 수 없는 문자가 있습니다"
    if size > MAX_BYTES:
        return f"{MAX_BYTES}바이트를 넘을 수 없습니다"
    return None


def hash_admin_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
