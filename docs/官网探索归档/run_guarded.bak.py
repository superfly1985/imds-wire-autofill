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
import re
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"
T0 = time.time()
LOG = []


def log(*a):
    print(f"[{time.time()-T0:6.1f}s]", *a, flush=True)


def rec(level, step, **kw):
    e = {"t": round(time.time() - T0, 2), "lv": level, "step": step, **kw}
    LOG.append(e)
    if level != "info":
        print(f"    {level.upper()} {step}: {json.dumps(kw, ensure_ascii=False)[:160]}", flush=True)


class Guard(Exception):
    pass


def guard(cond, step, msg, **snap):
    if not cond:
        rec("fail", step, msg=msg, **snap)
        raise Guard(f"{step}: {msg}")


def wait_until(fn, timeout=20.0, interval=0.3):
    t = time.time()
    while time.time() - t < timeout:
        try:
            v = fn()
        except Exception:
            v = None
        if v:
            return v
        time.sleep(interval)
    return None


# ---------------- 状态探测（唯一权威） ----------------

def state(page):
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
    s = state(page)
    guard(not s["login"], step, "掉到登录页", url=s["url"])
    guard("mdsystem" in page.url, step, "不在 IMDS 站点", url=s["url"])
    guard(s["editor"], step, "不在成分编辑器（找不到结构树）", tab=s["tab"])
    guard(s["tab"].startswith("成分"), step, "当前不在『成分』页签", tab=s["tab"])
    guard(s["rows"] > 0, step, "结构树为空", rows=s["rows"])
    return s


