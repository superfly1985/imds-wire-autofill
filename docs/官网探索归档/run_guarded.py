# -*- coding: utf-8 -*-
"""run_guarded.py —— 带「状态守卫 + 回退点 + 可重执行」的按长度零件流程

设计原则（针对 16:00 那次把根节点改错的事故）：
  1. 每一步都先探测状态、再动作、再验证「结构性后果」，任一不符就判失败；
  2. 判据只看结构（行数 / aria-level / 服务端字段），不看"名字像不像"；
  3. 每个会产生副作用的步骤都有 checkpoint，失败时按 checkpoint 回滚，然后重试；
  4. 回滚失败 = 立刻停手，绝不保存；
  5. 所有坐标/句柄现算，不缓存。

用法：
  python run_guarded.py --part N0370967 --imds 561005261 --len 0.92
  python run_guarded.py ... --dry    # 只跑到开引用弹窗前就停（探路用）
"""
import argparse
import json
import random
import re
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"
# 引用行（L3）在树里的文本形如 `0.0gFLRY0.35A/T105(4.3g/m)`；
# 未填重量时统一是 `0.0g` 开头，所以用它当「引用行标记」，不要写死 FLRY
# （胶带的引用行是 PVC-Tape 之类，写死 FLRY 会找不到子节点）。
REF_TAG = "0.0g"
NAME_SUFFIX = "Wire"      # 导线 Wire / 胶带 Tape，由 CLI --suffix 覆盖
T0 = time.time()
LOG = []


def log(*a):
    print(f"[{time.time()-T0:6.1f}s]", *a, flush=True)


def rec(level, step, **kw):
    e = {"t": round(time.time() - T0, 2), "lv": level, "step": step, **kw}
    LOG.append(e)
    if level != "info":
        print(f"    {level.upper()} {step}: {json.dumps(kw, ensure_ascii=False)[:160]}", flush=True)
    hud_update(level, step, kw)
    ctl_check(step)          # 用户交互点：⏸ 挂起 / ⏹ 停止（每条日志即一个步骤边界）


# ---------------- 屏幕 HUD（2026-11-30 用户要求：让用户看到 AI 在干什么） ----------------
# 浏览器右上角悬浮状态条：attach 时注入，每个 rec() 更新。pointer-events:none
# 鼠标事件全穿透，不挡 ADF 任何点击；纯 UI 层，不碰业务 DOM。

PAGE_REF = [None]        # install_watch 时记录当前 page
HUD_LAST = {"step": "", "t": 0.0}

HUD_CSS = ("position:fixed;top:8px;right:8px;z-index:2147483647;pointer-events:none;"
           "background:rgba(20,20,20,.85);color:#fff;font:12px/1.6 Consolas,monospace;"
           "padding:8px 12px;border-radius:8px;max-width:360px;"
           "box-shadow:0 2px 10px rgba(0,0,0,.45);white-space:pre-wrap;")


def hud_update(level, step, kw):
    """把当前步骤打到右上角悬浮条 + 标签页标题。同一步骤 0.3s 内节流；
    任何异常都吞掉（HUD 是装饰，绝不能影响主流程）。"""
    page = PAGE_REF[0]
    if page is None:
        return
    now = time.time()
    if step == HUD_LAST["step"] and now - HUD_LAST["t"] < 0.3:
        return
    HUD_LAST["step"], HUD_LAST["t"] = step, now
    color = {"fail": "#ff8787", "warn": "#ffd43b"}.get(level, "#8ce99a")
    detail = json.dumps(kw, ensure_ascii=False)[:110] if kw else ""
    try:
        page.evaluate("""([step, detail, color, elapsed]) => {
            let d = document.getElementById('__ai_hud');
            if (!d) { d = document.createElement('div');
                d.id = '__ai_hud'; d.style.cssText = %s;
                document.body.appendChild(d); }
            d.innerHTML = '';
            const t = document.createElement('div');
            t.style.cssText = 'font-weight:bold;font-size:13px;color:#fff;';
            t.textContent = '▶ ' + step;
            const s = document.createElement('div');
            s.style.cssText = 'font-size:11px;color:' + color + ';';
            s.textContent = detail || ('已运行 ' + elapsed + 's');
            d.appendChild(t); d.appendChild(s);
            document.title = '▶' + step;
        }""" % HUD_CSS, [step, detail, color, round(now - T0, 1)])
    except Exception:
        pass


def hud_say(text, color="#74c0fc"):
    """步骤外的一句话状态（attach/退出/等待人工等）。"""
    page = PAGE_REF[0]
    if page is None:
        return
    try:
        page.evaluate("""([text, color, css]) => {
            let d = document.getElementById('__ai_hud');
            if (!d) { d = document.createElement('div');
                d.id = '__ai_hud'; d.style.cssText = css;
                document.body.appendChild(d); }
            d.innerHTML = '';
            const s = document.createElement('div');
            s.style.cssText = 'font-size:12px;color:' + color + ';';
            s.textContent = text;
            d.appendChild(s);
        }""", [text, color, HUD_CSS])
    except Exception:
        pass


# ---------------- 用户交互通道（⏸暂停 / ⏹停止，不需要经过 agent） ----------------
# 页面侧：HUD 下方一条按钮栏（可点击），点击改写 window.__ai_ctl。
# 脚本侧：rec() 步骤边界调 ctl_check() 轮询——暂停就挂起，停止就抛 UserAbort。
# 通信介质就是页面自己的 DOM，零基础设施。

class UserAbort(Exception):
    """用户点了 ⏹ 停止。现场保持原样（可能有未保存修改），由人工复核。"""
    pass


CTLBAR_JS = """() => {
    if (document.getElementById('__ai_ctlbar')) return;
    const bar = document.createElement('div');
    bar.id = '__ai_ctlbar';
    bar.style.cssText = ("position:fixed;top:64px;right:8px;z-index:2147483647;"
        + "display:flex;gap:6px;");
    const mk = (id, label) => {
        const btn = document.createElement('button');
        btn.id = id; btn.textContent = label;
        btn.style.cssText = ("pointer-events:auto;background:rgba(30,30,30,.9);color:#fff;"
            + "border:1px solid #555;border-radius:6px;padding:4px 10px;"
            + "font:12px Consolas,monospace;cursor:pointer;");
        return btn;
    };
    const p = mk('__ai_btn_pause', '⏸ 暂停');
    const s = mk('__ai_btn_stop', '⏹ 停止');
    window.__ai_ctl = window.__ai_ctl || {pause: false, stop: false};
    const render = () => {
        p.textContent = window.__ai_ctl.pause ? '⏵ 继续' : '⏸ 暂停';
        p.style.borderColor = window.__ai_ctl.pause ? '#69db7c' : '#555';
    };
    p.onclick = () => { window.__ai_ctl.pause = !window.__ai_ctl.pause; render(); };
    s.onclick = () => { window.__ai_ctl.stop = true; s.textContent = '⏹ 已请求停止'; };
    bar.appendChild(p); bar.appendChild(s); render();
    document.body.appendChild(bar);
}"""


def ctl_poll(page):
    try:
        return page.evaluate("() => window.__ai_ctl || {pause:false, stop:false}")
    except Exception:
        return {"pause": False, "stop": False}


def ctl_check(step=""):
    """步骤边界调用（rec 里）：⏹ 停止 → UserAbort；⏸ 暂停 → 挂起直到 ⏵ 继续。
    注意：暂停过久 ADF 视图会失效，恢复后的第一次提交可能甩 error——暂停要短。"""
    page = PAGE_REF[0]
    if page is None:
        return
    c = ctl_poll(page)
    if c.get("stop"):
        raise UserAbort("用户点了 ⏹ 停止")
    if not c.get("pause"):
        return
    hud_say("⏸ 已暂停——点「⏵ 继续」恢复，点「⏹ 停止」终止（暂停过久视图可能失效）", "#ffd43b")
    while True:
        time.sleep(0.3)
        c = ctl_poll(page)
        if c.get("stop"):
            raise UserAbort("暂停中点了 ⏹ 停止")
        if not c.get("pause"):
            hud_say("⏵ 已继续", "#69db7c")
            return


# ---------------- 计时埋点 ----------------
# 目的：回答「时间花在哪」——每步净耗时、其中轮询等待、固定 sleep、CDP 探测次数。

TICK = []            # [(步骤名, 绝对秒)]
CUR = {"m": "-"}     # 当前归属步骤（等待/睡眠/探测都记到它头上）
LAST_ACT = [time.time()]      # 最后一次真正碰页面的时刻（state 会刷新）


def idle_sec():
    return round(time.time() - LAST_ACT[0], 1)
WAIT = {}            # 步骤 -> 轮询累计秒
WAITN = {}           # 步骤 -> 轮询次数
SLEEP = {}           # 步骤 -> 固定 sleep 累计秒
STN = {}             # 步骤 -> DOM 探测（state/rows_ext）次数
NET = {"pending": {}, "last": time.time(), "start": time.time()}   # 在飞请求(id->起始) / 最后完成 / 最后发出
NAV = []             # 导航与整页加载事件（验证「保存是否触发全屏刷新」）
SETTLE = {}          # 步骤 -> settle 累计秒与次数
REQ_TYPES = ("xhr", "fetch", "document")
STALE_REQ = 6.0      # 超过 6s 还没结束的请求按「常驻连接」忽略（ADF 有心跳）


def install_watch(page):
    """挂网络/导航探针：判断「页面是否静止」必须靠真实请求，而不是猜 sleep。"""
    def on_req(r):
        try:
            if r.resource_type in REQ_TYPES:
                NET["pending"][id(r)] = time.time()
                NET["start"] = time.time()
        except Exception:
            pass

    def on_done(r):
        try:
            if NET["pending"].pop(id(r), None) is not None:
                NET["last"] = time.time()
        except Exception:
            pass

    def on_nav(f):
        if f != page.main_frame:
            return
        NAV.append({"t": round(time.time() - T0, 2), "kind": "nav", "url": f.url[-32:]})
        if "/error" in f.url:
            # 掉错误页时把页面正文抓下来：ADF 的错误页通常带一行「系统故障」+ 错误编号/原因，
            # 这是判断「视图过期」还是「服务端真报错」的唯一线索。
            try:
                txt = page.evaluate("""() => { const t = document.body ? document.body.innerText : '';
                    return (t || '').replace(/[ \t]+/g, ' ').slice(0, 400); }""")
                NAV[-1]["err"] = (txt or "").replace("\n", " | ")[:260]
            except Exception:
                pass

    try:
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])   # 粘贴方案需要
    except Exception:
        pass
    page.on("request", on_req)
    page.on("requestfinished", on_done)
    page.on("requestfailed", on_done)
    page.on("framenavigated", on_nav)
    page.on("load", lambda *_: NAV.append({"t": round(time.time() - T0, 2), "kind": "load"}))
    # 屏幕 HUD + 交互按钮栏：attach 即注入（用户随时能看到 AI 在哪一步、随时可干预）
    PAGE_REF[0] = page
    HUD_LAST["step"], HUD_LAST["t"] = "", 0.0
    try:
        page.evaluate(CTLBAR_JS)
        hud_say("AI 已接管 · 等待动作指令（可 ⏸ 暂停 / ⏹ 停止）")
    except Exception:
        pass


def _live(limit=STALE_REQ):
    """真正在飞的请求数（排除 ADF 常驻心跳那种永不返回的）。"""
    now = time.time()
    for k in [k for k, t in NET["pending"].items() if now - t >= limit]:
        NET["pending"].pop(k, None)
    return len(NET["pending"])


def _live_since(t0):
    """只数「t0 之后才发出」的在飞请求——即本次动作自己引起的那些。
    ADF 有常驻心跳/长连接，用 _live() 会把它们算进来，
    于是一个根本不发 PPR 的字段也要干等 1.5s 等心跳自然过期（实测 1.53s）。"""
    now = time.time()
    return len([k for k, ts in NET["pending"].items() if ts >= t0 and now - ts < STALE_REQ])



def _sig(page):
    """页面签名：结构+关键字段，用来判「渲染是否还在变」。"""
    return page.evaluate("""() => {
        const tree = document.getElementById('pt1:dcIngr:trStruc');
        const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
        const rows = tree ? [...tree.querySelectorAll('tr[role="treeitem"]')] : [];
        const sel = tree ? tree.querySelector('tr.p_AFSelected') : null;
        return [rows.length,
                rows.length ? (rows[rows.length-1].innerText||'').trim().slice(0,24) : '',
                sel ? (sel.innerText||'').trim().slice(0,24) : '',
                g('pt1:dcIngr:dcDtail:itDescription::content'),
                g('pt1:dcIngr:dcDtail:itPartItemNo::content'),
                g('pt1:dcIngr:dcDtail:insQuantity::content'),
                g('pt1:dcIngr:dcDtail:itWeight::content')].join('|');
    }""")


def settle(page, quiet=0.4, timeout=20.0):
    """等页面静止：DOM 签名连续 3 次一致（约 0.6s）即认为稳定。
    刷新/PPR/整视图重渲染期间读到的字段可能是中间态（input 短暂为空），读之前必须先 settle。
    注意：不能用网络在飞/最后完成时刻当判据——ADF 心跳会一直刷它，每次都等满超时（实测单次 3.6s）。"""
    k = CUR["m"]
    a = SETTLE.setdefault(k, [0.0, 0])
    t = time.time()
    try:
        stable, last = 0, None
        while time.time() - t < timeout:
            s = _sig(page)
            stable = stable + 1 if s == last else 0
            last = s
            if stable >= 2:                      # 连续三次相同
                return round(time.time() - t, 2)
            time.sleep(0.2)
        rec("warn", "settle", msg="页面迟迟没静止", live=_live(), cur=k)
        return None
    finally:
        d = time.time() - t
        a[0] = round(a[0] + d, 2)
        a[1] += 1
        WAIT[k] = round(WAIT.get(k, 0.0) + d, 2)
        WAITN[k] = WAITN.get(k, 0) + 1


def slp(s):
    k = CUR["m"]
    SLEEP[k] = round(SLEEP.get(k, 0.0) + s, 2)
    time.sleep(s)


def mark(name):
    """步骤分界：记录上一段的净耗时并切换归属。"""
    now = time.time() - T0
    prev = TICK[-1][1] if TICK else 0.0
    TICK.append((name, now))
    CUR["m"] = name
    rec("info", f"⏱{name}", take=round(now - prev, 2), at=round(now, 2))


