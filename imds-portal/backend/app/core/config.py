"""应用配置:全部来自环境变量,密钥永不进仓库。

继承 70.Config_Search_Ref 的模式;本地账号密码登录为主 + UAP OIDC 登录 +
API Key(给 Skill/自动化脚本用)。
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]  # backend/
PROJECT_ROOT = BACKEND_DIR.parent  # imds-portal/(.env 放这里)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # dev 时允许未配置项有宽松默认;production 启动时强制校验
    app_env: str = "dev"  # dev | production
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = ""  # 留空则用 data_dir / imds.sqlite3

    # 会话(HMAC 签名 cookie);生产必须显式提供
    session_secret: str = ""
    session_ttl_days: int = 30

    # 机器接入(Skill / 自动化脚本),请求头 X-API-Key
    api_key_header: str = "X-API-Key"

    # KSD-UAP OIDC 接入(Authorization Code + S256 PKCE);留空则隐藏 UAP 登录入口
    uap_issuer: str = "https://uap.meta-qa.cn"
    uap_client_id: str = ""
    uap_audience: str = ""  # = UAP 的 project_id,即 JWT aud
    uap_redirect_uri: str = ""  # 如 https://imds.ksdch.cn/api/auth/uap/callback
    uap_scope: str = "openid profile"

    # 外呼超时(UAP discovery/JWKS/token)
    http_timeout_seconds: float = 15.0

    # 邮箱授权码 Fernet 密钥(Fernet key 格式);production 缺失时邮件功能报 400,站点照常起
    mail_secret: str = ""

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def uap_ready(self) -> bool:
        return bool(self.uap_client_id and self.uap_audience and self.uap_redirect_uri)

    @property
    def db_path(self) -> Path:
        if self.database_url:
            return Path(self.database_url.replace("sqlite:///", ""))
        return self.data_dir / "imds.sqlite3"

    def validate_production(self) -> None:
        """production 启动前的硬性检查,防止带着弱配置上线。"""
        problems: list[str] = []
        if not self.session_secret or len(self.session_secret) < 32:
            problems.append("SESSION_SECRET 必须设置为至少 32 位随机串")
        if self.uap_ready and not self.uap_issuer.startswith("https://"):
            problems.append("UAP_ISSUER 生产环境必须是 https")
        if problems:
            raise RuntimeError("生产配置缺失:\n  - " + "\n  - ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
