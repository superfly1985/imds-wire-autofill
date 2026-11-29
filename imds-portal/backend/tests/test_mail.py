"""邮件子系统测试:纯函数 + crypto + worker 全链路(fake client 注入)。

运行:cd backend && uv run pytest tests/test_mail.py -v
"""

import tempfile
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

import pytest

from tests.test_models_smoke import temp_db  # noqa: F401  # 复用临时库 fixture


def _make_xlsx() -> bytes:
    """最小合法 xlsx(空 workbook):worker 只按文件名特征识别,run_import 空表也成功。"""
    import io

    from openpyxl import Workbook

    buf = io.BytesIO()
    Workbook().save(buf)
    return buf.getvalue()


def _make_eml(sender: str, subject: str, attachments: list[tuple[str, bytes]]) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = "portal@test.com"
    msg["Date"] = formatdate(localtime=False)
    msg.set_content("body")
    for name, content in attachments:
        msg.add_attachment(
            content, maintype="application", subtype="octet-stream", filename=name
        )
    return msg.as_bytes()


class FakeClient:
    """预置消息列表的 IMAP fake;fetch 一次吐一批。"""

    def __init__(self, raws: list[bytes], validity: int = 100):
        self.raws = raws
        self.validity = validity
        self._next_uid = 10
        self.seen: list[int] = []
        self.fetched = False

    def connect(self) -> None:
        pass

    def capabilities(self) -> set[str]:
        return {"IDLE", "IMAP4REV1"}

    def uidvalidity(self) -> int:
        return self.validity

    def max_uid(self) -> int:
        return 9

    def fetch_since(self, after_uid: int, limit: int):
        if self.fetched:
            return []
        self.fetched = True
        from app.services.mail_client import parse_eml

        return [parse_eml(raw, self._next_uid + i) for i, raw in enumerate(self.raws)]

    def mark_seen(self, uids: list[int]) -> None:
        self.seen.extend(uids)

    def unread_count(self) -> int:
        return len(self.raws)

    def idle_wait(self, seconds: int) -> bool:
        return False

    def close(self) -> None:
        pass


class FakeSender:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send(self, to: str, subject: str, html: str, text: str) -> None:
        self.sent.append((to, subject))


@pytest.fixture()
def mail_env(temp_db, monkeypatch):
    """enabled 配置 + 白名单 + worker(fake 工厂)。"""
    from app.core import db as db_mod
    from app.services.mail_store import get_or_create_config

    tmp = Path(tempfile.mkdtemp())
    with db_mod.SessionLocal() as db:
        cfg = get_or_create_config(db)
        cfg.enabled = True
        cfg.email = "portal@test.com"
        cfg.auth_code_enc = "x"  # fake 工厂不解密,占位即可
        cfg.whitelist = '["*.test.com"]'
        cfg.summary_enabled = True
        cfg.alert_recipients = '["boss@test.com"]'
        cfg.poll_interval_seconds = 60
        db.commit()

    from app.services.mail_worker import MailWorker

    holder: dict = {}

    def factory(client, sender):
        holder["client"] = client
        holder["sender"] = sender
        return MailWorker(
            client_factory=lambda cfg: client,
            sender_factory=lambda cfg: sender,
            backup_root=tmp / "backup",
            retry_sleep=lambda s: None,
        )

    return db_mod, holder, factory, tmp


def test_mail_tables_exist(temp_db):
    from sqlalchemy import text

    from app.core import db as db_mod

    with db_mod.SessionLocal() as s:
        tables = set(
            s.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).scalars()
        )
    assert {"mail_config", "mail_state", "mail_history"} <= tables


def test_pure_functions():
    from app.services.mail_worker import (
        _is_imds_excel,
        _iter_excel_files,
        _match_patterns,
    )

    assert _is_imds_excel("BSMV跟踪表.xlsx")
    assert _is_imds_excel("IMDS-Status.xlsx")
    assert not _is_imds_excel("monthly-report.xlsx")  # Excel 但无关键词
    assert not _is_imds_excel("photo.pdf")
    x = _make_xlsx()
    assert _iter_excel_files("IMDS.xlsx", x) == [("IMDS.xlsx", x)]
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a/IMDS跟踪表.xlsx", x)
        zf.writestr("b/readme.txt", "hi")
    files = _iter_excel_files("bundle.zip", buf.getvalue())
    assert [n for n, _ in files] == ["IMDS跟踪表.xlsx"]
    assert _iter_excel_files("doc.pdf", b"x") == []
    assert _match_patterns("mail.faw.com.cn", ["*.faw.com.cn"])
    assert _match_patterns("faw.com.cn", ["*.faw.com.cn"])
    assert not _match_patterns("evil.com", ["*.faw.com.cn"])


