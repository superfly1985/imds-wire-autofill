"""回执/告警邮件渲染:概要卡+表格+固定色彩语义,纯文本兜底。移植自 70.Config_Search_Ref。

色彩:成功绿 #1a7f37;失败红 #c0392b(行底 #fdecea);忽略/跳过灰 #888。
布局:table + 全内联 CSS,不依赖外部样式/图片/脚本,QQ 邮箱/Outlook 兼容。
品牌:IMDS Portal。
"""

from dataclasses import dataclass

_GREEN = "#1a7f37"
_RED = "#c0392b"
_RED_BG = "#fdecea"
_GRAY = "#888888"
_BRAND = "IMDS Portal"
_WRAP = (
    'style="font-family:\'Segoe UI\',Arial,微软雅黑,sans-serif;'
    'max-width:720px;margin:0 auto;color:#222;font-size:14px;line-height:1.5"'
)
_TH = 'align="left" style="padding:6px 10px;border-bottom:2px solid #ddd"'
_TD = 'style="padding:6px 10px;border-bottom:1px solid #eee"'


@dataclass
class RenderRow:
    name: str
    type_label: str
    ok: bool
    ignored: bool
    inserted: int
    updated: int
    error: str


def _card(total: int, ok: int, failed: int, ignored: int, extra: str = "") -> str:
    fail_style = f"color:{_RED};" if failed else ""
    extra_html = f'&nbsp;&nbsp;<span style="color:{_GRAY}">{extra}</span>' if extra else ""
    return (
        '<table cellpadding="0" cellspacing="0" style="width:100%;margin:0 0 14px"><tr>'
        '<td style="background:#f4f6f8;border-radius:8px;padding:14px 18px;font-size:15px">'
        f'总文件 <b style="font-size:22px">{total}</b>&nbsp;&nbsp;'
        f'成功 <b style="font-size:22px;color:{_GREEN}">{ok}</b>&nbsp;&nbsp;'
        f'失败 <b style="font-size:22px;{fail_style}">{failed}</b>&nbsp;&nbsp;'
        f'忽略/重复 <b style="font-size:22px;color:{_GRAY}">{ignored}</b>'
        f"{extra_html}"
        "</td></tr></table>"
    )


def _table(rows: list[RenderRow]) -> str:
    head = (
        "<tr>"
        f'<th {_TH}>附件</th><th {_TH}>类型</th><th {_TH}>结果</th>'
        f'<th {_TH}>入库/更新</th><th {_TH}>失败原因</th>'
        "</tr>"
    )
    body = []
    for r in rows:
        if r.ignored:
            color, bg, result = _GRAY, "transparent", "忽略"
        elif r.ok:
            color, bg, result = _GREEN, "transparent", "成功"
        else:
            color, bg, result = _RED, _RED_BG, "失败"
        counts = f"<b>{r.inserted}</b> / {r.updated}" if r.ok and not r.ignored else "—"
        body.append(
            f'<tr style="background:{bg}">'
            f"<td {_TD}><b>{r.name}</b></td>"
            f"<td {_TD}>{r.type_label}</td>"
            f'<td {_TD} style="padding:6px 10px;border-bottom:1px solid #eee;'
            f'color:{color};font-weight:600">{result}</td>'
            f"<td {_TD}>{counts}</td>"
            f'<td {_TD} style="padding:6px 10px;border-bottom:1px solid #eee;color:{_RED}">'
            f"{r.error}</td></tr>"
        )
    return (
        '<table cellpadding="0" cellspacing="0" '
        'style="width:100%;border-collapse:collapse;font-size:13px">'
        + head
        + "".join(body)
        + "</table>"
    )


def _html_wrap(title: str, inner: str) -> str:
    return (
        '<!doctype html><html><body style="margin:0;padding:16px;background:#fff">'
        f"<div {_WRAP}><h2 style=\"margin:0 0 12px;font-size:18px\">{title}</h2>"
        f"{inner}"
        f'<p style="color:{_GRAY};font-size:12px;margin-top:16px">'
        f"本邮件由 {_BRAND} 系统自动发送,请勿直接回复。</p>"
        "</div></body></html>"
    )


def render_summary(host_label: str, duration_s: float, rows: list[RenderRow]) -> tuple[str, str]:
    total = len(rows)
    failed = sum(1 for r in rows if not r.ok and not r.ignored)
    ignored = sum(1 for r in rows if r.ignored)
    ok = total - failed - ignored
    card = _card(total, ok, failed, ignored, extra=f"耗时 {duration_s:.1f}s · {host_label}")
    html = _html_wrap(f"[{_BRAND}] 处理结果汇总({total} 个附件)", card + _table(rows))
    lines = [f"总文件 {total} / 成功 {ok} / 失败 {failed} / 忽略 {ignored}(耗时 {duration_s:.1f}s)"]
    lines += [
        f"- {r.name} [{r.type_label}] "
        + ("忽略" if r.ignored else "成功" if r.ok else f"失败:{r.error}")
        for r in rows
    ]
    return html, "\n".join(lines)


def render_alert(host_label: str, title: str, detail: str) -> tuple[str, str]:
    inner = (
        f'<div style="background:{_RED_BG};border-left:4px solid {_RED};'
        f'padding:12px 16px;margin-bottom:12px"><b>{title}</b></div>'
        f'<pre style="white-space:pre-wrap;font-size:13px;color:{_RED};margin:0">{detail}</pre>'
    )
    return _html_wrap(f"[{_BRAND}] {title}({host_label})", inner), f"{title}\n{detail}"