def report_timing():
    lines = ["", "=" * 68,
             f"{'步骤':<16}{'净耗时':>8}{'轮询等待':>10}{'固定sleep':>11}{'探测次数':>9}"]
    lines.append("-" * 68)
    for i, (name, t) in enumerate(TICK):
        nxt = TICK[i + 1][1] if i + 1 < len(TICK) else t
        d = nxt - t                       # 该标记「之后」那一段的耗时
        lines.append(f"{name:<16}{d:>7.2f}s{WAIT.get(name,0):>9.2f}s"
                     f"{SLEEP.get(name,0):>10.2f}s{STN.get(name,0):>9}")
    lines.append("-" * 68)
    tot = TICK[-1][1] if TICK else 0.0
    lines.append(f"{'合计':<16}{tot:>7.2f}s{sum(WAIT.values()):>9.2f}s"
                 f"{sum(SLEEP.values()):>10.2f}s{sum(STN.values()):>9}")
    slow = sorted(((TICK[i + 1][1] - TICK[i][1], TICK[i][0])
                   for i in range(len(TICK) - 1)), reverse=True)[:3]
    lines.append("最慢三步：" + " / ".join(f"{n} {d:.2f}s" for d, n in slow))
    st_n = sum(v[1] for v in SETTLE.values())
    st_s = round(sum(v[0] for v in SETTLE.values()), 2)
    lines.append(f"settle（等页面静止）：{st_n} 次 / {st_s}s"
                 f"　轮询：{sum(WAITN.values())} 次　导航事件：{len(NAV)}")
    if NAV:
        lines.append("导航/整页加载：" + "，".join(
            f"{e['t']}s {e['kind']}" + (f"({e.get('url','')})" if e.get("url") else "")
            for e in NAV[-6:]))
    txt = "\n".join(lines)
    print(txt, flush=True)
    rec("info", "计时表", table=txt)
    return txt


class Guard(Exception):
    pass


def guard(cond, step, msg, **snap):
    if not cond:
        rec("fail", step, msg=msg, **snap)
        raise Guard(f"{step}: {msg}")


def wait_until(fn, timeout=20.0, interval=0.3):
    k = CUR["m"]
    t = time.time()
    try:
        while time.time() - t < timeout:
            try:
                v = fn()
            except Exception:
                v = None
            if v:
                return v
            time.sleep(interval)
        return None
    finally:
        d = time.time() - t
        WAIT[k] = round(WAIT.get(k, 0.0) + d, 2)
        WAITN[k] = WAITN.get(k, 0) + 1


# ---------------- 状态探测（唯一权威） ----------------

def state(page):
    STN[CUR["m"]] = STN.get(CUR["m"], 0) + 1
    LAST_ACT[0] = time.time()
    return page.evaluate("""() => {
        const tree = document.getElementById('pt1:dcIngr:trStruc');
        const selTab = (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||'';
        const sel = tree ? tree.querySelector('tr.p_AFSelected') : null;
        const g = id => { const e = document.getElementById(id); return e ? e.value : null; };
        return {
          url: location.href.slice(-40), login: location.href.includes('faces/login'),
          editor: !!tree, tab: selTab.trim(), dirty: selTab.includes('*'),
          rows: tree ? tree.querySelectorAll('tr[role="treeitem"]').length : 0,
          sel: sel ? (sel.innerText||'').trim().replace(/\\s+/g,' ') : null,
          selLevel: sel ? +(sel.getAttribute('aria-level')||0) : 0,
          name: g('pt1:dcIngr:dcDtail:itDescription::content'),
          part: g('pt1:dcIngr:dcDtail:itPartItemNo::content'),
          qty:  g('pt1:dcIngr:dcDtail:insQuantity::content'),
          weight: g('pt1:dcIngr:dcDtail:itWeight::content')
        }; }""")


def guard_page(page, step):
    """第 0 层守卫：我在哪、页面是否可用。"""
    confirm_now(page, "是", step + "_确认")      # 「想保存修改吗」拦路时先点掉，否则后面全是无效操作
    kill_glass(page, step + "_页面")
    s = state(page)
    guard(not s["login"], step, "掉到登录页", url=s["url"])
    guard("mdsystem" in page.url, step, "不在 IMDS 站点", url=s["url"])
    guard(s["editor"], step, "不在成分编辑器（找不到结构树）", tab=s["tab"])
    guard(s["tab"].startswith("成分"), step, "当前不在『成分』页签", tab=s["tab"])
    guard(s["rows"] > 0, step, "结构树为空", rows=s["rows"])
    return s


ROWS_SEL = '[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]'


def tree_bounds(page):
    """树面板的可见区域——超出这个范围的坐标一律不许点。"""
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return null; const b = t.getBoundingClientRect();
        return {top: b.top, bottom: b.bottom, left: b.left, right: b.right}; }""")


def rows_ext(page):
    """全量枚举树里所有行（DOM 层，不受屏幕/滚动限制）。
    vis=False 表示这一行当前在面板外或未渲染——能读，但不能直接点。"""
    STN[CUR["m"]] = STN.get(CUR["m"], 0) + 1
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return [];
        const pb = t.getBoundingClientRect();
        return [...t.querySelectorAll('tr[role="treeitem"]')].map((tr, i) => {
            const b = tr.getBoundingClientRect();
            return {idx: i, level: +(tr.getAttribute('aria-level')||0),
                    sel: tr.classList.contains('p_AFSelected'),
                    text: (tr.innerText||'').trim().replace(/\\s+/g,' '),
                    x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height),
                    vis: b.height >= 8 && b.top >= pb.top - 1 && b.bottom <= pb.bottom + 1}; }); }""")


def row_handle(page, idx):
    hs = page.query_selector_all(ROWS_SEL)
    return hs[idx] if 0 <= idx < len(hs) else None


def click_row_safe(page, r, step="点行", x_off=130):
    """点一行之前必须：①按文本复核位置 ②滚进可视区 ③行在面板内 ④该坐标确实命中这一行。
    零件多的时候（行数超过面板容量）只靠坐标盲点会点到别的节点——这里把四种情况都挡住。"""
    kill_glass(page, step)
    cur = [x for x in rows_ext(page) if x["idx"] == r["idx"]]
    if not cur or cur[0]["text"] != r["text"] or cur[0]["level"] != r["level"]:
        again = [x for x in rows_ext(page) if x["text"] == r["text"] and x["level"] == r["level"]]
        guard(again, step, "行位置变了，按文本也找不到", text=r["text"][:24])
        rec("warn", step, msg="索引漂移，已按文本重定位", old=r["idx"], new=again[0]["idx"])
        r = again[0]
    # 行可能「还没渲染」：上一个字段的 PPR 迟到时，树正在整块重渲染，
    # 这一刻 bounding_box() 返回 None（实测 N0370088 在 S8 一进来就撞上）。
    # 所以这里不能一次判死，要重取句柄 + 重新滚动，最多等 ~2s。
    h = None
    bx = None
    for _try in range(10):
        cur = [x for x in rows_ext(page) if x["text"] == r["text"] and x["level"] == r["level"]]
        if cur and cur[0]["idx"] != r["idx"]:
            r = cur[0]
        h = row_handle(page, r["idx"])
        if h:
            try:
                page.evaluate("""(idx) => { const rows = [...document.querySelectorAll('[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]')];
                    const tr = rows[idx]; if (tr) tr.scrollIntoView({block: 'center'}); }""", r["idx"])
            except Exception:
                pass
            bx = h.bounding_box()
            if bx and bx["height"] >= 8:
                break
            slp(0.12)
        else:
            slp(0.2)
    guard(h, step, f"取不到行句柄 idx={r['idx']}")
    guard(bx, step, "行没有几何信息（未渲染）", idx=r["idx"], text=r["text"][:20])
    slp(0.15)
    pb = tree_bounds(page)
    guard(pb, step, "找不到树面板")
    guard(bx["height"] >= 8, step, "行高度异常", h=round(bx["height"], 1))
    guard(bx["y"] >= pb["top"] - 1 and bx["y"] + bx["height"] <= pb["bottom"] + 1,
          step, "目标行不在可视区，拒绝盲点", y=round(bx["y"]),
          panel=[round(pb["top"]), round(pb["bottom"])], text=r["text"][:24])
    # 在行的可见部分内扫候选点：竖扫 y、横试几个 x，取第一个真正命中本行的坐标
    top = max(bx["y"], pb["top"]) + 3
    bot = min(bx["y"] + bx["height"], pb["bottom"]) - 3
    ys = []
    y = top
    while y <= bot:
        ys.append(y)
        y += 3
    for x in (bx["x"] + x_off, bx["x"] + 60, bx["x"] + 200, bx["x"] + 320):
        for yy in ys:
            hit = page.evaluate("""([x, y, idx]) => {
                const rows = [...document.querySelectorAll('[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]')];
                const el = document.elementFromPoint(x, y);
                const tr = el && el.closest && el.closest('tr[role="treeitem"]');
                return rows.indexOf(tr) === idx; }""", [x, yy, r["idx"]])
            if hit:
                page.mouse.click(x, yy)
                return True
    # 行贴在面板边缘、或被残留 tooltip/弹层盖住时，整行都没有可命中点。
    # 以前这里直接 h.click(force=True) —— force 只是跳过可达性检查，事件仍打在遮挡物上，
    # 行根本没被选中，后面的黄球点击就白费（N0370935 的白等 9 秒就是这个）。
    # 改用 JS 直接点这一行的首个单元格：ADF 的行选中监听挂在行/单元格上，合成事件一样触发。
    blocker = page.evaluate("""([x, y]) => { const el = document.elementFromPoint(x, y);
        if (!el) return null; return {tag: el.tagName, id: el.id || '', cls: (el.className || '').toString().slice(0, 50)}; }""",
                            [bx["x"] + x_off, max(bx["y"], pb["top"]) + 6])
    try:
        page.evaluate("""(idx) => { const rows = [...document.querySelectorAll('[id="pt1:dcIngr:trStruc"] tr[role="treeitem"]')];
            const tr = rows[idx]; if (!tr) return; const td = tr.querySelector('td'); (td || tr).click(); }""", r["idx"])
        rec("warn", step, msg="坐标点全被遮挡，改用 JS 点单元格",
            box=[round(bx["x"]), round(bx["y"]), round(bx["width"]), round(bx["height"])], blocker=blocker)
    except Exception as e:
        try:
            h.click(force=True)
            rec("warn", step, msg="JS 点也失败，退回元素级点击", err=str(e)[:50])
        except Exception as e2:
            guard(False, step, "整行都找不到可命中点（被遮挡）",
                  box=[round(bx["x"]), round(bx["y"]), round(bx["width"]), round(bx["height"])],
                  blocker=blocker, err=str(e2)[:60], text=r["text"][:24])
    # 点完必须真的选中（否则后面所有基于「当前行」的操作都会作用在上一个节点上）
    if not wait_until(lambda: (lambda c: bool(c and c[0]["sel"]))(
            [x for x in rows_ext(page) if x["idx"] == r["idx"]]), 3, 0.15):
        rec("warn", step, msg="点完仍未选中，重试一次坐标点击", blocker=blocker)
        try:
            h.click(force=True)
        except Exception:
            pass
    return True


def row_of(page, kw, excl=None, level=None):
    for _ in range(12):
        rs = rows_ext(page)
        for r in rs:
            if kw in r["text"] and (not excl or excl not in r["text"]) and (level is None or r["level"] == level):
                return r
        slp(0.4)
    return None


def click_row(page, kw, excl=None, level=None):
    r = row_of(page, kw, excl, level)
    if not r:
        return False
    return click_row_safe(page, r, "click_row")


def select_node(page, kw, excl=None, level=None, expect_name=None, expect_part=None, step="选中"):
    """选中节点，并且必须等到『详情面板』（服务端渲染结果）与该节点一致。
    原因：ADF 客户端高亮是立即的，服务端 currentRow 却是异步的；
    只验 DOM 选中会导致后续命令作用在上一个节点上（16:26 就是这样把引用挂到根下的）。"""
    for attempt in range(4):
        # 上一个字段的 PPR 可能还在收尾：此刻点行会点进「正在重渲染」的树里，
        # 客户端高亮了、服务端 currentRow 却没切（实测白等 8s 才重试）。
        settle(page, 0.15, 6)
        r = row_of(page, kw, excl, level)
        guard(r, step, f"找不到目标行 {kw}")
        click_row_safe(page, r, step + "_点行")

        def synced():
            st = state(page)
            if not st["sel"] or kw not in st["sel"]:
                return None
            if level is not None and st["selLevel"] != level:
                return None
            if expect_name is not None and (st["name"] or "") != expect_name:
                return None
            if expect_part is not None and (st["part"] or "") != expect_part:
                return None
            return st

        # 同步通常 0.3~0.8s 就完成；超过 2.6s 基本就是没点上，直接重点比干等 8s 划算
        st = wait_until(synced, 2.6, 0.2)
        if st:
            return st
        cur = state(page)
        rec("warn", step, msg="详情面板未同步，重试点击",
            want=f"{expect_name}/{expect_part}", got=f"{cur['name']}/{cur['part']}")
    guard(False, step, "点行后详情面板一直没同步（服务端 currentRow 未切换）")


def _mark_el(page, eid):
    """给元素打一次性标记，用来判断它是否被 ADF 重载替换掉。"""
    return page.evaluate("""(id) => { const e = document.getElementById(id);
        if (!e) return null; const k = 'k' + Math.random().toString(36).slice(2, 8);
        e.setAttribute('data-rmark', k); return k; }""", eid)


def wait_reload(page, eid, timeout=2.2):
    """等「填完这个字段触发的那次重载」结束。
    判据：元素实例被替换（标记消失）→ 再 settle 到签名稳定。
    这是「第二个字段被吃掉」的根因：重载期间打进去的字会丢，必须等它结束再填下一个。
    timeout 不能大：不触发重载时（比如值没变化）元素不会被替换，等太久就是纯浪费。"""
    def replaced():
        return page.evaluate("""(id) => { const e = document.getElementById(id);
            return !e || !e.getAttribute('data-rmark'); }""", eid)
    hit = wait_until(replaced, timeout, 0.1)
    settle(page, 0.3, 10)
    return bool(hit)


def _same(a, b):
    """值比较：字符串相等，或数值相等（ADF 会重排格式，如 17.622 / 17.6220 / 17.62）。"""
    a = (a or "").strip()
    b = (b or "").strip()
    if a == b:
        return True
    try:
        return abs(float(a) - float(b)) < 1e-6
    except Exception:
        return False


def switch_wait(page, what, fn, timeout=20.0, interval=0.25, step="切换"):
    """页面/弹窗切换的统一等待，并单独记下「这次切换等了多久」。

    为什么单独统计：切换点（进查找页、开引用弹窗、应用后弹窗关闭、保存后重渲染）
    是最容易两头出错的地方——等太短后面的操作全打在旧页面上（N0370935 的连环失败），
    等太长则每件无谓多花几秒。有了 take 这一列，调参就不用靠猜。"""
    t = time.time()
    ok = wait_until(fn, timeout, interval)
    rec("info", step, msg=f"切换:{what}", ok=bool(ok), take=round(time.time() - t, 2))
    return ok


DOM_WATCH_JS = """() => {
    if (window.__afm) return true;
    window.__afm = {n: 0, t: performance.now()};
    const tick = () => { window.__afm.n++; window.__afm.t = performance.now(); };
    new MutationObserver(tick).observe(document.documentElement,
        {childList: true, subtree: true, attributes: true, characterData: true});
    return true; }"""