def rows_ext(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return [];
        return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => {
            const b = tr.getBoundingClientRect();
            return {level: +(tr.getAttribute('aria-level')||0),
                    sel: tr.classList.contains('p_AFSelected'),
                    text: (tr.innerText||'').trim().replace(/\\s+/g,' '),
                    x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height)}; }); }""")


def row_of(page, kw, excl=None, level=None):
    for _ in range(12):
        rs = rows_ext(page)
        for r in rs:
            if kw in r["text"] and (not excl or excl not in r["text"]) and (level is None or r["level"] == level):
                return r
        time.sleep(0.4)
    return None


def click_row(page, kw, excl=None, level=None):
    r = row_of(page, kw, excl, level)
    if not r:
        return False
    page.mouse.click(r["x"] + 130, r["y"] + r["h"] / 2)
    return True


def select_node(page, kw, excl=None, level=None, expect_name=None, expect_part=None, step="选中"):
    """选中节点，并且必须等到『详情面板』（服务端渲染结果）与该节点一致。
    原因：ADF 客户端高亮是立即的，服务端 currentRow 却是异步的；
    只验 DOM 选中会导致后续命令作用在上一个节点上（16:26 就是这样把引用挂到根下的）。"""
    for attempt in range(3):
        r = row_of(page, kw, excl, level)
        guard(r, step, f"找不到目标行 {kw}")
        page.mouse.click(r["x"] + 130, r["y"] + r["h"] / 2)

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

        st = wait_until(synced, 8, 0.25)
        if st:
            return st
        cur = state(page)
        rec("warn", step, msg="详情面板未同步，重试点击",
            want=f"{expect_name}/{expect_part}", got=f"{cur['name']}/{cur['part']}")
    guard(False, step, "点行后详情面板一直没同步（服务端 currentRow 未切换）")


def rect_of(page, eid):
    return page.evaluate("""(id) => { const e = document.getElementById(id); if (!e) return null;
        const b = e.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }""", eid)


def safe_click(page, eid, step):
    """工具栏图标：先移开避免 tooltip 遮挡，再快速 down/up。"""
    r = rect_of(page, eid)
    guard(r, step, f"找不到按钮 {eid}")
    page.mouse.move(900, 600)
    time.sleep(0.3)
    page.mouse.move(r["x"], r["y"], steps=2)
    page.mouse.down(); time.sleep(0.05); page.mouse.up()
    return True


HIT_JS = r"""
([text, rootSel]) => {
  const root = rootSel ? document.querySelector(rootSel) : document;
  if (!root) return null;
  const cands = [...root.querySelectorAll('td,a,span,div,button')]
      .filter(e => (e.innerText || '').trim() === text);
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
        time.sleep(0.5)
    if not info:
        return None
    page.mouse.click(info["x"], info["y"])
    if not info["verified"]:
        rec("warn", step_name, msg=f"『{text}』未找到命中点，用 box 中心兜底", box=info["box"])
    return info


def menu_center(page, text, timeout=8):
    def f():
        return page.evaluate("""(text) => { const c = document.querySelector('.AFPopupMenuContent');
            if (!c || c.getBoundingClientRect().width < 20) return null;
            for (const e of c.querySelectorAll('td')) {
                if ((e.innerText||'').trim() !== text) continue;
                const b = e.getBoundingClientRect();
                if (b.width < 15 || b.height < 8) continue;
                return {x: b.x + b.width/2, y: b.y + b.height/2}; }
            return null; }""", text)
    p = wait_until(f, timeout)
    return p


def fill(page, eid, val, step):
    el = page.locator(f'[id="{eid}"]').first
    for delay in (35, 130):
        el.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(val, delay=delay)
        page.keyboard.press("Tab")
        if wait_until(lambda: el.input_value().strip() == val, 5, 0.2):
            return el.input_value()
    got = el.input_value()
    guard(False, step, "字段没填进去（ADF 吞字符）", expect=val, got=got)
    return got


def btn(scope, text, wmin=15, wmax=95, only_a=False):
    best = None
    for h in scope.query_selector_all("a, button, td, span"):
        try:
            if (h.inner_text() or "").strip() != text:
                continue
            bx = h.bounding_box()
            cls = h.evaluate("(e) => e.className || ''")
            tag = h.evaluate("(e) => e.tagName")
        except Exception:
            continue
        if not bx or not (wmin < bx["width"] < wmax) or not (6 < bx["height"] < 40):
            continue
        if "ReadOnly" in cls or (only_a and tag != "A"):
            continue
        sc = (0 if tag == "A" else (1 if tag == "BUTTON" else 2), bx["width"] * bx["height"])
        if best is None or sc < best[0]:
            best = (sc, h)
    return best[1] if best else None


def popup_frame(page):
    for el in page.query_selector_all('iframe[src*="lookupDatasheet"]'):
        try:
            bx = el.bounding_box()
            if not bx or bx["width"] < 200:
                continue
            fr = el.content_frame()
            if fr:
                return fr
        except Exception:
            continue
    return None


def ready_frame(page):
    f = popup_frame(page)
    if not f:
        return None
    ok = f.evaluate("""() => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:itModuleId::content');
        return !!(e && e.getBoundingClientRect().width > 1); }""")
    return f if ok else None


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


def refresh_tree(page):
    """强制重渲染：折叠 -> 仅展开组件。删除/新增后客户端不刷新时用。"""
    page.keyboard.press("Escape")
    time.sleep(0.3)
    if not rect_of(page, "pt1:dcIngr:ctbCollapseAll::icon"):
        return False
    safe_click(page, "pt1:dcIngr:ctbCollapseAll::icon", "refresh")
    time.sleep(2)
    r = rect_of(page, "pt1:dcIngr:ctbExpandAll::popEl")
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])
    if not menu_center(page, "仅展开组件"):
        return False
    click_verified(page, "仅展开组件", ".AFPopupMenuContent", "refresh_展开")
    time.sleep(3)
    return True


