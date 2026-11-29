"""应用入口。

运行:uvicorn app.main:app --host 127.0.0.1 --port 9223
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import app.models  # noqa: F401  # 注册全部 ORM 模型供 create_all
from app.api import (
    admin_users,
    apikeys,
    auth,
    imports,
    machine,
    mail,
    modules,
    parts,
    system,
)
from app.core.config import get_settings
from app.core.db import Base, engine
from app.services.mail_worker import MailWorker

logger = logging.getLogger("imds")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)
    if settings.is_production:
        settings.validate_production()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    # M1 骨架:开发环境直接建表;正式迁移一律走 alembic(M2 引入)
    if not settings.is_production:
        Base.metadata.create_all(engine)
    # 邮件轮询 worker:常驻线程,enabled=false 时空转(每轮读库检查配置)
    worker = MailWorker()
    worker.start()
    app.state.mail_worker = worker
    logger.info("IMDS portal backend started (env=%s, db=%s)", settings.app_env, settings.db_path)
    try:
        yield
    finally:
        worker.stop()


def create_app() -> FastAPI:
    app = FastAPI(title="IMDS Portal API", lifespan=lifespan)
    app.include_router(system.router)
    app.include_router(auth.router)
    app.include_router(apikeys.router)
    app.include_router(modules.router)
    app.include_router(parts.router)
    app.include_router(admin_users.router)
    app.include_router(imports.router)
    app.include_router(mail.router)
    app.include_router(machine.router)

    # 生产环境由 Nginx 伺服前端静态文件;此处兜底支持单进程部署
    static_dir = Path(__file__).resolve().parents[1] / "static"
    if static_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str):  # noqa: ARG001
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