def wait_dom_quiet(page, quiet=0.16, minimum=0.15, timeout=1.8):
    """等这次 PPR 引起的 DOM 重渲染真正停下来（MutationObserver，事件驱动）。

    为什么不再等网络：这个站点的 ADF PPR 请求**发出去之后一直不结束**——
    实测 Tab 之后 pending=1 持续 4 秒以上、requestfinished 永不触发，
    所以「等 NET['last'] 前进」永远等不到，之前每个字段都白等满 2.5s（6 个字段 = 15s）。
    改看 DOM：每 60ms 读一次「距最后一次 DOM 变更多久」，连续 quiet 且确实发生过变更即算落地。"""
    page.evaluate(DOM_WATCH_JS)
    n0 = page.evaluate("() => window.__afm.n")
    t = time.time()
    while time.time() - t < timeout:
        time.sleep(0.06)
        n, idle = page.evaluate("() => [window.__afm.n, performance.now() - window.__afm.t]")
        if n != n0 and idle >= quiet * 1000:
            return True
    return False


def wait_ppr(page, timeout=2.5, quiet=0.3, arming=0.45, since=None):
    """等这次提交引起的重渲染落地。返回值 True=确实发起了 PPR，False=这个字段没提交。

    判据分两步（2026-11-29 实测后重写）：
      ① arming 秒内看有没有请求**发出去**（NET['start'] 前进）。
         没有 → 字段没 autoSubmit（同值时不发请求），立刻返回，别白等。
         注意基准必须在动作之前取（since），否则这次请求会被基准吃进去，永远看不到「新的」。
      ② 有请求 → 不能等网络完成（ADF 的 PPR 请求永不结束），改等 DOM 静止。"""
    if since is None:
        since = NET["last"]
    t = time.time()
    started = NET["start"] > since
    while not started and time.time() - t < arming:
        time.sleep(0.05)
        started = NET["start"] > since
    if not started:
        return False
    return wait_dom_quiet(page, quiet=0.16, minimum=0.15, timeout=timeout)




def fill_page_field(page, eid, val, step, tries=3):
    """往主页面（不在 iframe 里）的输入框填值：JS 聚焦 → 键盘输入 → 核对。

    为什么不能直接 el.click(force=True)：ADF 首渲染时点完可能又重渲染一次，
    焦点被相邻字段接走，打的字就被拆成两半——实测把 30G971558AB 写成了
    名称=558ABAB / 零件号=30G971558AB，结果查询条件多了一条「名称包含 558AB」，永远查不到。
    这里用 e.focus() 明确指定焦点，值不对就清空重来。"""
    sel = f'[id="{eid}"]'
    for i in range(tries):
        if not page.evaluate("""(id) => { const e = document.getElementById(id);
            if (!e) return false; e.focus(); if (e.select) e.select(); return document.activeElement === e; }""", eid):
            slp(0.25)
            continue
        page.keyboard.press("Control+a")
        if val:
            put_text(page, eid, val, step) or page.keyboard.type(val, delay=30 if i == 0 else 90)
        else:
            page.keyboard.press("Delete")
        since = NET["last"]
        page.keyboard.press("Tab")
        wait_ppr(page, 1.6, 0.2, since=since)
        got = page.evaluate("""(id) => { const e = document.getElementById(id);
            return e ? (e.value || '') : null; }""", eid)
        if got is None:
            slp(0.3); continue
        if got.strip() == val.strip():
            return True
        rec("warn", step, msg=f"第{i+1}次没填对，重填", got=got)
        slp(0.2)
    return False


VALUE_JS = """(id) => { const e = document.getElementById(id); return e ? (e.value || '') : null; }"""


def put_text(page, eid, val, step="fill", fr=None):
    """一次插入（等价于粘贴）往输入框写值，三级降级并逐步核对。

    为什么要用粘贴而不是逐字输入（2026-11-29 实测）：
      · `keyboard.insert_text` 13 个字符 **0.002s**；逐字 60ms/字符要 **1.0s**，快 500 倍；
      · 更重要的是逐字输入有竞态：ADF 在打字途中重渲染输入框，字会丢/串位
        （实测 2.064→.064、11.094→1.0940.0、只收到 "1" → 服务器回算成 1.0），
        粘贴是一次事件，要么整段进去，要么完全没进去，不存在「进了一半」。
    顺序：insertText → 剪贴板+Ctrl+V → （返回 False，由调用方逐字输入兜底）。"""
    doc = fr if fr is not None else page      # 弹窗里的输入框在 iframe 内，读写要走 frame
    try:
        page.keyboard.insert_text(val)
        if _same(doc.evaluate(VALUE_JS, eid), val):
            return "insert"
    except Exception:
        pass
    try:
        page.evaluate("""async (t) => { try { await navigator.clipboard.writeText(t); return 1; }
            catch (e) { return 0; } }""", val)
        doc.evaluate("(id) => { const e = document.getElementById(id); if (e) e.focus(); }", eid)
        page.keyboard.press("Control+V")
        if _same(doc.evaluate(VALUE_JS, eid), val):
            return "paste"
    except Exception:
        pass
    rec("warn", step, msg="插入/粘贴都没生效，退回逐字输入", v=val)
    return False


def fill_committed(page, eid, val, step):
    """填一个字段 → Tab 提交 → 等 PPR 落地 → 复核值还在（数值等价即算过）。
    只有值真的丢了才重填一次；不因为 ADF 重排了格式就重复输入。"""
    el = page.locator(f'[id="{eid}"]').first
    for attempt in (1, 2):
        _t = [time.time()]
        def _lap():
            _t.append(time.time()); return round(_t[-1] - _t[-2], 2)
        clear_glass(page, step)
        # ① 先等元素就绪：上一个字段的 PPR 会整块替换面板里的输入框，此刻它宽 0 或不存在。
        for _f in range(5):
            ready = page.evaluate("""(id) => { const e = document.getElementById(id);
                return !!(e && e.getBoundingClientRect().width >= 5); }""", eid)
            if ready:
                break
            slp(0.12)
        # ② 必须用真实点击来聚焦：ADF 的焦点跟着鼠标事件走，
        #    纯 JS e.focus() 在「引用行」面板上不生效 —— 实测把 2.064 打成了 .064 / 640.064
        #    （字串到别的控件里去了），只能回退计算弹窗，S7 反而慢到 6~7s。
        el = page.locator(f'[id="{eid}"]').first
        el.click(force=True)
        if not page.evaluate("""(id) => { const e = document.getElementById(id);
                return document.activeElement === e; }""", eid):
            page.evaluate("""(id) => { const e = document.getElementById(id);
                if (e) e.focus(); }""", eid)
        # ③ 先清空并核实「真的空了」：引用行 iWeight 初值是占位值 0.0，
        #    不先清空就插入会变成 7520.0 / 1.0940.0 这种混合值。
        for _c in range(3):
            page.keyboard.press("Control+a")
            page.keyboard.press("Delete")
            if (page.evaluate(VALUE_JS, eid) or "") == "":
                break
            slp(0.1)
        # ④ 粘贴写入（insertText → 剪贴板 → 逐字兜底）：一次事件，不会「进一半」
        how = put_text(page, eid, val, step)
        if not how:
            page.keyboard.type(val, delay=60 if attempt == 1 else 130)
            how = "type"
        # ⑤ 提交前先验证「打进去的确实是目标值」：值不对说明字被吃掉/串位，
        #    这时按 Tab 就是把脏值提交给服务器（会看到 .064 / 780.978 这种）。
        typed = page.evaluate(VALUE_JS, eid)
        if typed is not None and not _same(typed, val):
            rec("warn", step, msg="写入校验没通过，清空重来", want=val, typed=typed, how=how)
            page.keyboard.press("Control+a")
            page.keyboard.press("Delete")
            put_text(page, eid, val, step) or page.keyboard.type(val, delay=130)
            typed = page.evaluate(VALUE_JS, eid)
            if typed is not None and not _same(typed, val):
                rec("warn", step, msg="第二次写入仍不对，本轮作废", want=val, typed=typed)
                slp(0.2)
                continue
        since = NET["last"]          # 必须在 Tab 之前取基准，否则这次 PPR 会被基准吃进去
        page.keyboard.press("Tab")
        t_type = _lap()
        has_ppr = wait_ppr(page, 2.5, 0.22, since=since)
        t_ppr = _lap()
        # 无论有没有检测到请求，都做一次「字段签名连续 3 次一致」的确认。
        # 原因：arming 0.45s 会漏判（实测 0940 的 itWeight 请求晚于 0.45s 才发出，
        # 被判成「无 PPR」→ 跳过 settle → 读到服务端回写的 0.0 → 白白重填一遍 2.7s）。
        # 代价只有 ~0.3s，比一次误判划算。
        settle(page, 0.18, 8)
        t_settle = _lap()
        cur = el.input_value()
        if not _same(cur, val) and (cur or "").strip() in ("", "0", "0.0", "0.00", "0.000"):
            # itWeight / insQuantity 这类数值字段，服务端会先回写一个占位值 0.0 再回填真值。
            # 撞上这一瞬间就重填 = 屏幕上出现第二次输入（用户明确不要「克重输两次」）。
            # 所以先等 0.45s 再读一次：值回来了就算成功，还是 0 才真的重填。
            slp(0.45)
            cur2 = el.input_value()
            if _same(cur2, val):
                rec("info", step, msg="占位值 0.0 自行回填，无需重输", got=cur2, first=cur)
                return True
            cur = cur2
        rec("info", step + "_分段", 打字=t_type, 等PPR=t_ppr, 等静止=t_settle,
            PPR=("有" if has_ppr else "无"), 回读=round(time.time() - _t[-1], 2))
        if _same(cur, val):
            rec("info", step, msg="已提交", v=val, got=cur, attempt=attempt)
            return True
        rec("warn", step, msg=f"第{attempt}次没保住值，重填", want=val, got=cur)
    return False


MARK_EID = "pt1:dcIngr:dcDtail:socPartsMarking::content"


def _marking_text(page):
    return page.evaluate("""(id) => { const s = document.getElementById(id);
        return s && s.selectedOptions[0] ? s.selectedOptions[0].text.trim() : ''; }""", MARK_EID)


def set_marking(page, want="不适用", step="S8_标注", tries=3):
    """先选「不适用」并确认这次选择真的落地，再让调用方去填数量/重量。
    用 JS 改 select.value + dispatchEvent('change') 时 ADF 不当它是提交，
    结果标记会跟着「下一个字段的提交」才带上（表现为顺序反了、还要重填一遍）。
    所以这里走原生 select_option（会派发原生 input/change），并等它触发的重载结束。"""
    for i in range(tries):
        if want in (_marking_text(page) or ""):
            return True
        val = page.evaluate("""([id, w]) => { const s = document.getElementById(id);
            const o = [...s.options].find(x => x.text.trim().startsWith(w));
            return o ? o.value : null; }""", [MARK_EID, want])
        guard(val, step, f"下拉里没有『{want}』选项")
        page.locator(f'[id="{MARK_EID}"]').first.select_option(value=val)
        # 实测：这个下拉选完**不发任何请求**（NET/NAV 都不动），它只是前端暂存、保存时才提交，
        # 所以这里没有 PPR 可等——等只会白花 1.2s。
        slp(0.12)
        cur = _marking_text(page) or ""
        rec("info", step, msg=f"第{i+1}次设置", now=cur[:8])
        if want in cur:
            return True
    return want in (_marking_text(page) or "")


