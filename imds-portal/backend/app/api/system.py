"""系统路由:健康检查(公开)+ API Key 机器接入探测。"""

from fastapi import APIRouter

from app.api.deps import RequireApiKey

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/health")
def health():
    return {"ok": True, "service": "imds-portal"}


@router.get("/whoami-machine")
def whoami_machine(key: RequireApiKey):
    """API Key 探测:Skill 用它验证钥匙有效性。"""
    return {"ok": True, "key_name": getattr(key, "name", "")}
