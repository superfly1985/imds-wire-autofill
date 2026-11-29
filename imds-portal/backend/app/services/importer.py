"""Excel 导入管道:解析 → 清洗 → upsert → 批次留痕。

单一入口 run_import():网页上传按钮与后续邮件轮询(特征识别命中 Excel 附件)
共用同一流程,source 区分来源;数据权威性:website 回填值永不被导入覆盖。

适配两类文件(《参考数据/Excel结构分析.md》实测画像):
- 416-2 BSMV 型:基础信息(模块主数据)+ BOM(零件明细)+ 端子线径
- IMDS状态跟踪表型:FAW-IMDS / PPE-IMDS / VOLVO-IMDS / FAW-CAMDS 各项目域流水
表头一律第 1 行,按列名取值(列序无关)。
"""

import json
from datetime import datetime
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    BomPart,
    ImdsFlow,
    ImportBatch,
    Module,
    OrgCode,
    Project,
    StatusDict,
    TerminalSpec,
    derive_ref_type,
)
from app.services import cleaning
from app.services.cleaning import imds_version_sort_key

# 跟踪表 sheet 名 → 项目域
FLOW_SHEET_PROJECTS = {
    "FAW-IMDS": ("FAW-IMDS", "一汽-大众"),
    "PPE-IMDS": ("PPE-IMDS", "PPE(奥迪/保时捷)"),
    "VOLVO-IMDS": ("VOLVO-IMDS", "Volvo"),
    "FAW-CAMDS": ("CAMDS", "CAMDS(遗留)"),
}
# BSMV 主数据/BOM 默认归属域(实测与 FAW-IMDS 10/10 关联)
DEFAULT_MASTER_PROJECT = ("FAW-IMDS", "一汽-大众")

STATUS_DRAFT_VERSION = "0.01"  # 版本 0.01 = 编辑中未提交

# 内置标准状态映射(设计文档 3.3):导入前自动补种 status_dict,避免空库时
# 全部状态未命中(2026-11-28 生产首导踩坑:1699 条 is_latest 流水 status_std 为空)
DEFAULT_STATUS_MAP = {
    "正在被处理": "processing",
    "还未被浏览": "unbrowsed",
    "已被浏览的": "browsed",
    "已被接受的": "accepted",
    "已经被拒绝": "rejected",
    "已被拒绝的": "rejected",
    "取消 (cancelled by sender)": "cancelled",
    "cancelled by sender": "cancelled",
}


class _Sheet:
    """第 1 行为表头的只读 sheet 视图,按列名取值。"""

    def __init__(self, ws) -> None:
        self.ws = ws
        rows = ws.iter_rows(values_only=True)
        self.headers: list[str] = []
        for header in next(rows, []):
            self.headers.append(str(header).strip() if header is not None else "")
        self._rows = list(rows)

    def rows(self):
        for row in self._rows:
            if row is None or all(v is None or str(v).strip() == "" for v in row):
                continue
            yield row

    def col(self, *names: str) -> int | None:
        for name in names:
            for i, h in enumerate(self.headers):
                if h == name:
                    return i
        return None

    def get(self, row: tuple, idx: int | None) -> object:
        if idx is None or idx >= len(row):
            return None
        value = row[idx]
        if isinstance(value, str):
            value = value.strip()
            return value if value else None
        return value


class _Report:
    """规则命中统计 + 警告/错误明细(capped 防爆库)。"""

    def __init__(self) -> None:
        self.rules: dict[str, int] = {}
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self._cap = 200

    def hit(self, rule: str, n: int = 1) -> None:
        self.rules[rule] = self.rules.get(rule, 0) + n

    def warn(self, sheet: str, row_no: int, msg: str) -> None:
        if len(self.warnings) < self._cap:
            self.warnings.append(f"[{sheet}!r{row_no}] {msg}")

    def error(self, sheet: str, row_no: int, msg: str) -> None:
        if len(self.errors) < self._cap:
            self.errors.append(f"[{sheet}!r{row_no}] {msg}")