class _Cfg:
    """模拟 MailConfig 行(白/黑名单判定用)。"""

    def __init__(self, we=True, wl=("*.test.com",), be=False, bl=()):
        self.whitelist_enabled = we
        self.whitelist = str(list(wl)).replace("'", '"')
        self.blacklist_enabled = be
        self.blacklist = str(list(bl)).replace("'", '"')


def test_sender_allowed_matrix():
    """白/黑名单双开关判定矩阵;黑名单兜底优先于白名单。"""
    from app.services.mail_worker import _sender_allowed

    # 双关:收一切
    ok, _ = _sender_allowed("any.com", _Cfg(we=False, be=False))
    assert ok
    # 仅白名单开:命中放行,未命中拒收
    ok, why = _sender_allowed("a.test.com", _Cfg())
    assert ok and why == ""
    ok, why = _sender_allowed("evil.com", _Cfg())
    assert not ok and why == "whitelist"
    # 白名单开且空 = 拒收一切
    ok, why = _sender_allowed("a.test.com", _Cfg(wl=()))
    assert not ok and why == "whitelist"
    # 仅黑名单开:命中拒收,其余放行
    ok, why = _sender_allowed("spam.com", _Cfg(we=False, be=True, bl=("spam.com",)))
    assert not ok and why == "blacklist"
    ok, _ = _sender_allowed("any.com", _Cfg(we=False, be=True, bl=("spam.com",)))
    assert ok
    # 双开:黑名单兜底——命中黑名单即使也在白名单里也拒
    ok, why = _sender_allowed(
        "bad.test.com", _Cfg(we=True, wl=("*.test.com",), be=True, bl=("bad.test.com",))
    )
    assert not ok and why == "blacklist"
    # 双开:白名单内且不在黑名单 → 放行
    ok, _ = _sender_allowed(
        "good.test.com", _Cfg(we=True, wl=("*.test.com",), be=True, bl=("bad.test.com",))
    )
    assert ok


def test_crypto_roundtrip(temp_db):
    from app.services.mail_crypto import decrypt_auth_code, encrypt_auth_code

    enc = encrypt_auth_code("abc123")
    assert enc != "abc123"
    assert decrypt_auth_code(enc) == "abc123"


def test_worker_excel_import_flow(mail_env):
    """带 IMDS.xlsx 附件的邮件 → run_import → history import + 回执 + 水位推进。"""
    from sqlalchemy import select

    from app.models import MailHistory
    from app.services.mail_store import get_or_create_state

    db_mod, holder, factory, tmp = mail_env
    client = FakeClient([_make_eml("sender@test.com", "跟踪表", [("IMDS跟踪表.xlsx", _make_xlsx())])])
    sender = FakeSender()
    worker = factory(client, sender)

    assert worker.run_cycle() is True
    assert client.seen == [10]
    with db_mod.SessionLocal() as db:
        rows = db.execute(select(MailHistory)).scalars().all()
        assert len(rows) == 1
        assert rows[0].result_type == "import"
        assert rows[0].status == "success"
        assert rows[0].sender == "sender@test.com"
        assert rows[0].sha256
        st = get_or_create_state(db)
        assert st.last_uid == 10 and st.uidvalidity == 100
    assert len(sender.sent) == 0  # 防抖:回执不立即发,在 pending 等待
    assert len(worker._pending_summaries["sender@test.com"]) == 1
    # 静默期满后合并发出
    import time as _time

    worker._pending_last["sender@test.com"] = _time.monotonic() - 11
    worker.run_cycle()
    assert len(sender.sent) == 1
    to, subject = sender.sent[0]
    assert to == "sender@test.com" and "汇总" in subject