def delete_node(page, prefix, step="回退"):
    """删除「当前节点及其整个子树」——对叶子等价于只删自己。已验证的流程。"""
    r = row_of(page, prefix)
    guard(r, step, f"回退时找不到节点 {prefix}")
    page.mouse.click(r["x"] + 130, r["y"] + r["h"] / 2)
    time.sleep(1.5)
    s = state(page)
    guard(s["sel"] and prefix in s["sel"], step + "_选中", "没选中目标节点", sel=s["sel"])
    before = s["rows"]

    page.keyboard.press("Escape"); time.sleep(0.3)
    rp = rect_of(page, "pt1:dcIngr:ctbDelNode::popEl")
    guard(rp, step, "找不到删除下拉")
    page.mouse.click(rp["x"], rp["y"])
    time.sleep(0.6)
    guard(menu_center(page, "删除包括当前节点在内的整个子树"), step, "删除菜单没出现")
    click_verified(page, "删除包括当前节点在内的整个子树", ".AFPopupMenuContent", step + "_点删除")
    time.sleep(2)

    guard(wait_until(lambda: page.evaluate("""() => [...document.querySelectorAll('a,td,span')]
        .some(e => (e.innerText||'').trim() === '是' && e.getBoundingClientRect().width > 4
                && e.getBoundingClientRect().width < 80)"""), 12, 0.3), step, "没弹确认框")
    click_verified(page, "是", None, step + "_确认")

    gone = wait_until(lambda: not popup_frame(page) and page.evaluate("""() => ![...document.querySelectorAll('div')]
        .some(e => { const b = e.getBoundingClientRect();
            return b.width > 200 && b.height > 30 && (e.innerText||'').includes('您确定要删除吗'); })"""), 15, 0.3)
    guard(gone, step, "确认框没关闭")

    refresh_tree(page)
    after = state(page).get("rows") if isinstance(state(page), dict) else None
    after = state(page)["rows"]
    guard(after == before - 1, step, "删除后行数不对", before=before, after=after)
    return True


# ---------------- 流程步骤 ----------------