def _get_project(db: Session, code: str, name: str) -> Project:
    proj = db.execute(select(Project).where(Project.code == code)).scalar_one_or_none()
    if proj is None:
        proj = Project(code=code, name=name, source_sheet=code)
        db.add(proj)
        db.flush()
    return proj


def _seed_default_status_map(db: Session) -> None:
    """内置映射落库(is_confirmed=True);DB 内已有映射优先级更高。"""
    for raw, std in DEFAULT_STATUS_MAP.items():
        exists = db.execute(
            select(StatusDict.id).where(
                StatusDict.raw_value == raw, StatusDict.project_code == ""
            )
        ).scalar_one_or_none()
        if exists is None:
            db.add(
                StatusDict(raw_value=raw, std_value=std, is_confirmed=True, remark="内置标准映射")
            )


def _status_mapping(db: Session) -> dict[str, str]:
    """内置映射打底,DB 映射覆盖(DB 可改内置行为/加域专属映射)。"""
    mapping = dict(DEFAULT_STATUS_MAP)
    for raw, std in db.execute(select(StatusDict.raw_value, StatusDict.std_value)).all():
        if std:
            mapping[raw] = std
    return mapping


def _add_status_candidate(db: Session, raw: str) -> None:
    exists = db.execute(
        select(StatusDict.id).where(StatusDict.raw_value == raw, StatusDict.project_code == "")
    ).scalar_one_or_none()
    if exists is None:
        db.add(StatusDict(raw_value=raw, std_value="", is_confirmed=False))


def _add_org_code(db: Session, code_type: str, code: str, org_name: str) -> None:
    if not code:
        return
    exists = db.execute(
        select(OrgCode.id).where(
            OrgCode.code_type == code_type,
            OrgCode.code == code,
            OrgCode.org_name == (org_name or ""),
        ).limit(1)
    ).scalar_one_or_none()
    if exists is None:
        db.add(OrgCode(code_type=code_type, code=code, org_name=org_name))


def _get_module(db: Session, norm: str, raw: str, project_id: int | None) -> Module:
    module = db.execute(select(Module).where(Module.module_no_norm == norm)).scalar_one_or_none()
    if module is None:
        module = Module(module_no_norm=norm, module_no_raw=raw or norm, project_id=project_id)
        db.add(module)
        db.flush()
    elif project_id is not None and module.project_id is None:
        module.project_id = project_id
    return module


# ---------------------------------------------------------------------------
# 各 sheet 处理器
# ---------------------------------------------------------------------------


def _import_master(db: Session, sheet: _Sheet, rep: _Report, project_id: int) -> dict[str, int]:
    """基础信息 sheet → modules 主数据(只填空字段,不覆盖已有非空值)。"""
    c = {
        "no": sheet.col("模块号"), "name_de": sheet.col("名称"),
        "name_cn": sheet.col("中文名称"), "drawing": sheet.col("图纸号"),
        "ddate": sheet.col("图纸日期"), "weight": sheet.col("重量"),
        "aem": sheet.col("冻结AEM"), "slice": sheet.col("端子切片车型项目代码"),
        "tooling": sheet.col("工装检验报告编号"), "vehicle": sheet.col("车型"),
    }
    stats = {"ok": 0, "error": 0}
    for row_no, row in enumerate(sheet.rows(), start=2):
        raw_no = sheet.get(row, c["no"])
        norm = cleaning.norm_module_no(str(raw_no or ""))
        if not norm:
            rep.error("基础信息", row_no, "模块号为空,拒收")
            stats["error"] += 1
            continue
        rep.hit("module_no_norm")
        module = _get_module(db, norm, str(raw_no or ""), project_id)

        # noqa: B023 — 闭包引用当前行对象,定义后立即在本次迭代内消费
        def _fill(attr: str, value: object) -> None:  # noqa: B023
            if value is not None and not getattr(module, attr):  # noqa: B023
                setattr(module, attr, str(value))  # noqa: B023

        _fill("name_de", sheet.get(row, c["name_de"]))
        _fill("name_cn", sheet.get(row, c["name_cn"]))
        _fill("drawing_no", sheet.get(row, c["drawing"]))
        _fill("aem_frozen", sheet.get(row, c["aem"]))
        _fill("slice_vehicle_code", sheet.get(row, c["slice"]))
        _fill("tooling_report_no", sheet.get(row, c["tooling"]))
        if (v := sheet.get(row, c["vehicle"])) is not None:
            vt = cleaning.norm_vehicle_type(v)
            if vt and not module.vehicle_type:
                module.vehicle_type = vt
        if (v := sheet.get(row, c["ddate"])) is not None:
            d, warn = cleaning.parse_date_multi(v)
            if warn:
                rep.warn("基础信息", row_no, warn)
            if d and module.drawing_date is None:
                module.drawing_date = d
                module.drawing_date_raw = str(v)
        if (v := sheet.get(row, c["weight"])) is not None:
            w, warn = cleaning.parse_weight(v)
            if warn:
                rep.warn("基础信息", row_no, warn)
            rep.hit("weight_num")
            if w is not None and module.weight_g is None:
                module.weight_g = w
                module.weight_raw = str(v)
        stats["ok"] += 1
    return stats