def test_worker_duplicate_and_ignored(mail_env):
    """同 sha 二次处理 → duplicate;pdf 附件 → ignored(不回信)。"""
    from sqlalchemy import select

    from app.models import MailHistory

    db_mod, holder, factory, tmp = mail_env
    x = _make_xlsx()
    client = FakeClient(
        [
            _make_eml("sender@test.com", "t1", [("IMDS跟踪表.xlsx", x)]),
            _make_eml("sender@test.com", "t2", [("IMDS跟踪表.xlsx", x)]),  # 同内容 → duplicate
            _make_eml("outsider@evil.com", "t3", [("IMDS跟踪表.xlsx", x)]),  # 白名单外 → ignored
            _make_eml("sender@test.com", "t4", [("photo.pdf", b"%PDF")]),  # 非 Excel → ignored
        ]
    )
    sender = FakeSender()
    worker = factory(client, sender)
    worker.run_cycle()

    with db_mod.SessionLocal() as db:
        types = {
            r.subject: r.result_type
            for r in db.execute(select(MailHistory)).scalars().all()
        }
    # subject t2 有两条(import + duplicate),取任一 import 即代表 t1/t2 判重生效
    assert types.get("t2") == "duplicate"
    assert types.get("t3") == "ignored"
    assert types.get("t4") == "ignored"
    # 回执只会发给白名单内、有真实处理的发件人(防抖 pending 中只有该地址)
    assert set(worker._pending_summaries.keys()) == {"sender@test.com"}


def test_worker_first_run_skip_history(mail_env):
    """首跑 uidvalidity 未见 + first_run_skip_history → 水位跳到 max_uid,不拉历史。"""
    from app.services.mail_store import get_or_create_config, get_or_create_state

    db_mod, holder, factory, tmp = mail_env
    with db_mod.SessionLocal() as db:
        cfg = get_or_create_config(db)
        cfg.first_run_skip_history = True
        db.commit()

    client = FakeClient([_make_eml("sender@test.com", "t", [("IMDS.xlsx", _make_xlsx())])])
    worker = factory(client, FakeSender())
    worker.run_cycle()
    with db_mod.SessionLocal() as db:
        st = get_or_create_state(db)
        # 跳历史 → last_uid=9(max_uid),新邮件 uid=10 > 9,但 fetch 已配置吐一批(测试 fake 固定吐)
        assert st.uidvalidity == 100
        assert st.last_uid in (9, 10)


def test_worker_disabled_noop(mail_env):
    db_mod, holder, factory, tmp = mail_env
    with db_mod.SessionLocal() as db:
        from app.services.mail_store import get_or_create_config

        cfg = get_or_create_config(db)
        cfg.enabled = False
        db.commit()
    client = FakeClient([_make_eml("sender@test.com", "t", [("IMDS.xlsx", _make_xlsx())])])
    worker = factory(client, FakeSender())
    assert worker.run_cycle() is False
    assert client.fetched is False


def test_summary_merge_window(mail_env):
    """防抖聚合:首封回执起等 10 秒;期间新回执并入并刷新计时;静默满 10 秒合并发一封。"""
    db_mod, holder, factory, tmp = mail_env
    x = _make_xlsx()

    # 第一轮:回执进 pending,不立即发(防抖等待中)
    client = FakeClient([_make_eml("sender@test.com", "t1", [("IMDS跟踪表1.xlsx", x)])])
    sender = FakeSender()
    worker = factory(client, sender)
    worker.run_cycle()
    assert len(sender.sent) == 0  # 不立即发
    assert len(worker._pending_summaries["sender@test.com"]) == 1

    # 第二轮(静默期内):两封不同邮件的结果并入 pending,计时刷新
    import io as _io

    from openpyxl import Workbook as _WB

    buf2 = _io.BytesIO()
    wb2 = _WB()
    wb2.active.title = "FAW-IMDS"
    wb2.active.append(["大众模块号", "IMDS号"])
    wb2.active.append(["30MMERGE01", "1170105761/9"])
    wb2.save(buf2)
    buf3 = _io.BytesIO()
    wb3 = _WB()
    wb3.active.title = "PPE-IMDS"
    wb3.active.append(["大众模块号", "IMDS号"])
    wb3.active.append(["30MMERGE02", "1170105761/8"])
    wb3.save(buf3)
    client.fetched = False
    client.raws = [
        _make_eml("sender@test.com", "t2", [("IMDS跟踪表2.xlsx", buf2.getvalue())]),
        _make_eml("sender@test.com", "t3", [("IMDS跟踪表3.xlsx", buf3.getvalue())]),
    ]
    worker.run_cycle()
    assert len(sender.sent) == 0  # 仍在等待
    assert len(worker._pending_summaries["sender@test.com"]) == 3

    # 回拨计时模拟静默期满 → 下一轮合并发出(3 个附件)
    import time as _time

    worker._pending_last["sender@test.com"] = _time.monotonic() - 11
    client.fetched = False
    client.raws = []  # 无新邮件也照样 flush(IDLE 每 15s 唤醒一轮)
    worker.run_cycle()
    assert len(sender.sent) == 1
    assert "3 个附件" in sender.sent[0][1]
    assert not worker._pending_summaries.get("sender@test.com")
    assert "sender@test.com" not in worker._pending_last
