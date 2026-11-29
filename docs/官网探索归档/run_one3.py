# -*- coding: utf-8 -*-
"""按长度零件 —— 单件全流程 v3（优化+稳定版，一条连接，全程轮询）

v2->v3 修正（都是实测踩出来的）：
  A. 开任何下拉前先按 Esc：跨连接遗留的 .AFPopupMenuContent 已失去 ADF 事件绑定，点了没反应
  B. 菜单项点 TD 本体（不是内层 span），并先确认浮层宽度 > 20
  C. 建节点不能用"节点数变大"判断：ADF 局部刷新时节点数会瞬间变成 0，
     改为「节点数 > 旧值 且 详情命名框值变为 Component_* 且有选中行」
  D. 计算弹窗里的「计算」按钮必须取 A 标签且宽 > 40（同名的 TD/SPAN 是只读标签，点了白点）
  E. 计算完必须与 密度×长度 对上（误差 <0.05），否则不算成功 —— 防止把旧值 0.0 当结果
  F. 树重渲染期间取行会拿到空数组，所有取行操作都带重试

用法: python run_one3.py --part N0370905 --imds 560971358 --len 0.41 [--density 4.3]
"""
import argparse
import re
import time
from playwright.sync_api import sync_playwright

CDP = "http://localhost:9222"
PFX = "pt1:dcSearc:sfMdsLU:dcSearP:"
T0 = time.time()
STEPS, _last = [], [time.time()]


def log(*a):
    print(f"[{time.time()-T0:6.1f}s]", *a, flush=True)


def mark(s, note=""):
    now = time.time()
    STEPS.append((s, round(now - _last[0], 2), str(note)[:46]))
    log(f"✓ {s}  {now-_last[0]:.2f}s  {note}")
    _last[0] = now


def wait_until(fn, timeout=30.0, interval=0.3):
    t = time.time()
    while time.time() - t < timeout:
        try:
            v = fn()
        except Exception:
            v = None
        if v:
            return v, time.time() - t
        time.sleep(interval)
    return None, time.time() - t


def esc_menu(page):
    page.keyboard.press("Escape")
    time.sleep(0.35)


def state(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return {n: -1, sel: null};
        const s = t.querySelector('tr.p_AFSelected');
        return {n: t.querySelectorAll('tr[role="treeitem"]').length,
                sel: s ? (s.innerText||'').trim().replace(/\\s+/g,' ') : null}; }""")


def rows(page):
    return page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
        if (!t) return [];
        return [...t.querySelectorAll('tr[role="treeitem"]')].map(tr => {
            const b = tr.getBoundingClientRect();
            return {text: (tr.innerText||'').trim().replace(/\\s+/g,' '),
                    x: Math.round(b.x), y: Math.round(b.y), h: Math.round(b.height)}; }); }""")


def find_row(page, kw, excl=None, tries=15):
    """树重渲染时行会短暂为空，带重试。"""
    for _ in range(tries):
        r = page.evaluate("""(arg) => { const [kw, ex] = arg;
            const t = document.getElementById('pt1:dcIngr:trStruc'); if (!t) return null;
            const list = [...t.querySelectorAll('tr[role="treeitem"]')];
            let hit = null;
            list.forEach(tr => { const s = (tr.innerText||'').trim();
                if (!hit && s.includes(kw) && (!ex || !s.includes(ex))) hit = tr; });
            if (!hit) return null;
            const b = hit.getBoundingClientRect();
            return {x: b.x + 130, y: b.y + b.height/2, text: (hit.innerText||'').trim()}; }""", [kw, excl])
        if r:
            return r
        time.sleep(0.45)
    return None


def rect_of(page, eid):
    return page.evaluate("""(id) => { const e = document.getElementById(id); if (!e) return null;
        const b = e.getBoundingClientRect(); if (b.width < 1) return null;
        return {x: b.x + b.width/2, y: b.y + b.height/2}; }""", eid)