def _import_bom(db: Session, sheet: _Sheet, rep: _Report, project_id: int) -> dict[str, int]:
    """BOM sheet → bom_parts(业务键 module_id+part_no+ident;不动 added_* 回写字段)。"""
    c = {
        "no": sheet.col("模块号"), "mident": sheet.col("模块ident"),
        "part": sheet.col("图纸散件零件号"), "ident": sheet.col("Ident"),
        "type": sheet.col("散件名称"), "qty": sheet.col("系统用量"),
        "gauge": sheet.col("端子线径"), "ckd": sheet.col("CKD/LC"),
        "supplier": sheet.col("供应商"), "bmg": sheet.col("BMG"),
        "imds": sheet.col("IMDS"), "elv": sheet.col("FAW-VW ELV Number"),
        "rdate": sheet.col("报告时间"), "mat": sheet.col("主要材料"),
        "org": sheet.col("送检机构"),
    }
    stats = {"ok": 0, "error": 0, "new": 0, "upd": 0}
    module_ident_cache: dict[str, str] = {}
    for row_no, row in enumerate(sheet.rows(), start=2):
        raw_no = sheet.get(row, c["no"])
        norm = cleaning.norm_module_no(str(raw_no or ""))
        if not norm:
            rep.error("BOM", row_no, "模块号为空,拒收")
            stats["error"] += 1
            continue
        raw_part = sheet.get(row, c["part"])
        part_no = cleaning.norm_part_no(str(raw_part or ""))
        ident_raw = sheet.get(row, c["ident"])
        try:
            ident = int(float(ident_raw))
        except (TypeError, ValueError):
            rep.error("BOM", row_no, f"Ident 非法: {ident_raw!r},拒收")
            stats["error"] += 1
            continue
        if not part_no:
            rep.error("BOM", row_no, "零件号为空,拒收")
            stats["error"] += 1
            continue

        module = _get_module(db, norm, str(raw_no or ""), project_id)
        if (v := sheet.get(row, c["mident"])) is not None and norm not in module_ident_cache:
            module_ident_cache[norm] = str(v)
            if not module.module_ident:
                module.module_ident = str(v)

        part_type = str(sheet.get(row, c["type"]) or "")
        ref_type = derive_ref_type(part_type)
        rep.hit("ref_type")
        qty_raw = sheet.get(row, c["qty"])
        qty = float(qty_raw) if isinstance(qty_raw, (int, float)) else None
        gauge = sheet.get(row, c["gauge"])
        gauge = float(gauge) if isinstance(gauge, (int, float)) else None
        imds_main, imds_ver, warn = cleaning.parse_imds_no(str(sheet.get(row, c["imds"]) or ""))
        if warn:
            rep.warn("BOM", row_no, warn)
        rdate_val = sheet.get(row, c["rdate"])
        report_date, rwarn = cleaning.parse_date_multi(rdate_val) if rdate_val else (None, None)
        if rwarn:
            rep.warn("BOM", row_no, rwarn)

        part = db.execute(
            select(BomPart).where(
                BomPart.module_id == module.id, BomPart.part_no == part_no, BomPart.ident == ident
            )
        ).scalar_one_or_none()
        created = part is None
        if created:
            part = BomPart(
                module_id=module.id, part_no=part_no,
                part_no_raw=str(raw_part or ""), ident=ident,
            )
            db.add(part)
            stats["new"] += 1
        else:
            stats["upd"] += 1

        # noqa: B023 — 闭包引用当前行对象,定义后立即在本次迭代内消费
        def _set(attr: str, value: object, force: bool = False) -> None:  # noqa: B023
            if value is None:
                return
            if force or not getattr(part, attr):  # noqa: B023
                setattr(part, attr, value)  # noqa: B023

        _set("part_type", part_type, True)
        _set("ref_type", ref_type, True)
        _set("qty", qty, True)
        _set("wire_gauge", gauge)
        _set("ckd_lc", str(sheet.get(row, c["ckd"]) or ""), True)
        _set("supplier", str(sheet.get(row, c["supplier"]) or ""), True)
        _set("bmg", str(sheet.get(row, c["bmg"]) or ""))
        _set("imds_ref_main", imds_main, True)
        _set("imds_ref_ver", imds_ver, True)
        _set("imds_ref_raw", str(sheet.get(row, c["imds"]) or ""), True)
        _set("elv_no", str(sheet.get(row, c["elv"]) or ""))
        _set("report_date", report_date)
        _set("report_date_raw", str(rdate_val) if rdate_val else "")
        _set("main_material", str(sheet.get(row, c["mat"]) or ""))
        _set("test_org", str(sheet.get(row, c["org"]) or ""))
        stats["ok"] += 1
    return stats