def commit_fields(page, kw, name, part, level, step="S3_校验"):
    """填完名称/零件号后做一次「服务端回读」：再点一次该行，确认服务端真的记住了。
    两条铁律（19:0x N0370930 教训）：
      1) ADF 连续两次 partial submit 会互相吞掉，DOM 里 inputValue 正确≠服务端有值；
         点行会回读，值被刷回空就是没提交上。
      2) 点行后详情面板可能还停在「上一次选中」（比如根节点）的旧值上，
         此时照着旧值填字段 = 改错节点（16:00 那次事故的翻版）。
         所以必须先确认树里选中的确实是目标行，才允许往面板里写。"""
    for i in range(3):
        r = row_of(page, kw, REF_TAG, level=level)
        guard(r, step, f"找不到行 {kw}")
        click_row_safe(page, r, step + "_点行")
        st = wait_until(lambda: (lambda s: s if s["sel"] and kw in s["sel"]
                                 and s["selLevel"] == level else None)(state(page)), 8, 0.25)
        guard(st, step, "点行后树里没选中目标节点", sel=state(page)["sel"])
        # 选中后详情面板要等服务端往返才刷新：固定 settle 0.35s 偶尔不够（S2 复用节点那次
        # 读到的是根节点数据，守卫当场拦下），改成轮询等面板真的变成目标节点为止，最多 8s。
        wait_until(lambda: (lambda x: x if (x["name"] == name and x["part"] == part) else None)(
            state(page)), 8, 0.25)
        st = state(page)
        if st["name"] == name and st["part"] == part:
            if i:
                rec("info", step, msg=f"第{i+1}轮才写进服务端", rows=st["rows"])
            return st
        # 面板内容必须是这个节点族的（空/Component_/目标名），否则一律不填
        guard((st["name"] or "") in ("", name) or (st["name"] or "").startswith("Component_"),
              step, "详情面板与目标节点不符，拒绝写字段（防止改到别的节点）",
              sel=st["sel"], name=st["name"], part=st["part"])
        rec("warn", step, msg=f"服务端回读不一致（第{i+1}轮）",
            sel=st["sel"], name=st["name"], part=st["part"])
        if st["name"] != name:
            fill(page, "pt1:dcIngr:dcDtail:itDescription::content", name, step + "_补名")
            settle(page, 0.35, 10)
        if st["part"] != part:
            fill(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", part, step + "_补号")
            settle(page, 0.35, 10)
    st = state(page)
    guard(False, step, "名称/零件号在服务端仍是错的", sel=st["sel"], name=st["name"], part=st["part"])


def rect_of(page, eid):
    return page.evaluate("""(id) => { const e = document.getElementById(id); if (!e) return null;
        const b = e.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }""", eid)


def clear_glass(page, step="遮罩"):
    """ADF 的 .AFModalGlassPane 在弹窗/忙碌结束后偶尔会残留，它盖住整页吞掉所有点击，
    现场表现是「按钮点了没反应、菜单出不来」。只改 CSS 不碰数据，隐藏后正常交互。
    （S6 应用超时失败那次就是残留遮罩，导致随后 12 次点删除箭头全部落空。）"""
    try:
        n = page.evaluate("""() => { let n = 0;
            document.querySelectorAll('.AFModalGlassPane').forEach(e => {
                const b = e.getBoundingClientRect();
                if (b.width > 50 && getComputedStyle(e).display !== 'none') {
                    e.style.display = 'none'; n++; } });
            return n; }""")
    except Exception:
        return 0
    if n:
        rec("warn", step, msg="发现残留遮罩，已隐藏", n=n)
    return n


CONFIRM_DLG = "pt1:pt_dcud:pt_dlgUserDialog"
CONFIRM_BTN = {"是": "pt1:pt_dcud:ctbYes", "否": "pt1:pt_dcud:ctbNo", "取消": "pt1:pt_dcud:ctbCancel"}


def confirm_now(page, choice="是", step="确认框"):
    """处理『您想保存修改吗？ 是/否/取消』这种 ADF 用户确认框。

    血泪：**必须把按钮真的点掉，光藏 .AFModalGlassPane 没用**。
    弹框本体还在，导航被它拦着 → 查找页永远出不来；
    而且它会被反复重新弹出来（用户原话：「这个遮罩你要点是，否则会反复出」）。

    选「是」= 先保存再走：这是最安全的默认——批量跑到一半出错时，
    前面已经填好的件都在内存里还没落盘，选「否」会把它们全丢掉。
    """
    box = page.evaluate("""(id) => { const e = document.getElementById(id);
        if (!e) return null; const b = e.getBoundingClientRect();
        if (b.width < 20 || getComputedStyle(e).display === 'none') return null;
        return {w: Math.round(b.width), h: Math.round(b.height),
                t: (e.innerText||'').replace(/\\s+/g,' ').slice(0, 60)}; }""", CONFIRM_DLG)
    if not box:
        return None
    t0 = time.time()
    ok = False
    bid = CONFIRM_BTN.get(choice)
    if bid:
        ok = page.evaluate("""(id) => { const c = document.getElementById(id);
            if (!c) return false; const a = c.querySelector('a') || c; a.click(); return true; }""", bid)
    if not ok:      # 兜底：在框里按文本找按钮
        ok = page.evaluate("""([id, t]) => { const d = document.getElementById(id);
            if (!d) return false;
            for (const a of d.querySelectorAll('a,td,span')) {
                if ((a.innerText||'').trim() === t) { a.click(); return true; } }
            return false; }""", [CONFIRM_DLG, choice])
    gone = wait_until(lambda: not page.evaluate(
        """(id) => { const e = document.getElementById(id);
            return !!(e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().width > 20); }""",
        CONFIRM_DLG), 20, 0.2)
    rec("warn", step, msg=f"点了确认框「{choice}」", text=box["t"], clicked=ok, gone=bool(gone),
        take=round(time.time() - t0, 2))
    return bool(gone)


def kill_glass(page, step, timeout=4.0):
    """反复隐藏遮罩，直到它不再冒出来。
    关弹窗/服务端回写时遮罩常常「隐藏→又出现→再隐藏」，一次 clear_glass 挡不住，
    紧接着的点击就会落空（现场表现：黄球菜单点了不出来）。"""
    t = time.time()
    hits = 0
    while time.time() - t < timeout:
        n = clear_glass(page, step)
        if n:
            hits += n
            slp(0.12)
            continue
        if hits and n == 0:
            # 刚打掉过一层，再多确认两次：同一次 PPR 里它可能又加回来
            if clear_glass(page, step) == 0 and clear_glass(page, step) == 0:
                return True
        else:
            return True
        slp(0.12)
    return False


def safe_click(page, eid, step):
    """工具栏图标：先移开避免 tooltip 遮挡，再快速 down/up。"""
    clear_glass(page, step)
    r = rect_of(page, eid)
    guard(r, step, f"找不到按钮 {eid}")
    page.mouse.move(900, 600)
    slp(0.3)
    page.mouse.move(r["x"], r["y"], steps=2)
    page.mouse.down(); slp(0.05); page.mouse.up()
    return True


HIT_JS = r"""
([text, rootSel]) => {
  const root = rootSel ? document.querySelector(rootSel) : document;
  if (!root) return null;
  const cands = [...root.querySelectorAll('td,a,span,div,button')]
      .filter(e => (e.innerText || '').trim() === text)
      .filter(e => { const q = e.getBoundingClientRect(); return q.width > 8 && q.height > 6; });
  if (!cands.length) return null;
  cands.sort((a, b) => { const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
      return p.width * p.height - q.width * q.height; });
  const el = cands[0];
  const b = el.getBoundingClientRect();
  const cx = b.x + b.width / 2;
  const step = 2;
  for (let y = b.y - b.height * 1.5; y <= b.y + b.height * 2.5; y += step) {
    if (y < 0 || y > innerHeight) continue;
    const hit = document.elementFromPoint(cx, y);
    if (!hit) continue;
    const td = hit.closest('td') || hit;
    if ((td.innerText || '').trim() === text)
      return { x: cx, y: y, box: [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)], verified: true };
  }
  return { x: cx, y: b.y + b.height / 2, box: [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)], verified: false };
}
"""


def click_verified(page, text, root_sel=None, step_name="click"):
    """按文本点击，但先用 elementFromPoint 扫描出『真正命中该文本』的坐标再点。
    解决 ADF 菜单项 box 与可点区域错位一格的问题。"""
    info = None
    for _ in range(3):
        info = page.evaluate(HIT_JS, [text, root_sel])
        if info and info.get("verified"):
            break
        slp(0.5)
    if not info:
        return None
    page.mouse.click(info["x"], info["y"])
    if not info["verified"]:
        rec("warn", step_name, msg=f"『{text}』未找到命中点，用 box 中心兜底", box=info["box"])
    return info


DISABLED_COLOR = "rgb(142, 152, 175)"      # 实测：ADF 皮肤禁用菜单项文字色 #8E98AF


def menu_item(page, text):
    """读菜单项的坐标 + 是否禁用。
    为什么必须读禁用态：叶子节点（树里显示 0ˣ）没有子节点时，「删除包括当前节点在内的
    整个子树」会被 ADF 置灰，点了没反应、也不弹确认框——这正是 N0370935 删不掉的原因。"""
    return page.evaluate("""([text, dis]) => { const c = document.querySelector('.AFPopupMenuContent');
        if (!c || c.getBoundingClientRect().width < 20) return null;
        for (const e of c.querySelectorAll('td')) {
            if ((e.innerText||'').trim() !== text) continue;
            const b = e.getBoundingClientRect();
            if (b.width < 15 || b.height < 8) continue;
            const s = getComputedStyle(e);
            const cls = (e.className || '') + ' ' + ((e.parentElement && e.parentElement.className) || '');
            return {x: b.x + b.width/2, y: b.y + b.height/2,
                    color: s.color, w: Math.round(b.width),
                    disabled: s.color === dis || /AFDisabled/.test(cls)}; }
        return null; }""", [text, DISABLED_COLOR])


def menu_center(page, text, timeout=8):
    def f():
        m = menu_item(page, text)
        return {"x": m["x"], "y": m["y"]} if m else None
    p = wait_until(f, timeout)
    return p


def open_add_menu(page, base_id, step, want="引用"):
    """点工具栏「添加组件(红块)/添加半成组件(黄球)」的下拉，等它展开出含 want 项的菜单。
    三种打法依次试：①先清遮罩/移开鼠标再按坐标点 ②原生 JS 点 popEl ③等一下再点一次。
    每次都验证菜单真的出来了才算数（N0370935 那次就是遮罩残留把坐标点击吞了，白等 9 秒）。"""
    rp = rect_of(page, base_id + "::popEl")
    guard(rp, step, f"找不到 {base_id} 下拉")
    for i, how in enumerate(("坐标", "JS", "坐标2", "JS2"), 1):
        kill_glass(page, step)
        if how.startswith("坐标"):
            # 必须「先移开把 tooltip 消掉，再一次性 click」：
            # 用 move(steps=2)+down/up 会在悬停途中被工具栏 tooltip 吃掉按下事件（实测菜单不开），
            # 而 mouse.click 一步到位 0.11s 就展开。
            page.mouse.move(900, 620)
            slp(0.2)
            page.mouse.click(rp["x"], rp["y"])
        else:
            try:
                page.evaluate("""(id) => { const e = document.getElementById(id);
                    if (e) e.click(); }""", base_id + "::popEl")
            except Exception:
                pass
        if menu_center(page, want, 4.5 if i == 1 else 2.2):
            rec("info", step, msg=f"菜单已展开（{how}）", attempt=i)
            return True
        rec("warn", step, msg=f"第{i}次没出菜单（{how}）")
        slp(0.25)
    return False


def open_yellow_menu(page, step="S4_黄球", want="引用"):
    return open_add_menu(page, "pt1:dcIngr:ctbAddSemiComponent", step, want)


def fill(page, eid, val, step):
    el = page.locator(f'[id="{eid}"]').first
    for delay in (35, 130):
        el.click(force=True)
        page.keyboard.press("Control+a")
        put_text(page, eid, val, step) or page.keyboard.type(val, delay=delay)
        page.keyboard.press("Tab")
        if wait_until(lambda: el.input_value().strip() == val, 5, 0.2):
            return el.input_value()
    got = el.input_value()
    guard(False, step, "字段没填进去（ADF 吞字符）", expect=val, got=got)
    return got


_BTN_JS = """
(a1, a2) => {
  // 兼容两种调用：page/frame 上是 (params)，元素上是 (element, params)
  const root = (a2 === undefined) ? document : a1;
  const p = (a2 === undefined) ? a1 : a2;
  const [text, wmin, wmax, onlyA, tok] = p;
  const cands = [];
  for (const e of root.querySelectorAll('a,button,td,span')) {
    if ((e.innerText || '').trim() !== text) continue;
    const b = e.getBoundingClientRect();
    if (!(b.width > wmin && b.width < wmax && b.height > 6 && b.height < 40)) continue;
    if (/ReadOnly/.test(e.className || '')) continue;
    if (onlyA && e.tagName !== 'A') continue;
    const rank = (e.tagName === 'A' ? 0 : (e.tagName === 'BUTTON' ? 1 : 2)) * 1e7 + b.width * b.height;
    cands.push([rank, e]);
  }
  if (!cands.length) return null;
  cands.sort((a, b) => a[0] - b[0]);
  // 优先选「中心点确实命中自己」的候选：ADF 里常有隐藏副本/被遮挡的同名元素，
  // 点上去毫无反应（表现为「弹窗里点了计算，弹窗不关」）。
  let pick = null;
  for (const c of cands) {
    const e = c[1], bb = e.getBoundingClientRect();
    const top = document.elementFromPoint(bb.x + bb.width / 2, bb.y + bb.height / 2);
    if (top && (top === e || e.contains(top))) { pick = e; break; }
  }
  if (!pick) pick = cands[0][1];
  pick.setAttribute('data-hit', tok);
  const b = pick.getBoundingClientRect();
  return [Math.round(b.x + b.width / 2), Math.round(b.y + b.height / 2)];
}
"""


def btn(scope, text, wmin=15, wmax=95, only_a=False):
    """按文本找按钮。原来是逐个候选做 bounding_box + 2 次 evaluate（每个 3 次往返），
    页面上同名文本一多就累积成秒级——用户看到的「弹窗已出来还要等 2 秒才点」就是它。
    改成一次 JS 里筛完并打标，再按标记取回元素：固定 2 次往返。"""
    tok = f"hit{int(time.time() * 1000) % 1000000}{random.randint(0, 99)}"
    try:
        pos = scope.evaluate(_BTN_JS, [text, wmin, wmax, only_a, tok])
    except Exception:
        return None
    if not pos:
        return None
    h = scope.query_selector(f'[data-hit="{tok}"]')
    try:
        if h:
            h.cache_pos = pos        # 供调试/点击用
    except Exception:
        pass
    return h


CALC_EID = "pt1:dcIngr:dc2:it5::content"
CALC_LEN = f'[id="{CALC_EID}"]'
CALC_UNIT = '[id="pt1:dcIngr:dc2:socDisplaySpecificUnit::content"]'
CALC_DLG = '[id="pt1:dcIngr:dialog2"]'


def ref_panel(page):
    """详情面板现在是不是「引用节点」的？
    结构特征：引用节点有 iWeight（重量）但**没有** insQuantity（数量）——编号节点才两者都有。
    比看「名称是否为空」可靠：面板重渲染的瞬间名称也会是空，会误判。（S7 曾因此把重量写进父节点。）"""
    return page.evaluate("""() => {
        const has = id => !!document.getElementById(id);
        return has('pt1:dcIngr:dcDtail:iWeight::content')
            && !has('pt1:dcIngr:dcDtail:insQuantity::content'); }""")


def calc_open(page):
    """长度弹窗还开着吗（it5 可见即算开着）。"""
    return page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
        return !!(e && e.getBoundingClientRect().width > 0); }""")


def calc_len(page):
    return page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
        return e ? e.value : ''; }""")


