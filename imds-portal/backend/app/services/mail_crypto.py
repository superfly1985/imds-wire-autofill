"""邮箱授权码 Fernet 加解密;密钥 MAIL_SECRET 只在环境变量。

移植自 70.Config_Search_Ref。dev 未配置 MAIL_SECRET 时自动生成持久化开发密钥
(data_dir/mail_secret.dev.key),开发环境开箱即用且重启后仍可解密;
production 缺失时抛 RuntimeError(API 转 400 提示),密钥文件绝不进 git。
"""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_DEV_KEY_NAME = "mail_secret.dev.key"


def _dev_key() -> bytes:
    """读取或生成持久化开发密钥,保证跨进程重启一致。"""
    path = get_settings().data_dir / _DEV_KEY_NAME
    if path.is_file():
        key = path.read_text().strip()
        if key:
            return key.encode()
    key = Fernet.generate_key()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(key)
    return key


def _fernet() -> Fernet:
    settings = get_settings()
    if settings.mail_secret:
        key: bytes = settings.mail_secret.encode()
    else:
        if settings.is_production:
            raise RuntimeError("MAIL_SECRET 未配置,无法加解密邮箱授权码")
        key = _dev_key()
    try:
        return Fernet(key)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("MAIL_SECRET 不是合法的 Fernet key") from exc


def encrypt_auth_code(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_auth_code(enc: str) -> str:
    try:
        return _fernet().decrypt(enc.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("授权码解密失败:MAIL_SECRET 与加密时不一致") from exc
