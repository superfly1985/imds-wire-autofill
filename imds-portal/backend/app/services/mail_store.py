"""mail_config / mail_state 单行表的取用与 JSON 字段解析。移植自 70.Config_Search_Ref。"""

import json

from sqlalchemy.orm import Session

from app.models import MailConfig, MailState


def get_or_create_config(db: Session) -> MailConfig:
    cfg = db.get(MailConfig, 1)
    if cfg is None:
        cfg = MailConfig(id=1)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def get_or_create_state(db: Session) -> MailState:
    st = db.get(MailState, 1)
    if st is None:
        st = MailState(id=1)
        db.add(st)
        db.commit()
        db.refresh(st)
    return st


def parse_json_list(raw: str) -> list[str]:
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(x).strip() for x in data if str(x).strip()]