def do_part(page, part, imds, length, density, dry=False, skip_create=False):
    name = f"{part} Wire"
    base = guard_page(page, "S0")
    rec("info", "S0_页面", tab=base["tab"], rows=base["rows"], dirty=base["dirty"], sel=base["sel"])
    guard(base["rows"] > 20, "S0", "树行数异常（可能折叠），先展开组件", rows=base["rows"])
    exists = any(part in r["text"] and "FLRY" not in r["text"] for r in rows_ext(page))
    if skip_create:
        guard(exists, "S0", f"--skip-create 但树里没有 {part}")
    else:
        guard(not exists, "S0", f"树里已存在 {part}")

    # ---- S1 选中父级（根） ----
    s = select_node(page, "LTGS", level=1, step="S1_选根")
    rec("info", "S1_选中根", sel=s["sel"], lv=s["selLevel"])
    parent_level = s["selLevel"]
    n_before = s["rows"]

    # ---- S2 建节点（checkpoint: n_before） ----
    created = False
    if skip_create:
        s2 = select_node(page, part, "FLRY", level=parent_level + 1, expect_name=name,
                         step="S2_选中已有节点")
        if s2["name"] != name:                       # 自愈：补填
            fill(page, "pt1:dcIngr:dcDtail:itDescription::content", name, "S2_补命名")
        if s2["part"] != part:
            fill(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", part, "S2_补零件号")
        s2 = state(page)
        guard((s2["name"] == name) and (s2["part"] == part), "S2", "已有节点命名/零件号不对",
              name=s2["name"], part=s2["part"])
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
        page.keyboard.press("Escape"); time.sleep(0.3)
        if not click_row(page, "LTGS", level=1):
            continue
        time.sleep(1.2)
        rp = rect_of(page, "pt1:dcIngr:ctbAddComponent::popEl")
        guard(rp, "S2", "找不到红块下拉")
        page.mouse.click(rp["x"], rp["y"])
        time.sleep(0.6)
        if not menu_center(page, "节点"):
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
    fill(page, "pt1:dcIngr:dcDtail:itDescription::content", name, "S3_命名")
    fill(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", part, "S3_零件号")
    s = state(page)
    guard(s["name"] == name and s["part"] == part, "S3", "命名/零件号与期望不符", name=s["name"], part=s["part"])
    rec("info", "S3_命名", name=s["name"], part=s["part"])

    # ---- S4 黄球 -> 引用弹窗 ----
    if dry:
        rec("warn", "S4", msg="--dry 到此停止")
        return
    fr = None
    for attempt in (1, 2):
        guard_page(page, "S4")
        select_node(page, part, "FLRY", level=parent_level + 1,
                    expect_name=name, expect_part=part, step="S4_选新节点")
        page.keyboard.press("Escape"); time.sleep(0.3)
        rp = rect_of(page, "pt1:dcIngr:ctbAddSemiComponent::popEl")
        guard(rp, "S4", "找不到黄球下拉")
        page.mouse.click(rp["x"], rp["y"])
        time.sleep(0.6)
        if not menu_center(page, "引用"):
            rec("warn", "S4", msg="黄球菜单未出现，重试")
            continue
        click_verified(page, "引用", ".AFPopupMenuContent", "S4_点引用")
        fr = wait_until(lambda: ready_frame(page), 30, 0.25)
        if fr:
            break
        rec("warn", "S4", msg="引用弹窗未就绪，重试")
    guard(fr, "S4", "引用弹窗没打开")
    rec("info", "S4_弹窗", ok=True)

    # ---- S5 勾选 + 填号 + 查找 ----
    for eid in ("sbcAcceptedMDSs", "sbcPublishedMDSs"):
        done = False
        for _ in range(5):
            v = fr.evaluate("""(k) => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:' + k + '::content');
                if (!e) return 'missing'; if (!e.checked) e.click(); return e.checked; }""", eid)
            if v is True:
                done = True
                break
            time.sleep(0.5)
        guard(done, "S5", f"勾选失败 {eid}")
    hid = None
    for h in fr.query_selector_all(f'[id="{PFX}itModuleId::content"]'):
        if h.bounding_box() and h.bounding_box()["width"] > 1:
            hid = h
    guard(hid, "S5", "找不到 ID 输入框")
    hid.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(imds, delay=35)
    page.keyboard.press("Tab")
    guard(wait_until(lambda: hid.input_value().strip() == imds, 5, 0.2), "S5", "IMDS 号没填进去")
    sb = btn(fr, "查找", 15, 80)
    guard(sb, "S5", "找不到查找按钮")
    sb.click(force=True)
    row = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                  if imds in (h.inner_text() or "") and h.query_selector("td")), None), 30, 0.35)
    guard(row, "S5", f"查找无结果 {imds}")
    rec("info", "S5_查找", row=(row.inner_text() or "").replace("\n", " ")[:70])

    # ---- S6 选行 + 应用 ----
    cells = row.query_selector_all("td")
    (cells[2] if len(cells) > 2 else cells[-1]).click(force=True)
    time.sleep(0.4)
    ab = btn(fr, "应用", 15, 80)
    guard(ab, "S6", "找不到应用按钮")
    ab.click(force=True)
    guard(wait_until(lambda: not popup_frame(page), 25, 0.3), "S6", "应用后弹窗没关闭")
    child = wait_until(lambda: next((r for r in rows_ext(page)
                                    if r["text"].startswith("0.0gFLRY") and r["level"] == parent_level + 2), None), 15, 0.3)
    if not child:
        refresh_tree(page)
        child = wait_until(lambda: next((r for r in rows_ext(page)
                                        if r["text"].startswith("0.0gFLRY") and r["level"] == parent_level + 2), None), 10, 0.3)
    if not child:
        bad = next((r for r in rows_ext(page) if r["text"].startswith("0.0gFLRY") and r["level"] == parent_level + 1), None)
        if bad:   # 挂到父级同级 = 挂错位置，回退掉
            rec("warn", "S6", msg="引用挂到了错误层级，回退删除", text=bad["text"][:30], lv=bad["level"])
            delete_node(page, "0.0gFLRY", "S6_回退")
    guard(child, "S6", "引用子节点没出现（层级或行数不对）", rows=state(page)["rows"])
    rec("info", "S6_应用", child=child["text"][:36], lv=child["level"])

    # ---- S7 计算 ----
    page.mouse.click(child["x"] + 130, child["y"] + child["h"] / 2)
    wait_until(lambda: "FLRY" in (state(page)["sel"] or ""), 8, 0.2)
    e = btn(page, "计算", 20, 130, only_a=True)
    guard(e, "S7", "找不到计算入口")
    e.click(force=True)
    inlen = wait_until(lambda: next((h for h in page.query_selector_all('[id="pt1:dcIngr:dc2:it5::content"]')
                                     if h.bounding_box() and h.bounding_box()["width"] > 1), None), 15, 0.25)
    guard(inlen, "S7", "计算弹窗没出现")
    inlen.click(force=True)
    page.keyboard.press("Control+a")
    page.keyboard.type(length, delay=40)
    page.keyboard.press("Tab")
    guard(wait_until(lambda: inlen.input_value().strip() == length, 5, 0.2), "S7", "长度没填进去")
    page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dc2:socDisplaySpecificUnit::content');
        const o = [...s.options].find(x => x.text.trim() === '米');
        s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
    dbtn = None
    for h in page.query_selector_all('[id*="dialog2"] a'):
        try:
            if (h.inner_text() or "").strip() != "计算":
                continue
            bx = h.bounding_box()
            if bx and bx["width"] > 40:
                dbtn = h
                break
        except Exception:
            continue
    guard(dbtn, "S7", "弹窗内没有计算按钮")
    time.sleep(0.3)
    dbtn.click(force=True)
    wait_until(lambda: not page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
        return !!(e && e.getBoundingClientRect().width > 0); }"""), 15, 0.25)
    exp = round(float(length) * float(density), 4)

    def wok():
        st = state(page)
        m = (re.search(r"([\d.]+)g", st["sel"] or "") or [None, None])[1]
        return m if m and abs(float(m) - exp) < 0.05 else None
    w = wait_until(wok, 12, 0.3)
    guard(w, "S7", f"重量与预期不符（期望 {exp}g）", sel=state(page)["sel"])
    rec("info", "S7_计算", w=f"{w}g", exp=f"{exp}g")

    # ---- S8 父节点回填 ----
    select_node(page, part, "FLRY", level=parent_level + 1,
                expect_name=name, expect_part=part, step="S8_选父节点")
    def set3():
        # 顺序很重要：改「聚合物标注」会触发 ADF 局部刷新并把数量/重量重置回服务端值，
        # 所以必须先设标注，再填数量/重量，最后一次性校验三者。
        page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
            const o = [...s.options].find(x => x.text.trim().startsWith('不适用'));
            s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
        time.sleep(0.7)
        fill(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1", "S8_数量")
        fill(page, "pt1:dcIngr:dcDtail:itWeight::content", w, "S8_重量")

    mk, s = None, None
    for i in range(5):
        set3()
        time.sleep(1.0)
        s = state(page)
        mk = page.evaluate("""() => (document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content').selectedOptions[0]||{}).text""")
        if s["qty"] == "1" and s["weight"] == w and "不适用" in (mk or ""):
            break
        rec("warn", "S8", msg=f"第{i+1}轮字段被重置，重设", qty=s["qty"], weight=s["weight"], mk=(mk or "")[:4])
    guard(s["qty"] == "1", "S8", "数量不对", qty=s["qty"])
    guard(s["weight"] == w, "S8", "重量不对", weight=s["weight"])
    guard("不适用" in (mk or ""), "S8", "聚合物标注不对", marking=mk)
    rec("info", "S8_回填", qty=s["qty"], w=s["weight"], mk=mk[:6])

    # ---- S9 保存（唯一写入动作，前面全部 PASS 才走到这） ----
    guard_page(page, "S9")
    safe_click(page, "pt1:pt_ctbToolBarSave::icon", "S9")
    tab = wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
        page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")), 25, 0.35)
    guard(tab, "S9", "保存后仍有未保存标记", tab=state(page)["tab"])
    rec("info", "S9_保存", tab=tab)

    final = state(page)
    rec("info", "完成", rows=final["rows"], sel=final["sel"], dirty=final["dirty"])
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True)
    ap.add_argument("--imds", required=True)
    ap.add_argument("--len", dest="length", required=True)
    ap.add_argument("--density", default="4.3")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--skip-create", action="store_true")
    a = ap.parse_args()

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = next(pg for pg in b.contexts[0].pages if "mdsystem" in pg.url)
        ok = False
        try:
            ok = do_part(page, a.part, a.imds, a.length, a.density, a.dry, a.skip_create)
        except Guard as e:
            log(f"!! 中止：{e}")
            log("   —— 未执行保存，页面保持原样；请用 dump_ui.py 看现场")
        except Exception as e:
            log(f"!! 异常：{type(e).__name__}: {str(e)[:160]}")
        log(f"结果: {'成功' if ok else '未完成'}")
        with open(f"_run_{a.part}.jsonl", "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(x, ensure_ascii=False) for x in LOG))
        b.close()


if __name__ == "__main__":
    main()