def _import_terminal_specs(db: Session, sheet: _Sheet, rep: _Report) -> dict[str, int]:
    """端子线径 sheet → terminal_specs;module_id 按零件号反查 BOM 回填。"""
    c = {
        "ident": sheet.col("Ident"), "part": sheet.col("图纸散件零件号"),
        "gauge": sheet.col("端子线径"), "ckd": sheet.col("CKD/LC"),
        "supplier": sheet.col("供应商"), "ir": sheet.col("IR排序"),
        "aut": sheet.col("AUT排序"),
    }
    stats = {"ok": 0, "error": 0, "new": 0}
    for row_no, row in enumerate(sheet.rows(), start=2):
        try:
            ident = int(float(sheet.get(row, c["ident"])))
        except (TypeError, ValueError):
            rep.error("端子线径", row_no, "Ident 非法,拒收")
            stats["error"] += 1
            continue
        raw_part = sheet.get(row, c["part"])
        part_no = cleaning.norm_part_no(str(raw_part or ""))
        gauge = sheet.get(row, c["gauge"])
        gauge = float(gauge) if isinstance(gauge, (int, float)) else None
        ckd = str(sheet.get(row, c["ckd"]) or "")
        exists = db.execute(
            select(TerminalSpec).where(
                TerminalSpec.ident == ident, TerminalSpec.wire_gauge == gauge,
                TerminalSpec.ckd_lc == ckd,
            )
        ).scalar_one_or_none()
        if exists is not None:
            stats["ok"] += 1
            continue
        spec = TerminalSpec(ident=ident, part_no=part_no, wire_gauge=gauge, ckd_lc=ckd)
        supplier = sheet.get(row, c["supplier"])
        if supplier:
            spec.supplier = str(supplier)
        ir = sheet.get(row, c["ir"])
        if isinstance(ir, (int, float)):
            spec.ir_sort = int(ir)
        aut = sheet.get(row, c["aut"])
        if isinstance(aut, (int, float)):
            spec.aut_sort = int(aut)
        # module_id 反查:同一零件号可能跨模块,取首个命中
        bom_hit = db.execute(
            select(BomPart.module_id).where(BomPart.part_no == part_no).limit(1)
        ).scalar_one_or_none()
        if bom_hit is not None:
            spec.module_id = bom_hit
        db.add(spec)
        stats["new"] += 1
        stats["ok"] += 1
    return stats