def calc_unit(page):
    return page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
        return s && s.selectedOptions[0] ? s.selectedOptions[0].text.trim() : ''; }""")


def close_popup(page, step="关弹窗"):
    """关掉 lookup 引用弹窗：底部「取消」最稳（JS 原生点击）。
    关的动作会让 iframe 被销毁，evaluate 常抛「context destroyed」，这是正常的，忽略即可。
    留着旧弹窗会挡住后面所有操作（删除菜单出不来、建节点报错都跟它有关）。"""
    if not popup_frame(page):
        return True
    for attempt in (1, 2, 3):
        clear_glass(page, step)
        fr = popup_frame(page)
        if fr:
            try:
                fr.evaluate("""() => { for (const e of document.querySelectorAll('a,button')) {
                    if ((e.innerText || '').trim() === '取消') { e.click(); return true; } } return false; }""")
            except Exception:
                pass
        if wait_until(lambda: not popup_frame(page), 6, 0.25):
            rec("info", step, msg="弹窗已关闭", attempt=attempt)
            return True
        page.keyboard.press("Escape")
        slp(0.4)
    rec("warn", step, msg="弹窗关不掉")
    return not popup_frame(page)


def click_in_frame(fr, page, text, wmin=15, wmax=100):
    """弹窗 iframe 里按文本点按钮。
    实测坑：在 lookup 弹窗里用「坐标点击」经常打不中（弹窗里「查找」看着有 53×19，
    locator 点下去却毫无反应，记录数一直是 0；改成原生 JS click 立刻出结果）。
    所以先试 JS click，没这个元素再退回坐标点击。"""
    ok = False
    try:
        ok = fr.evaluate("""(t) => { for (const e of document.querySelectorAll('a,button')) {
            if ((e.innerText || '').trim() === t) { e.click(); return true; } } return false; }""", text)
    except Exception:
        ok = False
    if ok:
        return True
    h = btn(fr, text, wmin, wmax)
    if not h:
        return False
    h.click(force=True)
    return True


def popup_frame(page):
    """取「引用/查找」弹窗的 iframe。

    两个坑（都是实测踩出来的）：
      ① ADF 会先插几个 width>0 的 about:blank 模板 iframe，排在真弹窗前面 → 只按宽度取会拿到空帧；
      ② 红块（添加组件）和 黄球（添加半成组件）打开的弹窗 URL 一样，但 ADF 可能同时留两层，
         旧的一层还挂在 DOM 里 → 取第一个会拿到下层。
    所以：候选必须「帧里真能查到我们的控件前缀」，同优先级取最后插入的那个（=最上层）。
    """
    cands = []
    for idx, el in enumerate(page.query_selector_all("iframe")):
        try:
            bx = el.bounding_box()
            if not bx or bx["width"] < 200:
                continue
            src = el.get_attribute("src") or ""
            fr = el.content_frame()
            if not fr:
                continue
            try:
                n = fr.evaluate("""(p) => document.querySelectorAll('[id^="' + p + '"]').length""", PFX)
            except Exception:
                n = 0            # document 正在被整篇替换，evaluate 会抛 → 当空帧跳过
            if n < 5:
                continue
            cands.append((0 if "lookupDatasheet" in src else 1, idx, fr))
        except Exception:
            continue
    if not cands:
        return None
    cands.sort(key=lambda t: (t[0], t[1]))
    best = cands[0][0]
    return [c[2] for c in cands if c[0] == best][-1]


def ready_frame(page, timeout=30.0):
    """等引用弹窗真正就绪，并且每次轮询都重新取 frame（旧 frame 对象在重渲染后会失效）。

    判据不能只看 ID 输入框：ADF 对话框是「先出一段骨架，再整篇替换 document」两段渲染。
    骨架出现时 itModuleId 已经可见，但范围复选框还没进 DOM，
    这时返回 frame → 紧接着 getElementById('...sbcAcceptedMDSs::content') 拿到 null
    → N0370935 就是这么挂在 S5 的（弹窗明明开着、复选框也在，只是晚了半秒)。
    所以要求 S5 后面真正要用的三个元素同时就位。"""
    NEED = ('itModuleId::content', 'sbcAcceptedMDSs::content', 'sbcPublishedMDSs::content')

    def ok():
        f = popup_frame(page)
        if not f:
            return None
        try:
            v = f.evaluate("""(need) => {
                const p = 'pt1:dcSearc:sfMdsLU:dcSearP:';
                return need.every(i => { const e = document.getElementById(p + i);
                    return !!(e && e.getBoundingClientRect().width > 1); }); }""", list(NEED))
        except Exception:
            return None          # document 正在被替换：evaluate 会抛，等下一轮
        return f if v else None

    return wait_until(ok, timeout, 0.25)



def close_dialog(page):
    """取消引用弹窗（回退用）。"""
    fr = popup_frame(page)
    if not fr:
        return True
    for h in fr.query_selector_all("a"):
        try:
            if (h.inner_text() or "").strip() != "取消":
                continue
            bx = h.bounding_box()
            if bx and bx["width"] > 40:
                h.click(force=True)
                break
        except Exception:
            continue
    return bool(wait_until(lambda: not popup_frame(page), 15, 0.3))


def close_calc(page):
    for h in page.query_selector_all('[id*="dialog2"] a'):
        try:
            if (h.inner_text() or "").strip() != "取消":
                continue
            bx = h.bounding_box()
            if bx and bx["width"] > 40:
                h.click(force=True)
                break
        except Exception:
            continue
    return bool(wait_until(lambda: not page.evaluate("""() => { const e=document.getElementById('pt1:dcIngr:dc2:it5::content');
        return !!(e && e.getBoundingClientRect().width > 0); }"""), 15, 0.3))


def expand_tree(page, item="仅展开组件"):
    """展开树：按工具栏「展开」下拉里的指定项展开，并确认行数真的变多。"""
    page.keyboard.press("Escape")
    slp(0.3)
    before = state(page)["rows"]
    if not rect_of(page, "pt1:dcIngr:ctbExpandAll::popEl"):
        return before
    safe_click(page, "pt1:dcIngr:ctbExpandAll::popEl", "expand")
    slp(0.8)
    if not menu_center(page, item):
        rec("warn", "expand", msg=f"展开菜单里没有『{item}』")
        return before
    click_verified(page, item, ".AFPopupMenuContent", "expand_点")
    settle(page, 0.4, 20)
    after = state(page)["rows"]
    rec("info", "expand", msg=item, rows=f"{before}->{after}")
    return after


def expand_selected(page):
    """只展开「当前选中节点」的下一层——零件多时的正确做法，不要用展开全部。"""
    page.keyboard.press("Escape")
    slp(0.3)
    if not rect_of(page, "pt1:dcIngr:ctbExpandAll::popEl"):
        return False
    safe_click(page, "pt1:dcIngr:ctbExpandAll::popEl", "expand_sel")
    slp(0.8)
    if not menu_center(page, "展开所选节点"):
        rec("warn", "expand_sel", msg="菜单里没有『展开所选节点』")
        return False
    click_verified(page, "展开所选节点", ".AFPopupMenuContent", "expand_sel_点")
    settle(page, 0.35, 12)
    return True


def refresh_tree(page):
    """强制重渲染：折叠 -> 仅展开组件。删除/新增后客户端不刷新时用。"""
    page.keyboard.press("Escape")
    slp(0.3)
    if not rect_of(page, "pt1:dcIngr:ctbCollapseAll::icon"):
        return False
    safe_click(page, "pt1:dcIngr:ctbCollapseAll::icon", "refresh")
    slp(2)
    r = rect_of(page, "pt1:dcIngr:ctbExpandAll::popEl")
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])
    if not menu_center(page, "仅展开组件"):
        return False
    click_verified(page, "仅展开组件", ".AFPopupMenuContent", "refresh_展开")
    slp(3)
    return True


def delete_node(page, prefix, step="回退", drop=1, verify_rows=True, level=None):
    """删除树节点。菜单语义（2026-11-30 用户明确）：
      「仅删除此节点」= 删当前节点，子节点上移；「删除…整个子树」= 连子节点一起删。
    选择策略（2026-11-30 用户定案，不再展开数子节点）：
      「整个子树」可用 → 直接选它（反正删整棵，最简单）；
      置灰 → 用「仅删除此节点」（此时按 ADF 规则没有可上移的子行）。
    成功判据 = 目标从树里消失（行数在折叠/渲染中间态不可靠，不做主判据）。
    verify_rows=True 时才额外核对总行数（drop 为预期减少行数）。"""
    r = row_of(page, prefix, level=level)
    guard(r, step, f"回退时找不到节点 {prefix}")
    click_row_safe(page, r, step + "_点行")
    st = wait_until(lambda: (lambda s: s if s["sel"] and prefix in s["sel"] else None)(
        state(page)), 8, 0.25)
    guard(st, step + "_选中", "没选中目标节点", sel=state(page)["sel"])
    before = st["rows"]

    # 子树范围：紧跟其后的、level 更深的连续行（level 回到本层或更浅即子树结束）。
    # ---- 打开删除下拉 → 读两项的真实可用状态 → 「整个子树」优先，置灰退「仅此节点」----
    # 不展开、不数子节点：SUB 可用与否本身就是 ADF 对「有没有子树」的表达。
    SUB, SELF = "删除包括当前节点在内的整个子树", "仅删除此节点"
    guard(rect_of(page, "pt1:dcIngr:ctbDelNode::popEl"), step, "找不到删除下拉")
    chosen = None
    for attempt in range(3):
        opened = False
        for _ in range(4):                   # 工具栏 tooltip 会随机挡住下拉箭头，重试到菜单出来
            safe_click(page, "pt1:dcIngr:ctbDelNode::popEl", step)
            slp(0.8)
            if menu_item(page, SUB) or menu_item(page, SELF):
                opened = True
                break
            slp(0.3)
            rec("warn", step, msg="删除菜单没出来，重试")
        guard(opened, step, "删除菜单没出现")
        sub, slf = menu_item(page, SUB), menu_item(page, SELF)
        if sub and not sub["disabled"]:
            chosen = SUB
        elif slf and not slf["disabled"]:
            chosen = SELF                    # SUB 置灰 = ADF 认定没有整个子树可删
        else:
            chosen = None
        rec("info", step + "_菜单", chosen=chosen, sub_dis=bool(sub and sub["disabled"]),
            self_dis=bool(slf and slf["disabled"]))
        guard(chosen, step, "两个删除菜单项都不可用")
        hit = page.evaluate(HIT_JS, [chosen, ".AFPopupMenuContent"])
        guard(hit, step, f"菜单项『{chosen}』找不到命中点")
        page.mouse.move(hit["x"], hit["y"]); slp(0.15)
        page.mouse.down(); slp(0.06); page.mouse.up()
        # 点下去只有两种正确反应：弹确认框，或者（无子节点的直删）节点直接消失。
        # 全部 wait_until 监控，目标一出现立即走（原 slp(1.5) 固定等待是冗余双保险）。
        if wait_until(lambda: page.evaluate("""() => [...document.querySelectorAll('a,td,span')]
                .some(e => (e.innerText||'').trim() === '是' && e.getBoundingClientRect().width > 4
                        && e.getBoundingClientRect().width < 80)"""), 8, 0.3):
            break
        if wait_until(lambda: not row_of(page, prefix), 3, 0.3):
            rec("info", step, msg="点完直接生效，无确认框")
            break
        rec("warn", step, msg=f"『{chosen}』点了没反应，重试（第{attempt+1}次）")
        page.mouse.click(900, 600); slp(0.4)      # 点空白关菜单（人工动作，不用 Escape）
    else:
        guard(False, step, "删除点了没反应")

    if page.evaluate("""() => [...document.querySelectorAll('a,td,span')]
            .some(e => (e.innerText||'').trim() === '是' && e.getBoundingClientRect().width > 4
                    && e.getBoundingClientRect().width < 80)"""):
        click_verified(page, "是", None, step + "_确认")
        # 判据以「节点是否真的没了」为主：确认框的 iframe 有时删完还残留一会儿（会误判成失败）
        gone = wait_until(lambda: (not row_of(page, prefix)) or (
            not popup_frame(page) and page.evaluate("""() => ![...document.querySelectorAll('div')]
                .some(e => { const b = e.getBoundingClientRect();
                    return b.width > 200 && b.height > 30 && (e.innerText||'').includes('您确定要删除吗'); })""")),
            15, 0.3)
        guard(gone, step, "点了确认但节点还在、确认框也没关")
        clear_glass(page, step + "_确认后")

    if not verify_rows:
        return True
    refresh_tree(page)
    after = state(page)["rows"]
    guard(after == before - drop, step, "删除后行数不对", before=before, after=after, drop=drop)
    return True


# ---------------- 现场恢复 ----------------

def _click_text(page, text, min_w=10):
    """按可见文本点一个链接（顶部菜单用）。菜单项是 27×16 的小 A，
    原来按 width>30 过滤会把它滤掉，结果「找不到『功能』菜单」。"""
    h = btn(page, text, min_w, 320)
    if not h:
        return False
    try:
        h.click(force=True, timeout=3000)
        return True
    except Exception:
        return False


def open_func_menu(page, step="功能菜单", want="组件查找", tries=3):
    """打开顶部『功能』菜单并取到 want 这一项的坐标。
    必须反复清遮罩+重试：关弹窗/保存后遮罩会再冒一层，第一次点『功能』被吞掉，
    菜单压根没展开（现场表现就是「菜单里没有『组件查找』」）。"""
    for i in range(tries):
        kill_glass(page, step)
        page.keyboard.press("Escape"); slp(0.35)
        if not _click_text(page, "功能"):
            rec("warn", step, msg=f"第{i+1}次点不到『功能』")
            continue
        it = wait_until(lambda: menu_item(page, want), 4.0, 0.2)
        if it:
            return it
        rec("warn", step, msg=f"第{i+1}次菜单里没拿到『{want}』")
        slp(0.4)
    return None


def reopen_datasheet(page, ds, step="重开", confirm="是"):
    """把当前数据表「按服务器状态重新打开」：功能→组件查找→搜索零件号→双击打开。
    为什么需要：页面一旦有未保存修改（dirty）或残留遮罩，后续建节点/删除会被
    ADF 重定向到 faces/error（实测两次）；重开等于丢掉本地脏改动、拿一份新视图状态。
    全程只走菜单，不 goto、不刷新、不动登录态。"""
    rec("warn", step, msg=f"重开数据表 {ds}", dirty=state(page)["dirty"])
    kill_glass(page, step)
    part_eid = 'pt1:dcSear:sfMdsLU:dcSearP:itPartNum::content'
    fld = f'[id="{part_eid}"]'

    def field_ok():
        # 离开脏数据表时 ADF 会弹「您想保存修改吗？」——必须真点按钮，否则它一直挡着导航
        confirm_now(page, confirm, step + "_保存确认")
        return page.evaluate("""(s) => { const e = document.querySelector(s);
            return !!(e && e.getBoundingClientRect().width > 20); }""", fld)

    confirm_now(page, confirm, step + "_保存确认0")
    it = open_func_menu(page, step + "_菜单", "组件查找")
    guard(it, step, "菜单里没有『组件查找』")
    page.mouse.move(900, 600); slp(0.2)
    page.mouse.click(it["x"], it["y"])
    # 等查找页出现（零件号输入框在）
    if not switch_wait(page, "进查找页", field_ok, 30, 0.35, step + "_切换"):
        rec("warn", step, msg="查找页没出来，再点一次菜单")
        it = open_func_menu(page, step + "_菜单2", "组件查找")
        guard(it, step, "菜单里没有『组件查找』（重试）")
        page.mouse.click(it["x"], it["y"])
        guard(switch_wait(page, "进查找页(重试)", field_ok, 45, 0.35, step + "_切换"),
              step, "重开：查找页没出来")
    slp(0.5)
    # 名称框必须清空：上一次输入若被抢焦点，会在这里留下半截零件号当查询条件，导致永远搜不到
    nm = 'pt1:dcSear:sfMdsLU:dcSearP:itNodeName::content'
    left = page.evaluate("""(id) => { const e = document.getElementById(id);
        return e ? (e.value || '') : ''; }""", nm)
    if left.strip():
        rec("warn", step, msg="名称框有残留，先清空", v=left)
        fill_page_field(page, nm, "", step + "_清名称")
    guard(fill_page_field(page, part_eid, ds, step + "_零件号"), step, "重开：零件号没输进去")
    guard(_click_text(page, "查找"), step, "重开：找不到『查找』按钮")
    row_ok = wait_until(lambda: next((h for h in page.query_selector_all("tr")
                                     if ds in (h.inner_text() or "") and h.query_selector("td")), None), 40, 0.4)
    guard(row_ok, step, f"重开：搜不到 {ds}")
    cells = row_ok.query_selector_all("td")
    (cells[2] if len(cells) > 2 else cells[-1]).dblclick(force=True)
    guard(switch_wait(page, "进数据表",
                      lambda: page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        return !!(t && t.querySelectorAll('tr[role="treeitem"]').length > 5); }"""), 45, 0.35, step + "_切换"),
          step, "重开：数据表没打开")
    settle(page, 0.5, 20)
    st = state(page)
    rec("info", step, msg="重开完成", rows=st["rows"], dirty=st["dirty"], tab=st["tab"])
    return st


