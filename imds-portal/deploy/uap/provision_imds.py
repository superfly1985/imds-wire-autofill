# One-off provisioning for the imds (IMDS Portal) relying party. Run on the
# UAP server as the ksd-uap service user with the unit's EnvironmentFile
# sourced (see 70.Config_Search_Ref/deploy/uap/provision_cs.py for the mode);
# idempotent on project slug and client name.
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models.identity import User
from app.models.project import OAuthClient, Project
from app.schemas.projects import OAuthClientCreate, ProjectWrite
from app.services.projects import create_oauth_client, create_project

REDIRECT_URIS = [
    "https://imds.ksdch.cn/api/auth/uap/callback",
    "http://127.0.0.1:5174/api/auth/uap/callback",
]
CLIENT_NAME = "imds-web"


def main() -> int:
    session = SessionLocal()
    try:
        actor = session.scalar(select(User).where(User.employee_number == "ADMIN"))
        if actor is None:
            print("NO_ADMIN_USER")
            return 1

        project = session.scalar(select(Project).where(Project.slug == "imds"))
        if project is None:
            project = create_project(
                session,
                ProjectWrite(
                    name="IMDS 记录管理",
                    slug="imds",
                    description="IMDS 模块数据记录与挂件进度跟踪(供自动化 Skill 读取)",
                    entry_url="https://imds.ksdch.cn",
                    active=True,
                    require_trusted_device=False,
                ),
                actor_user_id=actor.uap_user_id,
            )
            print(f"project created: {project.project_id}")
        else:
            print(f"project exists: {project.project_id}")

        existing = session.scalars(
            select(OAuthClient).where(
                OAuthClient.project_id == project.project_id,
                OAuthClient.name == CLIENT_NAME,
            )
        ).all()
        if existing:
            for client in existing:
                print(f"client exists: {client.client_id} active={client.active}")
            return 0

        client, secret = create_oauth_client(
            session,
            project.project_id,
            OAuthClientCreate(
                name=CLIENT_NAME,
                client_type="browser",
                redirect_uris=REDIRECT_URIS,
                allowed_scopes=["openid", "profile"],
            ),
            actor_user_id=actor.uap_user_id,
        )
        print(f"client created: {client.client_id}")
        if secret:
            print(f"client secret: {secret}")
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