def _flow_col(sheet: _Sheet, names: list[str]) -> int | None:
    return sheet.col(*names)


def _import_flows(
    db: Session, sheet_name: str, sheet: _Sheet, rep: _Report, mapping: dict[str, str]
) -> dict[str, int]:
    """跟踪表流水 sheet → imds_flows(website 权威保护 + is_latest 重算)。"""
    project_code, project_name = FLOW_SHEET_PROJECTS.get(sheet_name, (sheet_name, sheet_name))
    proj = _get_project(db, project_code, project_name)

    c_module = _flow_col(sheet, ["大众模块号", "Volvo模块号"])
    c = {
        "phase": _flow_col(sheet, ["项目", "车型"]),
        "aptiv_no": sheet.col("安波福号"),
        "aptiv_pn": sheet.col("Aptiv PN"),
        "name_de": sheet.col("德文描述"),
        "drawing": sheet.col("图纸号"),
        "ddate": sheet.col("图纸日期"),
        "w_sub": sheet.col("提交重量"),
        "w_appr": sheet.col("认可重量"),
        "w_calc": sheet.col("计算重量"),
        "imds": sheet.col("IMDS号"),
        "d_sub": sheet.col("提交日期"),
        "d_appr": sheet.col("审批日期"),
        "status": sheet.col("状态"),
        "code": sheet.col("提交code"),
        "duns": sheet.col("邓白氏码"),
        "remark": sheet.col("备注"),
        "redg": sheet.col("提交红格拉默"),
        "supplier_no": sheet.col("供应商编号"),
    }
    if c_module is None:
        rep.error(sheet_name, 1, "找不到模块号列(大众模块号/Volvo模块号),整 sheet 跳过")
        return {"ok": 0, "error": 0, "new": 0, "upd": 0, "skip_website": 0}

    stats = {"ok": 0, "error": 0, "new": 0, "upd": 0, "skip_website": 0}
    touched: set[tuple[str, str]] = set()
    for row_no, row in enumerate(sheet.rows(), start=2):
        raw_no = sheet.get(row, c_module)
        norm = cleaning.norm_module_no(str(raw_no or ""))
        if not norm:
            rep.error(sheet_name, row_no, "模块号为空,拒收")
            stats["error"] += 1
            continue
        imds_main, imds_ver, warn = cleaning.parse_imds_no(str(sheet.get(row, c["imds"]) or ""))
        if warn:
            rep.warn(sheet_name, row_no, warn)
        if not imds_main:
            # 实测跟踪表有 6 行 IMDS 为空(备注多为 删除/遗留 行)——跳过不算错误
            rep.warn(sheet_name, row_no, "IMDS 主号为空,跳过该行")
            stats["skip_no_imds"] = stats.get("skip_no_imds", 0) + 1
            continue
        rep.hit("imds_no")

        # 状态映射(未命中→落候选字典 + 警告)
        status_raw = str(sheet.get(row, c["status"]) or "")
        status_std, swarn = cleaning.map_status(status_raw, mapping)
        if swarn:
            rep.warn(sheet_name, row_no, swarn)
            rep.hit("status_map")
            _add_status_candidate(db, status_raw)
        if imds_ver == STATUS_DRAFT_VERSION:
            status_std = "draft"  # 版本 0.01 = 编辑中未提交

        # 提交 code 拆分 + 字典沉淀
        code_raw = sheet.get(row, c["code"])
        code, org_name = cleaning.split_submit_code(code_raw)
        rep.hit("submit_code_split")
        if code and org_name:
            _add_org_code(db, "submit_code", code, org_name)
        duns = sheet.get(row, c["duns"])
        duns = str(int(duns)) if isinstance(duns, (int, float)) else str(duns or "")
        if duns:
            _add_org_code(db, "duns", duns, "")
        supplier_no = sheet.get(row, c["supplier_no"])
        if supplier_no:
            _add_org_code(db, "supplier_no", str(supplier_no), project_name)

        # 重量/日期
        w_sub, warn1 = cleaning.parse_weight(sheet.get(row, c["w_sub"]))
        w_appr, warn2 = cleaning.parse_weight(sheet.get(row, c["w_appr"]))
        w_calc, warn3 = cleaning.parse_weight(sheet.get(row, c["w_calc"]))
        for w in (warn1, warn2, warn3):
            if w:
                rep.warn(sheet_name, row_no, w)
        rep.hit("weight_num")
        d_sub_v = sheet.get(row, c["d_sub"])
        d_sub, warn1 = cleaning.parse_date_multi(d_sub_v) if d_sub_v else (None, None)
        d_appr_v = sheet.get(row, c["d_appr"])
        d_appr, warn2 = cleaning.parse_date_multi(d_appr_v) if d_appr_v else (None, None)
        for w in (warn1, warn2):
            if w:
                rep.warn(sheet_name, row_no, w)
        rep.hit("parse_date")
        ddraw_v = sheet.get(row, c["ddate"])
        ddraw, warn = cleaning.parse_date_multi(ddraw_v) if ddraw_v else (None, None)
        if warn:
            rep.warn(sheet_name, row_no, warn)

        # 模块壳(流水先到、主数据后到也成立)
        module = _get_module(db, norm, str(raw_no or ""), proj.id)
        if not module.name_de and (v := sheet.get(row, c["name_de"])):
            module.name_de = str(v)
        if not module.drawing_no and (v := sheet.get(row, c["drawing"])):
            module.drawing_no = str(v)

        flow = db.execute(
            select(ImdsFlow).where(
                ImdsFlow.module_no_norm == norm,
                ImdsFlow.imds_main == imds_main,
                ImdsFlow.imds_version == imds_ver,
            )
        ).scalar_one_or_none()
        if flow is not None and flow.source == "website":
            # 权威性:官网回填行不被导入覆盖
            stats["skip_website"] += 1
            continue
        created = flow is None
        if created:
            flow = ImdsFlow(
                module_id=module.id, module_no_norm=norm, project_id=proj.id,
                imds_main=imds_main, imds_version=imds_ver,
                imds_raw=str(sheet.get(row, c["imds"]) or ""),
                source="import",
            )
            db.add(flow)
            stats["new"] += 1
        else:
            stats["upd"] += 1

        flow.module_id = module.id
        if flow.project_id is None:
            flow.project_id = proj.id
        if (v := sheet.get(row, c["phase"])) is not None:
            flow.project_phase = str(v)
        if (v := sheet.get(row, c["name_de"])) is not None and not flow.name_de:
            flow.name_de = str(v)
        if (v := sheet.get(row, c["drawing"])) is not None and not flow.drawing_no:
            flow.drawing_no = str(v)
        if w_sub is not None:
            flow.weight_submitted_g = w_sub
            flow.weight_submitted_raw = str(sheet.get(row, c["w_sub"]))
        if w_appr is not None:
            flow.weight_approved_g = w_appr
            flow.weight_approved_raw = str(sheet.get(row, c["w_appr"]))
        if w_calc is not None:
            flow.weight_calculated_g = w_calc
            flow.weight_calculated_raw = str(sheet.get(row, c["w_calc"]))
        if d_sub is not None:
            flow.date_submitted = d_sub
            flow.date_submitted_raw = str(d_sub_v)
        if d_appr is not None:
            flow.date_approved = d_appr
            flow.date_approved_raw = str(d_appr_v)
        if status_std:
            flow.status_std = status_std
        if status_raw:
            flow.status_raw = status_raw
        if code:
            flow.submit_code = code
        if org_name:
            flow.submit_org_name = org_name
        if code_raw is not None:
            flow.submit_code_raw = str(code_raw)
        if duns:
            flow.duns = duns
        if (v := sheet.get(row, c["aptiv_no"])) is not None:
            flow.aptiv_no = str(int(v)) if isinstance(v, float) and v == int(v) else str(v)
        if (v := sheet.get(row, c["aptiv_pn"])) is not None:
            flow.aptiv_pn = str(v)
        if (v := sheet.get(row, c["redg"])) is not None:
            flow.red_grammer_imds = str(v)
        if (v := sheet.get(row, c["remark"])) is not None:
            flow.remark = str(v)

        touched.add((norm, imds_main))
        stats["ok"] += 1

    # is_latest 重算:同 (module_no_norm, imds_main) 内版本最大者为最新
    # (SessionLocal autoflush=False,先 flush 让本批新行可见)
    db.flush()
    for norm, main in touched:
        flows = db.execute(
            select(ImdsFlow).where(
                ImdsFlow.module_no_norm == norm, ImdsFlow.imds_main == main
            )
        ).scalars().all()
        latest = max(flows, key=lambda f: imds_version_sort_key(f.imds_version))
        for flow in flows:
            flow.is_latest = flow.id == latest.id
    return stats


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def run_import(
    db: Session,
    file_bytes: bytes,
    filename: str,
    *,
    source: str = "web",
    uploaded_by: str = "",
) -> dict:
    """导入一个 Excel 文件。web 上传按钮与邮件轮询共用;返回批次摘要 dict。

    邮件通道:轮询命中 Excel 附件(特征识别:文件名含 IMDS/BSMV/跟踪表等)
    后直接调用 run_import(db, bytes, filename, source="email")。
    """
    rep = _Report()
    wb = load_workbook(BytesIO(file_bytes), data_only=True, read_only=True)

    master_project = _get_project(db, *DEFAULT_MASTER_PROJECT)
    _seed_default_status_map(db)
    master_p_id = master_project.id
    summary: dict[str, dict[str, int]] = {}
    seen: set[str] = set()

    # 处理顺序:主数据 → BOM → 端子线径 → 流水(保证关联键先建)
    fixed = ("基础信息", "BOM", "端子线径")
    order = list(fixed) + [s for s in wb.sheetnames if s not in fixed]
    for name in order:
        if name not in wb.sheetnames:
            continue
        seen.add(name)
        sheet = _Sheet(wb[name])
        if name == "基础信息":
            summary[name] = _import_master(db, sheet, rep, master_p_id)
        elif name == "BOM":
            summary[name] = _import_bom(db, sheet, rep, master_p_id)
        elif name == "端子线径":
            summary[name] = _import_terminal_specs(db, sheet, rep)
        elif name in FLOW_SHEET_PROJECTS:
            summary[name] = _import_flows(db, name, sheet, rep, _status_mapping(db))
        # 其余 sheet 忽略(CAMDS 遗留等已有专属映射;未知 sheet 不猜)

    db.flush()
    batch = ImportBatch(
        filename=filename[:255],
        sheet_name=",".join(sorted(seen))[:64],
        project_code="multi",
        status="confirmed",
        total_rows=sum(s.get("ok", 0) + s.get("error", 0) for s in summary.values()),
        ok_rows=sum(s.get("ok", 0) for s in summary.values()),
        warn_rows=len(rep.warnings),
        error_rows=sum(s.get("error", 0) for s in summary.values()),
        report_json=json.dumps(
            {
                "source": source,
                "uploaded_by": uploaded_by,
                "sheets": summary,
                "rules": rep.rules,
                "warnings": rep.warnings,
                "errors": rep.errors,
            },
            ensure_ascii=False,
        ),
        confirmed_at=datetime.now().isoformat(timespec="seconds"),
    )
    db.add(batch)
    db.commit()

    return {
        "batch_id": batch.id,
        "filename": filename,
        "sheets": summary,
        "rules": rep.rules,
        "warnings": rep.warnings,
        "errors": rep.errors,
        "ok_rows": batch.ok_rows,
        "warn_rows": batch.warn_rows,
        "error_rows": batch.error_rows,
    }