def spec_weight_from_panel(page, length):
    """2026-11-30 用户方案：引用行详情面板里就有「具体重量」（只读），直接读它
    本地算重量——不开计算弹窗、不点计算按钮、不依赖树行文本。

    实测字段（_probe_spec2）：
      值   = pt1:dcIngr:dcDtail:itDimensionValue::content  （如 0.002755）
      单位 = pt1:dcIngr:dcDtail:socDimensionType::content  （千克/米）
    前提：引用行已选中且 ref_panel() 为真（S7 调用点已保证）。
    返回重量字符串；字段缺失/单位不认识返回 None（调用方退回 calc_by_dialog）。
    """
    try:
        v, unit = page.evaluate("""() => {
            const g = id => { const e = document.getElementById(id);
                return e ? (e.innerText || e.textContent || '').trim() : ''; };
            return [g('pt1:dcIngr:dcDtail:itDimensionValue::content'),
                    g('pt1:dcIngr:dcDtail:socDimensionType::content')]; }""")
        m = re.match(r"^([\d.]+)$", v or "")
        if not m:
            rec("warn", "S7", msg="面板里没有可解析的具体重量", v=(v or "")[:20])
            return None
        conv = {"千克/米": 1000.0, "克/米": 1.0}
        if unit not in conv:
            rec("warn", "S7", msg="具体重量单位不认识", unit=unit)
            return None
        dens_g = float(m.group(1)) * conv[unit]
        guard(0.5 <= dens_g <= 60000.0, "S7", f"面板密度不合理：{dens_g} g/m")
        wv = fmt_w(float(length) * dens_g)
        rec("info", "S7_面板密度", spec=f"{v} {unit}", dens=f"{dens_g}g/m", w=wv)
        return wv
    except Guard:
        raise
    except Exception as e:
        rec("warn", "S7", msg=f"读面板具体重量异常：{type(e).__name__}: {str(e)[:60]}")
        return None