def menu_click(page, btn_id, text):
    """Esc -> 点下拉 -> 等浮层 -> 点菜单项 TD。"""
    esc_menu(page)
    r = rect_of(page, btn_id)
    if not r:
        return False
    page.mouse.click(r["x"], r["y"])

    def pos():
        return page.evaluate("""(text) => { const c = document.querySelector('.AFPopupMenuContent');
            if (!c || c.getBoundingClientRect().width < 20) return null;
            for (const e of c.querySelectorAll('td')) {
                if ((e.innerText||'').trim() !== text) continue;
                const b = e.getBoundingClientRect();
                if (b.width < 15 || b.height < 8 || b.height > 40) continue;
                return {x: b.x + b.width/2, y: b.y + b.height/2}; }
            return null; }""", text)

    p, _ = wait_until(pos, 10, 0.2)
    if not p:
        return False
    time.sleep(0.45)   # 关键：等 ADF 把事件绑到菜单项，否则点了没反应
    page.mouse.click(p["x"], p["y"])
    return True


def fill(page, eid, val):
    """填 + 校验；ADF 会吞首字符，慢速重试。"""
    el = page.locator(f'[id="{eid}"]').first
    for delay in (35, 130):
        el.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(val, delay=delay)
        page.keyboard.press("Tab")
        ok, _ = wait_until(lambda: el.input_value().strip() == val, 5, 0.2)
        if ok:
            return el.input_value()
    return el.input_value()


def btn_a(scope, text, wmin=15, wmax=95, need_a=True):
    """按文本找按钮：优先 A（排除只读标签）。"""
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
        if "ReadOnly" in cls:
            continue
        score = (0 if tag == "A" else (1 if tag == "BUTTON" else 2), bx["width"] * bx["height"])
        if best is None or score < best[0]:
            best = (score, h)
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


