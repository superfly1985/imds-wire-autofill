"""密码散列:bcrypt。规则:仅要求 6 位以上,不做复杂度限制(业务拍板)。"""

import bcrypt

MIN_PASSWORD_LEN = 6


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode(), password_hash.encode())
    except ValueError:
        return False