def calc_by_dialog(page, length, density):
    """兜底方案：用「计算」弹窗让服务器算重量（先定单位 → 再填长度 → 再点计算）。
    主路径已改成本地算（长度 × 密度），只有读不到密度或引用重量写不进时才走这里。
    返回重量字符串，如 '10.535'。"""
    e = wait_until(lambda: btn(page, "计算", 20, 130, only_a=True), 8, 0.3)
    guard(e, "S7", "找不到计算入口")
    e.click(force=True)
    guard(wait_until(lambda: calc_open(page), 15, 0.2), "S7", "计算弹窗没出现")
    # 单位切换本身会触发一次重渲染：必须在填长度之前做，否则会把长度刷回「上次用过的值」
    if calc_unit(page) != "米":
        uval = page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
            const o = [...s.options].find(x => x.text.trim() === '米'); return o ? o.value : null; }""")
        guard(uval, "S7", "单位下拉里没有『米』")
        since = NET["last"]
        page.locator(CALC_UNIT).first.select_option(value=uval)
        wait_ppr(page, 1.5, 0.25, since=since)
        guard(wait_until(lambda: calc_unit(page) == "米", 4, 0.15), "S7", "单位没切成米")
    ok_len = False
    for attempt in (1, 2, 3):
        el = page.locator(CALC_LEN).first
        el.click(force=True)
        page.keyboard.press("Control+a")
        put_text(page, CALC_EID, length, "S7_长度") or page.keyboard.type(length, delay=40 if attempt == 1 else 130)
        since = NET["last"]
        page.keyboard.press("Tab")
        wait_ppr(page, 1.5, 0.25, since=since)
        if _same(el.input_value(), length):
            ok_len = True
            break
        rec("warn", "S7", msg=f"长度第{attempt}次没保住", want=length, got=el.input_value())
    guard(ok_len, "S7", "长度没填进去")
    # ADF 忙碌（PPR 在途/遮罩）时点击会被直接吞掉：弹窗不关也不报错，就是「点了计算卡住」
    ok_calc = False
    for attempt in (1, 2, 3):
        wait_until(lambda: _live(1.5) == 0, 3, 0.1)
        dlg = page.query_selector(CALC_DLG) or page
        cb = btn(dlg, "计算", 40, 140, only_a=True)
        guard(cb, "S7", "弹窗内没有计算按钮")
        cb.click(force=True)
        if wait_until(lambda: not calc_open(page), 4, 0.15):
            ok_calc = True
            break
        dtxt = page.evaluate("""() => { const g = document.getElementById('pt1:dcIngr:dialog2');
            return g ? (g.innerText || '').replace(/[ ]+/g, ' ').slice(0, 100) : ''; }""")
        rec("warn", "S7", msg=f"第{attempt}次点『计算』没反应", dlg=dtxt, live=_live(2.0))
        if not _same(calc_len(page), length):
            page.locator(CALC_LEN).first.click(force=True)
            page.keyboard.press("Control+a")
            put_text(page, CALC_EID, length, "S7_长度") or page.keyboard.type(length, delay=130)
            since = NET["last"]
            page.keyboard.press("Tab")
            wait_ppr(page, 1.2, 0.25, since=since)
    guard(ok_calc, "S7", "点了『计算』弹窗不关（校验没过或点击被吞）")
    settle(page, 0.35, 20)         # 弹窗关闭后整棵树还会重算一遍

    def wraw():
        st = state(page)
        mm = (re.search(r"([\d.]+)g", st["sel"] or "") or [None, None])[1]
        return mm if mm and float(mm) > 0.0005 else None
    w = wait_until(wraw, 12, 0.25)
    guard(w, "S7", "计算后重量仍为空或 0", sel=state(page)["sel"])
    return w


def fmt_w(v):
    """重量格式化：round 到 3 位再去掉多余的 0（10.535 / 1.978 / 11.094）"""
    return f"{round(v, 3):.3f}".rstrip("0").rstrip(".")


# ---------------- 流程步骤 ----------------

def _ensure_checks(fr_get, page, ids, step):
    """勾选弹窗里的范围复选框（「已接受的MDS」「已发布的MDS」）。
    勾完不能只看 DOM 的 checked：它会触发 PPR 重渲染，服务端没接受就会被刷回去，
    所以必须「点 → 等这次 PPR 落地 → 再读一次」，还不对就再点。"""
    for eid in ids:
        done = False
        for i in range(4):
            fr = fr_get()
            if not fr:
                guard(False, step, "弹窗不见了（勾选过程中）")
            since = NET["last"]
            v = fr.evaluate("""(id) => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:' + id + '::content');
                if (!e) return 'missing'; if (!e.checked) { e.click(); return 'clicked'; } return true; }""", eid)
            if v == 'missing':
                fr2 = ready_frame(page, 8)
                if not fr2:
                    guard(False, step, f"弹窗结构异常：找不到 {eid}")
                v = fr2.evaluate("""(id) => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:' + id + '::content');
                    if (!e) return 'missing'; if (!e.checked) { e.click(); return 'clicked'; } return true; }""", eid)
                if v == 'missing':
                    guard(False, step, f"弹窗结构异常：找不到 {eid}")
            if v is True:
                done = True
                break
            wait_ppr(page, 1.5, 0.25, since=since)
            wait_until(lambda: _live(1.2) == 0, 3, 0.1)
            rec("info", step, msg=f"第{i+1}次勾选 {eid}")
        guard(done, step, f"勾选没保住 {eid}")


def _search_in_dialog(page, fr, kw, step):
    """在引用弹窗里按一个关键字查找，返回命中的结果行句柄。
    kw 一般是 BOM 的 Ident（数字）——比 MDS 号稳：BOM 的版本号会过时，Ident 不会。"""
    hid = None
    for h in fr.query_selector_all(f'[id="{PFX}itModuleId::content"]'):
        bb = h.bounding_box()
        if bb and bb["width"] > 1:
            hid = h
    guard(hid, step, "找不到 ID 输入框")
    hid.click(force=True)
    page.keyboard.press("Control+a")
    put_text(page, PFX + "itModuleId::content", kw, step + "_ID", fr=fr) or page.keyboard.type(kw, delay=35)
    since = NET["last"]
    page.keyboard.press("Tab")
    guard(wait_until(lambda: hid.input_value().strip() == kw, 5, 0.2), step, "ID 没填进去")
    # Tab 只是把值提交给服务器，PPR 还没回来；不等就点查找 = 用旧值查 → 0 条
    wait_ppr(page, 2.0, 0.25, since=since)
    wait_until(lambda: _live(1.2) == 0, 3, 0.1)
    row = None
    for i in range(3):
        guard(click_in_frame(fr, page, "查找", 15, 100), step, "找不到/点不动查找按钮")
        row = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                      if kw in (h.inner_text() or "") and h.query_selector("td")), None), 10, 0.3)
        if row:
            break
        rec("warn", step, msg=f"第{i+1}次查找没出结果", kw=kw)
    guard(row, step, f"查找无结果 {kw}")
    rec("info", step, row=(row.inner_text() or "").replace("\n", " ")[:80])
    return row


def do_part_qty(page, part, ident, imds, qty, dry=False, ds=""):
    """按「数量」引用一个零件（端子/连接器/卡钉/扎带这类论个的件）。

    与按长度的导线不同：
      · 用红块「添加组件 → 引用」（导线用黄球「添加半成组件 → 引用」）；
      · 引用进来就是根下的一级零件，不需要建自建节点、不需要算克重；
      · 只需把「数量」改成 BOM 系统用量，重量由服务器按供应商单件重量汇总。
    """
    # ---- Q0 前置：干净页面 ----
    mark("Q0_页面")
    try:
        base = guard_page(page, "Q0")
        need = bool(base["dirty"])
        if not need and ds and idle_sec() > 240:
            rec("warn", "Q0", msg="空转太久，先重开一份新视图", idle=f"{idle_sec()}s")
            need = True
    except Guard:
        base, need = {"dirty": True, "tab": "", "rows": 0, "sel": None}, True
        rec("warn", "Q0", msg="Q0 守卫没过，准备重开数据表")
    if need and ds:
        # 丢弃本地未保存改动（「否」）：qty 流程半途失败留下的引用没有保留价值，
        # 存进去反而变成脏数据/重复引用，重开一份干净视图更安全。
        reopen_datasheet(page, ds, "Q0_重开", confirm="否")
        base = guard_page(page, "Q0")
    guard(base["rows"] > 0, "Q0", "结构树是空的")
    rec("info", "Q0_页面", tab=base["tab"], rows=base["rows"], dirty=base["dirty"])

    before = rows_ext(page)
    n_before = len(before)
    texts_before = {r["text"] for r in before}

    # ---- Q1 选根（红块在选中引用节点时是置灰的，必须先选自建节点）----
    mark("Q1_选根")
    s = select_node(page, "LTGS", level=1, step="Q1_选根")
    rec("info", "Q1_选中根", sel=s["sel"])

    # ---- Q2 红块 → 引用 → 弹窗 ----
    mark("Q2_引用弹窗")
    page.keyboard.press("Escape"); slp(0.3)
    guard(open_add_menu(page, "pt1:dcIngr:ctbAddComponent", "Q2_红块", "引用"),
          "Q2", "红块菜单点了不出来（4 种打法都没展开）")
    click_verified(page, "引用", ".AFPopupMenuContent", "Q2_点引用")
    guard(switch_wait(page, "引用弹窗就绪", lambda: ready_frame(page, 0.25), 30, 0.3, "Q2_切换"),
          "Q2", "引用弹窗没打开")
    fr = ready_frame(page, 0.25)
    guard(fr, "Q2", "引用弹窗取不到 frame")
    rec("info", "Q2_弹窗", ok=True)

    # ---- Q5 勾范围 + 按 IMDS 主号查找（用 Ident 做交叉校验）----
    mark("Q5_查找")
    _ensure_checks(lambda: popup_frame(page), page, ("sbcAcceptedMDSs", "sbcPublishedMDSs"), "Q5_范围")
    # 只按主号搜（不带版本）：BOM 里的版本号会过时，系统按主号返回最新版本才是要的
    row = _search_in_dialog(page, fr, imds.split("/")[0].strip(), "Q5_查找")
    row_txt = (row.inner_text() or "").replace("\n", " ")
    # 交叉校验用「零件号」，不是 Ident：IMDS 结果行的『零件/条目号』列放的是零件号
    # （实测 N 103 188 01 → 官网显示 N 103 188.01），而 BOM 的 Ident 是 VW 内部数字码，
    # 两者是两回事，拿 Ident 去匹配永远匹配不上。全部去空格/点/横线后比较。
    def _nz(t):
        return re.sub(r"[^0-9A-Za-z]", "", t or "").upper()
    if part and _nz(part) not in _nz(row_txt):
        rec("warn", "Q5", msg=f"结果行零件号与 BOM 不一致（{part}），请人工确认是否同一件",
            row=row_txt[:80])

    # ---- Q6 双击结果行 → 入树 ----
    mark("Q6_应用")
    cells = row.query_selector_all("td")
    guard(cells, "Q6", "结果行没有单元格")
    target = cells[2] if len(cells) > 2 else cells[-1]
    target.dblclick(force=True)

    # 判据放在「树里出现新行」上，而不是「等弹窗关闭」：
    # 弹窗关闭比入树慢得多（实测多等 8~9s，弹窗先隐形、DOM 还挂着），
    # 而入树是我们要的结果，弹窗是否还在后面单独复核一次就够了。
    def _new_row():
        rs = rows_ext(page)
        return next((r for r in rs if r["level"] == 2 and r["text"] not in texts_before), None)

    new = wait_until(_new_row, 20, 0.3)
    if not new:
        expand_tree(page, "仅展开组件")
        new = wait_until(_new_row, 10, 0.3)
    if not new:
        refresh_tree(page)
        expand_tree(page, "仅展开组件")
        new = wait_until(_new_row, 10, 0.3)
    guard(new, "Q6", "双击后树里没出现新零件", rows=state(page)["rows"], n_before=n_before)
    # 入树那一刻树正在整篇重渲染，行数会短暂塌成 1~2 行（实测：刚读到 rows=1 就误判失败，
    # 结果把「数量 0」的半成品存进了数据表）。所以先等行数回稳，再判断是否重复引用。
    wait_until(lambda: state(page)["rows"] >= n_before + 1, 12, 0.25)
    n_now = state(page)["rows"]
    guard(n_now >= n_before + 1, "Q6", "入树后树行数没增加", rows=n_now, want=n_before + 1)
    if n_now > n_before + 1:
        rec("warn", "Q6", msg="树行数多增加了，可能有重复引用/残留，请复核", rows=n_now, want=n_before + 1)
    if popup_frame(page):
        rec("warn", "Q6", msg="入树后弹窗仍挂着，主动关掉")
        close_popup(page, "Q6_关残留")
        kill_glass(page, "Q6_关残留")
    rec("info", "Q6_入树", text=new["text"][:44], lv=new["level"])

    # ---- Q8 填数量 ----
    mark("Q8_数量")
    kw = re.sub(r"^\d+ˣ", "", new["text"]).strip()
    guard(len(kw) >= 4, "Q8", f"新行文本取不出关键字：{new['text'][:40]}")
    sel = select_node(page, kw, level=2, step="Q8_选新零件")
    rec("info", "Q8_选中", sel=sel["sel"], qty=sel["qty"], w=sel["weight"])
    for i in range(4):
        s = state(page)
        if _same(s["qty"], str(qty)):
            break
        fill_committed(page, "pt1:dcIngr:dcDtail:insQuantity::content", str(qty), "Q8_数量")
    s = state(page)
    guard(_same(s["qty"], str(qty)), "Q8", "数量没填上", qty=s["qty"], want=qty)
    rec("info", "Q8_回填", qty=s["qty"], w=s["weight"])

    if dry:
        rec("warn", "Q8", msg="--dry 到此停止（未保存）")
        return False

    # ---- Q9 保存 ----
    mark("Q9_保存")
    # 填完数量后详情面板/树会重渲染一次，此刻 state() 可能读到 rows=0（实测 71062 就这么误判过），
    # 所以先等行数回来再走页面守卫。
    wait_until(lambda: state(page)["rows"] > 0, 12, 0.25)
    guard_page(page, "Q9")
    nav_before = len(NAV)
    safe_click(page, "pt1:pt_ctbToolBarSave::icon", "Q9")
    settle(page, 0.45, 25)
    tab = switch_wait(page, "保存落地（页签去掉 *）",
                      lambda: (lambda t: t if t and "*" not in t else None)(
                          page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")),
                      30, 0.25, "Q9_切换")
    guard(tab, "Q9", "保存后仍有未保存标记", tab=state(page)["tab"])
    rec("info", "Q9_保存", tab=tab, nav=len(NAV) - nav_before)

    # ---- Q10 复核 ----
    mark("Q10_复核")
    settle(page, 0.5, 25)
    if state(page)["rows"] == 0:
        expand_tree(page, "仅展开组件")
    guard_page(page, "Q10")
    guard(row_of(page, "LTGS", level=1), "Q10", "保存后根节点不见了")
    v = select_node(page, kw, level=2, step="Q10_复核")
    guard(_same(v["qty"], str(qty)), "Q10", "保存后数量不对", qty=v["qty"], want=qty)
    rec("info", "Q10_复核", rows=v["rows"], sel=v["sel"], qty=v["qty"], w=v["weight"])
    mark("END")
    return True


def do_part(page, part, imds, length, density, dry=False, skip_create=False, ds=""):
    name = f"{part} {NAME_SUFFIX}".strip()
    mark("S0_页面")
    # 第 0 层守卫：先在就位且干净的状态里跑。
    # 脏页面（有未保存修改）或掉在错误页时，建节点/删除会被 ADF 重定向到 faces/error，
    # 所以这里主动「按服务器状态重开数据表」，而不是硬着头皮往前冲。
    try:
        base = guard_page(page, "S0")
        need = False
        if base["dirty"]:
            # 页面带着未保存修改 = 上一次跑中断留下的残局。在这种「脏视图」上继续建节点/删除，
            # 会拿到旧的服务端状态 → ADF 直接甩到 faces/error（错误页自己也写了：视图状态失效）。
            # 所以脏了就重开一份干净视图；删除后要重建，必须先「保存」再建（见 docs 流程约定）。
            rec("warn", "S0", msg="页面有未保存修改 → 重开干净视图再跑", dirty=True)
            need = True
    except Guard:
        base, need = {"dirty": True, "tab": "", "rows": 0, "sel": None}, True
        rec("warn", "S0", msg="S0 守卫没过（可能掉在错误页），准备重开数据表",
            tab=base["tab"], rows=base["rows"])
    if not need and ds and not base["dirty"] and idle_sec() > 240:
        # 空转太久（改脚本/查资料时的停顿）→ ADF 视图可能已失效，先换一份新视图再动手，
        # 否则第一次提交就被 Adf-Redirect 甩到 faces/error。
        rec("warn", "S0", msg="空转太久，先重开一份新视图", idle=f"{idle_sec()}s")
        need = True
    if need and ds:
        # 必须丢弃（confirm="否"）：脏页面 = 上次中断的半成品（可能连重量都没算），
        # 点「是」等于把 0.0g 引用存进数据表。要保存的话流程自己会走到 S9。
        reopen_datasheet(page, ds, "S0_重开", confirm="否")
        base = guard_page(page, "S0")
    rec("info", "S0_页面", tab=base["tab"], rows=base["rows"], dirty=base["dirty"], sel=base["sel"])
    guard(base["rows"] > 0, "S0", "结构树是空的", rows=base["rows"])
    # 基线只展开到「组件」这一层（L1+L2）：零件多时全展开会让行数远超面板容量，
    # 面板外的行坐标是负值/越界，盲点必然点错节点。需要看某个节点的子行时再逐点「展开所选节点」。
    n_l2 = len([r for r in rows_ext(page) if r["level"] == 2])
    if n_l2 == 0:
        expand_tree(page, "仅展开组件")
        base = state(page)
        n_l2 = len([r for r in rows_ext(page) if r["level"] == 2])
    if n_l2 == 0:
        # 允许「空模块」：刚用 Alt+Shift+1 建出来的组件只有根节点（1 行 L1），
        # 此时还没有任何零件，正是要往里建第一个。其余情况（有多行却全是 L1、
        # 或树没加载出来）仍然判失败，避免在错的页面上瞎建。
        rs = rows_ext(page)
        only_root = (len(rs) == 1 and rs[0]["level"] == 1)
        if only_root:
            rec("warn", "S0", msg="空模块（只有根节点），继续建第一个零件", root=rs[0]["text"][:30])
        else:
            guard(False, "S0", "展开组件后仍看不到零件节点", rows=base["rows"], n=len(rs))

    exists = any(part in r["text"] and REF_TAG not in r["text"] for r in rows_ext(page))
    if skip_create:
        guard(exists, "S0", f"--skip-create 但树里没有 {part}")
    else:
        guard(not exists, "S0", f"树里已存在 {part}")

    # ---- S1 选中父级（根） ----
    mark("S1_选根")
    s = select_node(page, "LTGS", level=1, step="S1_选根")
    rec("info", "S1_选中根", sel=s["sel"], lv=s["selLevel"])
    parent_level = s["selLevel"]
    n_before = s["rows"]

    # ---- S2 建节点（checkpoint: n_before） ----
    mark("S2_建节点")
    created = False
    if skip_create:
        select_node(page, part, REF_TAG, level=parent_level + 1, step="S2_选中已有节点")
        s2 = commit_fields(page, part, name, part, parent_level + 1, "S2_已有节点")
        rec("info", "S2_复用已有节点", rows=s2["rows"], sel=s2["sel"])
        created = True
    for attempt in ((1, 2) if not skip_create else ()):
        guard_page(page, "S2")
        if attempt > 1 and state(page)["rows"] > n_before:   # 上一次残留 → 回退
            try:
                delete_node(page, "Component_", "S2_回退")
                created = False
            except Guard as e:
                raise Guard(f"S2 回退失败，停手：{e}")
        page.keyboard.press("Escape"); slp(0.3)
        # 选根不能盲等一下再点红块：必须确认「服务端 currentRow 已经是根」再建节点，
        # 否则新节点可能挂到上一个选中的节点下面（历史上就这么挂错过）。
        # 用 select_node 的状态判据代替 slp(1.2)：既更安全，又快 0.4~0.9s。
        select_node(page, "LTGS", level=1, step="S2_选根")
        rp = rect_of(page, "pt1:dcIngr:ctbAddComponent::popEl")
        guard(rp, "S2", "找不到红块下拉")
        page.mouse.click(rp["x"], rp["y"])
        if not menu_center(page, "节点", 2.5):
            rec("warn", "S2", msg="红块菜单未出现")
            continue
        click_verified(page, "节点", ".AFPopupMenuContent", "S2_点节点")
        # 三重判据
        def ok():
            st = state(page)
            if st["rows"] != n_before + 1:
                return None
            if not (st["name"] or "").startswith("Component_"):
                return None
            if st["selLevel"] != parent_level + 1:
                return None
            return st
        got = wait_until(ok, 20, 0.3)
        if got:
            created = True
            rec("info", "S2_建节点", rows=f'{n_before}->{got["rows"]}', name=got["name"], lv=got["selLevel"])
            break
        rec("warn", "S2", msg="判据不满足，准备重试/回退", snap={k: state(page)[k] for k in ("rows", "sel", "selLevel", "name")})
    guard(created, "S2", "两次都没建出节点（行数未+1 或层级不对）")

    # ---- S3 命名 + 零件号 ----
    mark("S3_命名")
    for attempt in (1, 2):
        guard(fill_committed(page, "pt1:dcIngr:dcDtail:itDescription::content", name, "S3_命名"),
              "S3", "命名没提交上（重载把它吃掉了）")
        guard(fill_committed(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", part, "S3_零件号"),
              "S3", "零件号没提交上（重载把它吃掉了）")
        s = state(page)
        if s["name"] == name and s["part"] == part:
            break
        rec("warn", "S3", msg=f"第{attempt}轮后仍不一致", name=s["name"], part=s["part"])
        if attempt == 2:
            s = commit_fields(page, part, name, part, parent_level + 1, "S3_回读")
    rec("info", "S3_命名", name=s["name"], part=s["part"])

    # ---- S4 黄球 -> 引用弹窗 ----
    mark("S4_引用")
    if dry:
        rec("warn", "S4", msg="--dry 到此停止")
        return
    if popup_frame(page):
        rec("warn", "S4", msg="发现残留弹窗，先关掉")
        close_popup(page, "S4_关旧弹窗")
        kill_glass(page, "S4_关旧弹窗")      # 关弹窗会把遮罩再加回来一次，不彻底清掉后面点什么都落空
        settle(page, 0.3, 10)
    fr = None
    for attempt in (1, 2):
        guard_page(page, "S4")
        select_node(page, part, REF_TAG, level=parent_level + 1,
                    expect_name=name, expect_part=part, step="S4_选新节点")
        page.keyboard.press("Escape"); slp(0.3)
        guard(open_yellow_menu(page, "S4_黄球", "引用"), "S4", "黄球菜单点了不出来（4 种打法都没展开）")
        click_verified(page, "引用", ".AFPopupMenuContent", "S4_点引用")
        fr_ok = switch_wait(page, "引用弹窗就绪", lambda: ready_frame(page, 0.25), 30, 0.3, "S4_切换")
        fr = ready_frame(page, 0.25) if fr_ok else None
        if fr:
            break
        rec("warn", "S4", msg="引用弹窗未就绪（等不到范围复选框），重试")
        if popup_frame(page):
            close_popup(page, "S4_关坏弹窗")
            kill_glass(page, "S4_关坏弹窗")
    guard(fr, "S4", "引用弹窗没打开")
    rec("info", "S4_弹窗", ok=True)

    # ---- S5 勾选 + 填号 + 查找 ----
    mark("S5_查找")
    # 查找范围必须勾上「已接受的MDS」「已发布的MDS」，否则供应商的 MDS 根本查不到
    # （用户指出：「范围不对当然查不到」；供应商件只勾自己的MDS/自己的组件单元时记录数为 0）。
    # 注意：勾完不能只看 DOM 里的 checked —— 它会触发一次 PPR 重渲染，服务端没接受就会被刷回去，
    # 所以必须「点 → 等这次 PPR 落地 → 再读一次」，还不对就再点。
    def _cb(k):
        """读/点范围复选框：返回 True=已勾上,'clicked'=刚点上,'missing'=这份 document 里没有。"""
        return fr.evaluate("""(id) => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:' + id + '::content');
            if (!e) return 'missing'; if (!e.checked) { e.click(); return 'clicked'; } return true; }""", k)

    for eid in ("sbcAcceptedMDSs", "sbcPublishedMDSs"):
        done = False
        for i in range(4):
            since = NET["last"]
            v = _cb(eid)
            if v == 'missing':
                # 兜底：万一弹窗又被重渲染了一次，重取 frame 再等一会（不要直接判死）
                fr2 = ready_frame(page, 8) or fr
                fr = fr2
                v = _cb(eid)
                if v == 'missing':
                    rec("fail", "S5", msg=f"弹窗里找不到复选框 {eid}", url=(fr.url or "")[:60],
                        ids=fr.evaluate("""() => [...document.querySelectorAll('input[type=checkbox]')]
                               .slice(0, 12).map(e => e.id)"""))
                    guard(False, "S5", f"弹窗结构异常：找不到 {eid}")
            if v is True:
                done = True
                break
            wait_ppr(page, 1.5, 0.25, since=since)
            wait_until(lambda: _live(1.2) == 0, 3, 0.1)
            rec("info", "S5_范围", msg=f"第{i+1}次勾选 {eid}", r=fr.evaluate(
                """(k) => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:' + k + '::content');
                    return e ? !!e.checked : null; }""", eid))
        guard(done, "S5", f"勾选没保住 {eid}")
    hid = None
    for h in fr.query_selector_all(f'[id="{PFX}itModuleId::content"]'):
        if h.bounding_box() and h.bounding_box()["width"] > 1:
            hid = h
    guard(hid, "S5", "找不到 ID 输入框")
    # 只搜主号：带版本搜 `1430705332/1` 实测 0 结果（2026-11-29 胶带探查）
    main_no = imds.split("/")[0].strip()
    hid.click(force=True)
    page.keyboard.press("Control+a")
    put_text(page, PFX + "itModuleId::content", main_no, "S5_ID", fr=fr) or page.keyboard.type(main_no, delay=35)
    since = NET["last"]
    page.keyboard.press("Tab")
    guard(wait_until(lambda: hid.input_value().strip() == main_no, 5, 0.2), "S5", "IMDS 号没填进去")
    # 关键：Tab 只是「把输入框的值提交给服务器」，界面上值立刻就在了，但 PPR 还没回来。
    # 这时候点「查找」= 用旧值（空 ID）去查 → 弹窗显示 No data to display / 记录 0 条。
    # 这正是用户截图那一幕：ID 框里明明有号码，结果却是 0 条。所以必须等这次提交真正落地。
    wait_ppr(page, 2.0, 0.25, since=since)
    wait_until(lambda: _live(1.2) == 0, 3, 0.1)
    row = None
    for i in range(3):
        guard(click_in_frame(fr, page, "查找", 15, 100), "S5", "找不到/点不动查找按钮")
        row = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                      if main_no in (h.inner_text() or "") and h.query_selector("td")), None), 10, 0.3)
        if row:
            break
        rec("warn", "S5", msg=f"第{i+1}次查找没出结果，重点一次", imds=main_no)
    guard(row, "S5", f"查找无结果 {imds}")
    rec("info", "S5_查找", row=(row.inner_text() or "").replace("\n", " ")[:70])

    # ---- S6 选行 + 应用 ----
    mark("S6_应用")
    cells = row.query_selector_all("td")
    (cells[2] if len(cells) > 2 else cells[-1]).click(force=True)
    slp(0.4)
    guard(click_in_frame(fr, page, "应用", 15, 100), "S6", "找不到/点不动应用按钮")
    guard(switch_wait(page, "应用后弹窗关闭", lambda: not popup_frame(page), 25, 0.3, "S6_切换"),
          "S6", "应用后弹窗没关闭")
    settle(page, 0.4, 15)          # 应用后整棵树要重渲染，先等静止再读行
    child = wait_until(lambda: next((r for r in rows_ext(page)
                                    if r["text"].startswith(REF_TAG) and r["level"] == parent_level + 2), None), 15, 0.3)
    if not child:
        # 基线只展开到 L2，新挂上的引用行（L3）可能没渲染出来 → 只展开当前这个节点
        expand_selected(page)
        child = wait_until(lambda: next((r for r in rows_ext(page)
                                        if r["text"].startswith(REF_TAG) and r["level"] == parent_level + 2), None), 12, 0.3)
    if not child:
        refresh_tree(page)
        expand_selected(page)
        child = wait_until(lambda: next((r for r in rows_ext(page)
                                        if r["text"].startswith(REF_TAG) and r["level"] == parent_level + 2), None), 12, 0.3)
    if not child:
        bad = next((r for r in rows_ext(page) if r["text"].startswith(REF_TAG) and r["level"] == parent_level + 1), None)
        if bad:   # 挂到父级同级 = 挂错位置，回退掉
            rec("warn", "S6", msg="引用挂到了错误层级，回退删除", text=bad["text"][:30], lv=bad["level"])
            delete_node(page, REF_TAG, "S6_回退")
    guard(child, "S6", "引用子节点没出现（层级或行数不对）", rows=state(page)["rows"])
    rec("info", "S6_应用", child=child["text"][:36], lv=child["level"])

    # ---- S7 计算：本地算重量（长度 × 密度），不再点计算弹窗 ----
    # 依据（实测）：计算弹窗里显示的就是「0.0066 千克/米」= 6.6 g/m；密度在树行文本里直接可读
    # （`0.0gFLRY0.5/T105(6.6g/m)`）；引用节点自己的面板里 iWeight 可写（readOnly=False）。
    # 所以重量 = 长度 × 密度 本地算完直接写进引用行，效果与弹窗计算一致，还省掉弹窗全部往返。
    mark("S7_计算")
    seg = {}
    _t = time.time()
    def _lap(k):
        nonlocal _t
        seg[k] = round(time.time() - _t, 2); _t = time.time()

    click_row_safe(page, child, "S7_点引用行")
    guard(wait_until(lambda: REF_TAG in (state(page)["sel"] or ""), 8, 0.2),
          "S7", "点了引用行但没选中它", sel=state(page)["sel"])
    # 树里选中是即时的，但详情面板要等服务端往返才换成「引用节点」的字段：
    # 引用节点没有「名称」（父节点才有），用这一点确认面板真的切过去了。
    # 不等就会把重量写进上一个节点（实测第 1 次填进去变成 0.0，白花 3.8s 重填）。
    guard(wait_until(lambda: ref_panel(page) or None, 8, 0.15),
          "S7", "详情面板还没切到引用行", name=state(page)["name"])
    _lap("选行")

    w = None
    m = re.search(r"\(([\d.]+)\s*g/m\)", child["text"])
    if m:
        dens = float(m.group(1))
        guard(1.0 <= dens <= 60.0, "S7", f"行文本里的密度不合理：{dens} g/m", text=child["text"][:40])
        wv = fmt_w(float(length) * dens)
        if fill_committed(page, "pt1:dcIngr:dcDtail:iWeight::content", wv, "S7_引用重量"):
            w = wv
            rec("info", "S7_本地算", len=length, dens=f"{dens}g/m", w=wv)
        else:
            rec("warn", "S7", msg="引用重量写不进去，改用计算弹窗")
    else:
        # 2026-11-30 用户方案：树行文本不可靠也不该依赖——引用面板的「具体重量」
        # 才是稳定来源。读值本地算，不开弹窗、不点计算按钮。
        rec("info", "S7", msg="引用行文本无 (Xg/m) → 读详情面板具体重量，本地算",
            text=child["text"][:40])
        w = spec_weight_from_panel(page, length)
        if w is not None:
            if not fill_committed(page, "pt1:dcIngr:dcDtail:iWeight::content", w, "S7_引用重量"):
                rec("warn", "S7", msg="引用重量写不进去，退回计算弹窗")
                w = None
    if w is None:
        w = calc_by_dialog(page, length, density)
    _lap("出重量")

    exp = round(float(length) * float(density), 4)
    if abs(float(w) - exp) >= 0.05:      # 只告警不拦：以实际密度为准（服务器/行文本为准）
        d_eff = float(w) / float(length)
        guard(1.0 <= d_eff <= 60.0, "S7",
              f"重量异常（{w}g / {length}m = {d_eff:.2f} g/m）", sel=state(page)["sel"])
        rec("warn", "S7", msg=f"线密度不是 {density}，按实际密度继续",
            w=f"{w}g", dens=f"{d_eff:.3f}g/m")
    rec("info", "S7_分段", **seg)
    rec("info", "S7_计算", w=f"{w}g", exp=f"{exp}g")

    # ---- S8 父节点回填 ----
    mark("S8_回填")
    settle(page, 0.2, 8)      # S7 写引用重量后的重渲染可能还在路上，先等树静止再点父节点行
    select_node(page, part, REF_TAG, level=parent_level + 1,
                expect_name=name, expect_part=part, step="S8_选父节点")
    def set3():
        # 顺序由 ADF 的行为定死（实测取证，不是偏好）：
        #   ① 「聚合物标注」这个下拉**不 autoSubmit**——选完没有任何请求发出（纯本地值）；
        #   ② 之后任何一次字段提交都会重渲染详情面板，把标记刷回「空」（服务端仍是空）；
        #   ③ 只有「保存」才会把标记随整张表提交上去。
        # 所以标记必须放在最后一次提交之后：数量 → 克重 → 标记。反过来先选标记，
        # 界面会停在「数字有了、标记空着」的状态（用户截图看到的就是这一刻）。
        fill_committed(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1", "S8_数量")
        fill_committed(page, "pt1:dcIngr:dcDtail:itWeight::content", w, "S8_重量")
        guard(set_marking(page, "不适用", "S8_标注"), "S8", "聚合物标注选不上「不适用」")

    # 只补缺的：数字填对后绝不重输（ADF 会把 17.622 重排成 17.6220，用字符串比较会误判
    # 「没填进去」→ 再输一遍，就是用户看到的「克重输了两次」）。数值一律走 _same。
    for i in range(4):
        if i == 0:
            set3()
        slp(0.15)
        s = state(page)
        mk = page.evaluate("""() => (document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content').selectedOptions[0]||{}).text""") or ""
        ok_q, ok_w, ok_m = _same(s["qty"], "1"), _same(s["weight"], w), ("不适用" in mk)
        rec("info", "S8_核对", rnd=i + 1, qty=s["qty"], w=s["weight"], mk=mk[:4],
            ok=f"{int(ok_q)}{int(ok_w)}{int(ok_m)}")
        if ok_q and ok_w and ok_m:
            break
        if not ok_q:
            fill_committed(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1", "S8_数量")
        if not ok_w:
            fill_committed(page, "pt1:dcIngr:dcDtail:itWeight::content", w, "S8_重量")
        if not ok_m:
            guard(set_marking(page, "不适用", "S8_标注"), "S8", "聚合物标注选不上「不适用」")
    guard(_same(s["qty"], "1"), "S8", "数量不对", qty=s["qty"])
    guard(_same(s["weight"], w), "S8", "重量不对", weight=s["weight"])
    guard("不适用" in (mk or ""), "S8", "聚合物标注不对", marking=mk)
    rec("info", "S8_回填", qty=s["qty"], w=s["weight"], mk=mk[:6])

    # ---- S9 保存（唯一写入动作，前面全部 PASS 才走到这） ----
    mark("S9_保存")
    guard_page(page, "S9")
    nav_before = len(NAV)
    safe_click(page, "pt1:pt_ctbToolBarSave::icon", "S9")
    # 先等页面静止（保存会整块重渲染），再确认「页签上的 * 已消失」——
    # 顺序反过来的话，* 的消失比渲染收尾还慢，反而多等 1s（实测 2.6s vs 1.5s）。
    settle(page, 0.45, 25)
    tab = switch_wait(page, "保存落地（页签去掉 *）",
                      lambda: (lambda t: t if t and "*" not in t else None)(
                          page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")),
                      30, 0.25, "S9_切换")
    guard(tab, "S9", "保存后仍有未保存标记", tab=state(page)["tab"])
    rec("info", "S9_保存", tab=tab, nav=len(NAV) - nav_before,
        kind=(NAV[-1]["kind"] if NAV else "-"))

    # ---- S10 保存后复核：刷新完成后一律以服务端读数为准 ----
    mark("S10_复核")
    settle(page, 0.5, 25)
    if state(page)["rows"] == 0:        # 保存后整视图重渲染，树会先塌成 0 行，得重新展开
        expand_tree(page, "仅展开组件")
    guard_page(page, "S10")
    guard(row_of(page, "LTGS", level=1), "S10", "保存后根节点不见了（可能被改坏）")
    v = select_node(page, part, REF_TAG, level=parent_level + 1, step="S10_复核")
    guard((v["name"] or "") == name, "S10", "保存后名称不对", name=v["name"])
    guard((v["part"] or "") == part, "S10", "保存后零件号不对", part=v["part"])
    guard(_same(v["qty"], "1"), "S10", "保存后数量不对", qty=v["qty"])
    try:
        dw = abs(float(v["weight"] or 0) - float(w))
    except Exception:
        dw = 9e9
    guard(dw < 0.001, "S10", "保存后重量不对", weight=v["weight"], want=w)
    rec("info", "S10_复核", rows=v["rows"], name=v["name"], part=v["part"],
        qty=v["qty"], w=v["weight"])

    final = state(page)
    rec("info", "完成", rows=final["rows"], sel=final["sel"], dirty=final["dirty"])
    mark("END")
    return True


def check_tree_only(page):
    """只读预检（断点接续前的数据检查）：不点任何按钮、不改任何状态。

    场景：批量任务中断后，重启前先用它看官网现场——脏标记、确认弹窗残留、
    错误页、树里已有/半成品（0ˣ 开头）的行。batch 层拿这份快照与
    Portal added_flag、本地台账做三方对账，决定每件跳过/重跑/人工处理。
    """
    s = state(page)
    rows = rows_ext(page)
    confirm_dlg = False
    try:
        confirm_dlg = bool(page.evaluate("""() => [...document.querySelectorAll('div')]
            .some(e => { const b = e.getBoundingClientRect();
                return b.width > 200 && b.height > 30 && (e.innerText||'').includes('您想保存修改吗'); })"""))
    except Exception:
        pass
    snap = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "url_tail": (page.url or "")[-60:],
        "faces_error": "/error" in (page.url or ""),
        "login": "faces/login" in (page.url or ""),
        "editor": bool(s["editor"]),
        "tab": s["tab"],
        "dirty": bool(s["dirty"]),
        "rows": s["rows"],
        "sel": s["sel"],
        "confirm_dialog": confirm_dlg,
        "row_texts": [r["text"] for r in rows],
    }
    with open("_tree_state.json", "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    log(f"预检: tab={snap['tab']!r} dirty={snap['dirty']} rows={snap['rows']} "
        f"确认弹窗={snap['confirm_dialog']} 错误页={snap['faces_error']} 登录页={snap['login']} → _tree_state.json")
    return snap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="",
                    help="零件号；--check-tree 模式可省")
    ap.add_argument("--imds", default="")
    ap.add_argument("--len", dest="length", default="")
    ap.add_argument("--density", default="4.3")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--skip-create", action="store_true")
    ap.add_argument("--ds", default="")          # 数据表编号，脏页面/错误页时用来重开
    ap.add_argument("--suffix", default="Wire", help="自建节点命名后缀：导线 Wire / 胶带 Tape")
    ap.add_argument("--mode", choices=("length", "qty"), default="length",
                    help="length=导线/胶带（按长度算克重）；qty=论个的件（端子/连接器/卡钉/扎带）")
    ap.add_argument("--ident", default="", help="qty 模式：BOM 的 Ident（用于校验查找结果）")
    ap.add_argument("--qty", default="", help="qty 模式：BOM 系统用量")
    ap.add_argument("--check-tree", action="store_true",
                    help="只读预检：读树状态+行清单写 _tree_state.json，不点任何按钮")
    a = ap.parse_args()
    if not a.check_tree and not a.part:
        ap.error("--part is required (unless --check-tree)")
    global NAME_SUFFIX
    NAME_SUFFIX = a.suffix.strip() or "Wire"

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        install_watch(page)
        if a.check_tree:
            check_tree_only(page)
            b.close()
            return
        ok = False
        if a.mode == "qty":
            for attempt in (1,):
                try:
                    ok = do_part_qty(page, a.part, a.ident or a.imds, a.imds, a.qty, a.dry, a.ds)
                except UserAbort as e:
                    log(f"!! 用户停止：{e}")
                    ok = False
                except Guard as e:
                    log(f"!! 中止：{e}")
                    hud_say(f"✖ 中止：{str(e)[:90]}", "#ff8787")
                except Exception as e:
                    log(f"!! 异常：{type(e).__name__}: {str(e)[:160]}")
                    hud_say(f"✖ 异常：{type(e).__name__}: {str(e)[:80]}", "#ff8787")
                break
                # 注意：qty 模式故意不做自动重试。
                # 重开会弹「您想保存修改吗？」→ 点「是」等于把「数量 0」的半成品引用
                # 存进数据表（20:35 实测发生过一次），比失败更难收拾；失败就交给人工复核。
            log(f"结果: {'成功' if ok else '未完成'}")
            hud_say(("✔ 完成：" + a.part) if ok else f"✖ 未完成：{a.part}（现场保持原样，请人工复核）",
                    "#69db7c" if ok else "#ff8787")
            if TICK and TICK[-1][0] != "END":
                mark("END")
            if TICK:
                txt = report_timing()
                with open(f"_timing_{a.part}.txt", "w", encoding="utf-8") as f:
                    f.write(txt)
            with open(f"_run_{a.part}.jsonl", "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(x, ensure_ascii=False) for x in LOG))
            b.close()
            return
        skip = a.skip_create
        for attempt in (1, 2):
            try:
                ok = do_part(page, a.part, a.imds, a.length, a.density, a.dry, skip, a.ds)
            except UserAbort as e:
                log(f"!! 用户停止：{e}")
                ok = False
            except Guard as e:
                log(f"!! 中止：{e}")
                hud_say(f"✖ 中止：{str(e)[:90]}", "#ff8787")
            except Exception as e:
                log(f"!! 异常：{type(e).__name__}: {str(e)[:160]}")
                hud_say(f"✖ 异常：{type(e).__name__}: {str(e)[:80]}", "#ff8787")
            if ok or attempt == 2 or not a.ds:
                break
            if "/error" not in page.url:
                log("   —— 未执行保存，页面保持原样；请用 dump_ui.py 看现场")
                break
            # 掉进 ADF 错误页 → 视图已失效，重开一份新视图再试一次。
            # 刚才那次跑可能已经把节点建出来了（建行是会话级的），所以先看树里有没有，有就复用。
            log("!! 掉进错误页（视图失效/服务端报错），恢复后重试一次")
            try:
                reopen_datasheet(page, a.ds, "恢复")
            except Exception as e:
                log(f"   恢复失败：{type(e).__name__}: {str(e)[:80]}")
                break
            skip = any(a.part in r["text"] and r["level"] == 2 for r in rows_ext(page))
            log(f"   重试方式：{'复用已有节点' if skip else '新建节点'}")
        else:
            pass
        log(f"结果: {'成功' if ok else '未完成'}")
        if TICK and TICK[-1][0] != "END":
            mark("END")
        if TICK:
            txt = report_timing()
            with open(f"_timing_{a.part}.txt", "w", encoding="utf-8") as f:
                f.write(txt)
        with open(f"_run_{a.part}.jsonl", "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(x, ensure_ascii=False) for x in LOG))
        b.close()


if __name__ == "__main__":
    main()