def visible(scope, sel):
    for h in scope.query_selector_all(sel):
        try:
            bx = h.bounding_box()
        except Exception:
            continue
        if bx and bx["width"] > 1:
            return h
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True)
    ap.add_argument("--imds", required=True)
    ap.add_argument("--len", dest="length", required=True)
    ap.add_argument("--density", default="4.3")
    a = ap.parse_args()
    name = f"{a.part} Wire"

    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        page = [pg for pg in b.contexts[0].pages if "mdsystem" in pg.url][0]
        if "faces/login" in page.url:
            log("!! 登录页"); b.close(); return
        esc_menu(page)

        # 残留引用弹窗会挡住主页面输入，先取消
        fr0 = popup_frame(page)
        if fr0:
            for h in fr0.query_selector_all("a"):
                try:
                    if (h.inner_text() or "").strip() != "取消":
                        continue
                    bx = h.bounding_box()
                    if bx and bx["width"] > 40:
                        h.click(force=True)
                        break
                except Exception:
                    continue
            wait_until(lambda: not popup_frame(page), 15, 0.3)
            log("已取消残留引用弹窗")

        st = state(page)
        mark("0_接入", f"{st['n']} 节点 sel={st['sel']}")
        if any(a.part in r["text"] for r in rows(page)):
            log(f"!! 树里已有 {a.part}"); b.close(); return
        n0 = st["n"]

        # 1) 选根 -> 红块 -> 节点
        first = rows(page)[0]
        page.mouse.click(first["x"] + 130, first["y"] + first["h"] / 2)
        wait_until(lambda: state(page)["sel"], 6, 0.2)
        parent_level = page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
            const sel = t.querySelector('tr.p_AFSelected');
            return sel ? +sel.getAttribute('aria-level') : 1; }""")
        log(f"   父级节点 level={parent_level}")
        if not menu_click(page, "pt1:dcIngr:ctbAddComponent::popEl", "节点"):
            log("!! 红块下拉失败"); page.screenshot(path="_f_menu.png"); b.close(); return

        def new_node():
            """三重判据，全部满足才算建成功：
            1) 命名框以 Component_ 开头（ADF 新节点默认名）
            2) 树行数严格增加（旧的 34->34 就是失败信号，不能再靠名字"不等于"什么来判断）
            3) 新增行 aria-level == 父级+1
            """
            nm = page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dcDtail:itDescription::content');
                return e ? e.value : ''; }""")
            s = state(page)
            if not (nm and nm.startswith("Component_")):
                return None
            if s["n"] <= n0:                      # 行数没变 = 没建成，直接判失败
                return None
            lv = page.evaluate("""() => { const t = document.getElementById('pt1:dcIngr:trStruc');
                const sel = t.querySelector('tr.p_AFSelected');
                return sel ? +sel.getAttribute('aria-level') : 0; }""")
            if lv != parent_level + 1:
                return None
            return {"n": s["n"], "sel": s["sel"], "name": nm, "level": lv}

        newnode, dt = wait_until(new_node, 30, 0.3)
        mark("1_建节点", f"{n0} -> {state(page)['n']}  {dt:.1f}s")
        if not newnode:
            log("!! 节点没建出来"); page.screenshot(path="_f_node.png"); b.close(); return

        # 2) 命名 + 零件号
        v1 = fill(page, "pt1:dcIngr:dcDtail:itDescription::content", name)
        v2 = fill(page, "pt1:dcIngr:dcDtail:itPartItemNo::content", a.part)
        mark("2_命名零件号", f"{v1} / {v2}")
        if v2 != a.part:
            log("!! 零件号没填对，停止"); b.close(); return

        # 3) 黄球 -> 引用
        tgt = find_row(page, a.part, "FLRY")
        if not tgt:
            log("!! 找不到新节点"); b.close(); return
        page.mouse.click(tgt["x"], tgt["y"])
        wait_until(lambda: a.part in (state(page)["sel"] or "") and "FLRY" not in (state(page)["sel"] or ""), 6, 0.2)
        if not menu_click(page, "pt1:dcIngr:ctbAddSemiComponent::popEl", "引用"):
            log("!! 黄球下拉失败"); page.screenshot(path="_f_ball.png"); b.close(); return
        SEL_ID = f'[id="{PFX}itModuleId::content"]'

        def ready_frame():
            f = popup_frame(page)
            return f if f and visible(f, SEL_ID) else None

        fr, dt = wait_until(ready_frame, 40, 0.25)
        mark("3_引用弹窗", f"{dt:.1f}s")
        if not fr:
            log("!! 弹窗没出现"); page.screenshot(path="_f_pop.png"); b.close(); return

        # 4) 勾选 + 填号 + 查找
        for eid in ("sbcAcceptedMDSs", "sbcPublishedMDSs"):
            fr.evaluate("""(k) => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:' + k + '::content');
                if (e && !e.checked) e.click(); }""", eid)
            ok, _ = wait_until(lambda: fr.evaluate("""(k) => { const e = document.getElementById('pt1:dcSearc:sfMdsLU:dcSearP:' + k + '::content');
                return e ? e.checked : false; }""", eid), 5, 0.2)
            if not ok:
                log(f"!! 勾选失败 {eid}")
        hid = visible(fr, f'[id="{PFX}itModuleId::content"]')
        hid.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(a.imds, delay=35)
        page.keyboard.press("Tab")
        wait_until(lambda: hid.input_value().strip() == a.imds, 5, 0.2)
        btn_a(fr, "查找", wmin=15, wmax=80).click(force=True)
        row, dt = wait_until(lambda: next((h for h in fr.query_selector_all("tr")
                                          if a.imds in (h.inner_text() or "") and h.query_selector("td")), None), 30, 0.35)
        mark("4_查找", f"{'命中' if row else '未命中'} {dt:.1f}s")
        if not row:
            page.screenshot(path="_f_search.png"); b.close(); return

        # 5) 选行 + 应用
        cells = row.query_selector_all("td")
        (cells[2] if len(cells) > 2 else cells[-1]).click(force=True)
        time.sleep(0.35)
        btn_a(fr, "应用", wmin=15, wmax=80).click(force=True)
        wait_until(lambda: not popup_frame(page), 30, 0.3)
        mark("5_应用")

        # 5b) 子节点
        def child_zero():
            for x in rows(page):
                if "FLRY" in x["text"] and x["text"].startswith("0.0g"):
                    return x
            return None
        child, dt = wait_until(child_zero, 20, 0.35)
        mark("5b_子节点", child["text"][:32] if child else "无")
        if not child:
            b.close(); return

        # 6) 计算
        page.mouse.click(child["x"] + 130, child["y"] + child["h"] / 2)
        wait_until(lambda: "FLRY" in (state(page)["sel"] or ""), 6, 0.2)
        entry = btn_a(page, "计算", wmin=20, wmax=130)
        if not entry:
            log("!! 没有计算入口"); b.close(); return
        entry.click(force=True)
        inlen, dt = wait_until(lambda: visible(page, '[id="pt1:dcIngr:dc2:it5::content"]'), 15, 0.25)
        mark("6a_计算弹窗", f"{dt:.1f}s")
        if not inlen:
            page.screenshot(path="_f_calc.png"); b.close(); return
        inlen.click(force=True)
        page.keyboard.press("Control+a")
        page.keyboard.type(a.length, delay=40)
        page.keyboard.press("Tab")
        wait_until(lambda: inlen.input_value().strip() == a.length, 5, 0.2)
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
        if not dbtn:
            log("!! 弹窗内没有计算按钮"); b.close(); return
        dbtn.click(force=True)
        wait_until(lambda: not page.evaluate("""() => { const e = document.getElementById('pt1:dcIngr:dc2:it5::content');
            return !!(e && e.getBoundingClientRect().width > 0); }"""), 15, 0.25)
        exp = round(float(a.length) * float(a.density), 4)

        def weight_ok():
            m = (re.search(r"([\d.]+)g", state(page)["sel"] or "") or [None, None])[1]
            return m if m and abs(float(m) - exp) < 0.05 else None

        w, dt = wait_until(weight_ok, 12, 0.3)
        mark("6b_计算", f"{w}g / 期望 {exp}g  {dt:.1f}s")
        if not w:
            log("!! 重量与期望不符:", state(page)["sel"]); page.screenshot(path="_f_weight.png"); b.close(); return

        # 7) 父节点回填
        pr = find_row(page, a.part, "FLRY")
        if not pr:
            log("!! 取不到父节点"); b.close(); return
        page.mouse.click(pr["x"], pr["y"])
        wait_until(lambda: a.part in (state(page)["sel"] or "") and "FLRY" not in (state(page)["sel"] or ""), 8, 0.2)
        q = fill(page, "pt1:dcIngr:dcDtail:insQuantity::content", "1")
        wt = fill(page, "pt1:dcIngr:dcDtail:itWeight::content", w)
        page.evaluate("""() => { const s = document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content');
            const o = [...s.options].find(x => x.text.trim().startsWith('不适用'));
            s.value = o.value; s.dispatchEvent(new Event('change', {bubbles:true})); }""")
        time.sleep(0.6)
        mk = page.evaluate("""() => (document.getElementById('pt1:dcIngr:dcDtail:socPartsMarking::content').selectedOptions[0]||{}).text""")
        mark("7_回填", f"qty={q} w={wt} {mk[:6]}")
        if q != "1" or wt != w:
            log("!! 回填校验不过，不保存"); b.close(); return

        # 8) 保存
        page.locator('[id="pt1:pt_ctbToolBarSave::icon"]').first.click(force=True)
        tab, dt = wait_until(lambda: (lambda t: t if t and "*" not in t else None)(
            page.evaluate("""() => (document.querySelector('a[id*="sdi"].p_AFSelected')||{}).innerText||''""")), 25, 0.35)
        mark("8_保存", f"{dt:.1f}s tab={tab!r}")

        print("\n=== 耗时表 ===")
        for s, d, n in STEPS:
            print(f"  {s:<14}{d:>7.2f}s  {n}")
        print(f"  合计 {time.time()-T0:.1f}s")
        b.close()


if __name__ == "__main__":
    main()
